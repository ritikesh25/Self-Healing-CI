"""Run a project's own code. Everything here is assumed to be hostile.

`DockerSandbox` is the real one. Installing dependencies needs the network, so it happens in a
separate container that accepts wheels only, which means that no package's setup code runs. The
checks then run with no network at all. No container ever receives a credential.

`LocalSandbox` runs the same commands as plain subprocesses with a clean environment and a
timeout. That is not isolation, so use it only for code you already trust.
"""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
from pathlib import Path
from typing import Protocol

from .logs import INSTALL_COMMAND
from .models import CheckRun, CommandResult

IMAGE = "ci-medic-sandbox"
MAX_OUTPUT = 200_000
PIP = "python -m pip install --quiet --disable-pip-version-check --no-input --only-binary :all:"


class SandboxError(RuntimeError):
    """The sandbox itself is broken. This says nothing about the project."""


class Sandbox(Protocol):
    def run_checks(self, project: Path, checks: tuple[str, ...]) -> CheckRun: ...


def _run(argv: list[str], timeout: float, cwd: Path | None, env: dict[str, str] | None):
    """Run one command. Output goes to a file so that a flood of it cannot fill memory."""
    start = time.monotonic()
    timed_out = False
    with tempfile.TemporaryFile() as out:
        process = subprocess.Popen(
            argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
            stderr=subprocess.STDOUT, start_new_session=True,
        )  # fmt: skip
        try:
            code = process.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGKILL)
            code = process.wait()
        size = out.seek(0, os.SEEK_END)
        out.seek(max(size - MAX_OUTPUT, 0))
        text = out.read().decode("utf-8", errors="replace")
    return code, text, time.monotonic() - start, timed_out


def _requirement_args(project: Path) -> tuple[list[str], str]:
    """Return pip arguments for the project's dependencies, and a cache key for them."""
    digest = hashlib.sha256()
    for file in sorted([*project.glob("*.txt"), project / "pyproject.toml"]):
        if file.is_file() and not file.is_symlink():
            digest.update(file.name.encode() + b"\0" + file.read_bytes() + b"\0")
    if (project / "requirements.txt").is_file():
        return ["-r", "requirements.txt"], digest.hexdigest()
    try:
        data = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
        dependencies = data.get("project", {}).get("dependencies", [])
    except (OSError, ValueError):
        dependencies = []
    # `--` stops a crafted entry such as `--index-url=...` from being read as an option.
    args = ["--", *map(str, dependencies)] if dependencies else []
    return args, digest.hexdigest()


class _BaseSandbox:
    def __init__(self, timeout: float = 300):
        self.timeout = timeout
        self._scratch = Path(tempfile.mkdtemp(prefix="ci-medic-"))
        self._installed: dict[str, tuple[Path, CommandResult]] = {}

    def close(self) -> None:
        shutil.rmtree(self._scratch, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def run_checks(self, project: Path, checks: tuple[str, ...]) -> CheckRun:
        """Install dependencies, then run each check in its own throwaway copy of the project.

        A copy per check matters: code under test could otherwise rewrite the tests or the
        sources and influence a later check.
        """
        results = []
        args, key = _requirement_args(project)
        deps = None
        if args:
            if key not in self._installed:
                deps = self._scratch / f"deps-{key[:16]}"
                deps.mkdir()
                deps.chmod(0o777)
                copy = self._copy(project)
                self._installed[key] = (deps, self._install(copy, deps, args))
                shutil.rmtree(copy, ignore_errors=True)
            deps, install = self._installed[key]
            results.append(install)
            if not install.ok:
                return CheckRun(tuple(results))
        for check in checks:
            copy = self._copy(project)
            results.append(self._check(copy, deps, check))
            shutil.rmtree(copy, ignore_errors=True)
        return CheckRun(tuple(results))

    def _copy(self, project: Path) -> Path:
        target = self._scratch / f"run-{uuid.uuid4().hex}"
        shutil.copytree(project, target, symlinks=True)
        for path in [target, *target.rglob("*")]:
            if not path.is_symlink():
                path.chmod(0o777 if path.is_dir() else 0o666 | (path.stat().st_mode & 0o111))
        return target

    def _install(self, copy: Path, deps: Path, args: list[str]) -> CommandResult:
        raise NotImplementedError

    def _check(self, copy: Path, deps: Path | None, command: str) -> CommandResult:
        raise NotImplementedError


class DockerSandbox(_BaseSandbox):
    def __init__(self, timeout: float = 300, image: str = IMAGE):
        super().__init__(timeout)
        self.image = image
        found = subprocess.run(
            ["docker", "image", "inspect", image], capture_output=True, check=False
        )
        if found.returncode != 0:
            self.close()
            raise SandboxError(
                f"Docker image {image} is not available. "
                f"Start Docker and run: docker build -t {image} sandbox/"
            )

    def _docker(self, copy: Path, extra: list[str], argv: list[str], label: str) -> CommandResult:
        name = f"ci-medic-{uuid.uuid4().hex[:12]}"
        command = [
            "docker", "run", "--rm", "--name", name,
            "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=512m",  # noqa: S108
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", "65534:65534",
            "--pids-limit", "256", "--memory", "2g", "--memory-swap", "2g", "--cpus", "2",
            "--volume", f"{copy}:/work:rw", "--workdir", "/work",
            "--env", "HOME=/tmp", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--env", "RUFF_NO_CACHE=true",
            *extra, self.image, *argv,
        ]  # fmt: skip
        try:
            code, output, seconds, timed_out = _run(command, self.timeout, None, None)
        finally:
            # Killing the client does not stop the container.
            subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
        if code == 125:  # `docker run` itself failed
            raise SandboxError(output.strip())
        return CommandResult(label, code, output, seconds, timed_out)

    def _install(self, copy: Path, deps: Path, args: list[str]) -> CommandResult:
        # For machines behind a proxy, e.g. "--network host --env HTTPS_PROXY=...".
        site_args = shlex.split(os.environ.get("CI_MEDIC_INSTALL_DOCKER_ARGS", ""))
        extra = ["--volume", f"{deps}:/deps:rw", *site_args]
        argv = [*shlex.split(PIP), "--no-cache-dir", "--target", "/deps", *args]
        return self._docker(copy, extra, argv, INSTALL_COMMAND)

    def _check(self, copy: Path, deps: Path | None, command: str) -> CommandResult:
        extra = ["--network", "none", "--env", "PYTHONPATH=/work:/work/src:/deps"]
        if deps:
            extra += ["--volume", f"{deps}:/deps:ro"]
        return self._docker(copy, extra, shlex.split(command), command)


class LocalSandbox(_BaseSandbox):
    """No isolation. For trusted code, such as this project's own benchmark."""

    def __init__(self, timeout: float = 300):
        super().__init__(timeout)
        tools = self._scratch / "tools"
        # A separate environment, so that a package installed for ci-medic itself cannot hide a
        # dependency that the project forgot to declare.
        subprocess.run([sys.executable, "-m", "venv", tools], check=True, capture_output=True)
        self._bin = tools / "bin"
        subprocess.run(
            [self._bin / "python", "-m", "pip", "install", "-q", "pytest>=8,<10", "ruff>=0.9,<1"],
            check=True,
            capture_output=True,
        )

    def _env(self, copy: Path, deps: Path | None, network: bool) -> dict[str, str]:
        keep = ("LANG", "LC_ALL", "TZ")
        if network:
            keep += ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "PIP_CERT", "SSL_CERT_FILE")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        paths = [copy, copy / "src", *([deps] if deps else [])]
        return env | {
            "PATH": f"{self._bin}:/usr/bin:/bin",
            "HOME": str(copy),
            "PYTHONPATH": ":".join(map(str, paths)),
            "PYTHONDONTWRITEBYTECODE": "1",
            "RUFF_NO_CACHE": "true",
        }

    def _install(self, copy: Path, deps: Path, args: list[str]) -> CommandResult:
        argv = [*shlex.split(PIP), "--target", str(deps), *args]
        env = self._env(copy, None, network=True)
        return CommandResult(INSTALL_COMMAND, *_run(argv, self.timeout, copy, env))

    def _check(self, copy: Path, deps: Path | None, command: str) -> CommandResult:
        env = self._env(copy, deps, network=False)
        try:
            return CommandResult(command, *_run(shlex.split(command), self.timeout, copy, env))
        except FileNotFoundError as exc:
            return CommandResult(command, 127, str(exc), 0.0)
