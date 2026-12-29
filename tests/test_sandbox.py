"""The isolation claims in the README, checked against real containers."""

import subprocess

import pytest

from ci_medic.sandbox import IMAGE, DockerSandbox, _requirement_args


def _available():
    try:
        done = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
    except FileNotFoundError:
        return False
    return done.returncode == 0


docker = pytest.mark.skipif(not _available(), reason=f"needs Docker and the {IMAGE} image")


def _python(tmp_path, code, timeout=60):
    project = tmp_path / "p"
    project.mkdir()
    (project / "probe.py").write_text(code)
    with DockerSandbox(timeout) as sandbox:
        return sandbox.run_checks(project, ("python probe.py",)).results[0], project


@docker
def test_no_network(tmp_path):
    code = "import socket\nsocket.create_connection(('1.1.1.1', 443), 3)\n"
    result, _ = _python(tmp_path, code)
    assert not result.ok and "unreachable" in result.output


@docker
def test_no_credentials_and_no_root(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "canary-value")
    code = "import os\nprint(dict(os.environ), os.getuid())\nopen('/etc/x', 'w')\n"
    result, _ = _python(tmp_path, code)
    assert "canary-value" not in result.output
    assert "65534" in result.output
    assert "Read-only file system" in result.output


@docker
def test_the_project_is_a_throwaway_copy(tmp_path):
    result, project = _python(tmp_path, "open('probe.py', 'w').write('changed')\n")
    assert result.ok
    assert "changed'" in (project / "probe.py").read_text()  # still the original source


@docker
def test_timeouts_stop_the_container(tmp_path):
    result, _ = _python(tmp_path, "while True: pass\n", timeout=4)
    assert result.timed_out and not result.ok
    running = subprocess.run(["docker", "ps", "--format", "{{.Command}}"], capture_output=True)
    assert b"probe.py" not in running.stdout


def test_requirement_sources(tmp_path):
    assert _requirement_args(tmp_path)[0] == []
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["a", "--evil"]\n')
    args, key = _requirement_args(tmp_path)
    assert args == ["--", "a", "--evil"]
    (tmp_path / "requirements.txt").write_text("a\n")
    assert _requirement_args(tmp_path)[0] == ["-r", "requirements.txt"]
    assert _requirement_args(tmp_path)[1] != key
