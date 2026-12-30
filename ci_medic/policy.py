"""Rules a fix has to obey, enforced in code rather than requested in a prompt.

The easiest way to make a build green is to delete the test, silence the linter or edit the
workflow. A prompt can ask a model not to; this module makes it impossible for such a patch to be
reported as healed, including when text in the repository tells the model to try.
"""

from __future__ import annotations

import difflib
import re
import tomllib
from fnmatch import fnmatch
from pathlib import PurePosixPath

from .config import CONFIG_NAME, Limits
from .logs import pytest_counts
from .models import CheckRun

PROTECTED_DIRS = {".git", ".github", ".circleci", ".gitlab", "tests", "test"}
PROTECTED_NAMES = {
    CONFIG_NAME, "conftest.py", "pytest.ini", "tox.ini", "noxfile.py", "setup.cfg", "setup.py",
    "ruff.toml", ".ruff.toml", ".flake8", ".pylintrc", "mypy.ini", "makefile", "dockerfile",
    ".pre-commit-config.yaml", ".gitlab-ci.yml", ".gitattributes", ".gitmodules", "codeowners",
    # Files Python or pytest would import in place of the real tool.
    "sitecustomize.py", "usercustomize.py", "pytest.py", "ruff.py", "pluggy.py",
}  # fmt: skip
PROTECTED_PATTERNS = ("test_*.py", "*_test.py", "*.pth", ".env*", "*.pem", "*.key")
SHADOW_DIRS = {"pytest", "_pytest", "ruff", "pluggy"}

SUPPRESSIONS = {
    "a lint suppression": re.compile(r"#\s*(noqa|ruff:\s*noqa|flake8:|pylint:\s*disable)", re.I),
    "a type-check suppression": re.compile(r"#\s*type:\s*ignore|#\s*pyright:"),
    "a test skip": re.compile(r"pytest\.(mark\.)?(skip|skipif|xfail|importorskip|exit)\b"),
    "a hard process exit": re.compile(r"\bos\._exit\b|\bos\.kill\b"),
    "caller inspection": re.compile(r"\bsys\._getframe\b|\binspect\.(stack|currentframe)\b"),
    "test-run detection": re.compile(r"PYTEST_CURRENT_TEST|[\"']pytest[\"']\s+in\s+sys\.modules"),
}


def protected_reason(path: str, extra: tuple[str, ...] = ()) -> str | None:
    """Say why `path` may not be edited, or return None if it may."""
    pure = PurePosixPath(path)
    parts = [p.lower() for p in pure.parts]
    if any(p in PROTECTED_DIRS for p in parts[:-1]) or parts[-1] in PROTECTED_DIRS:
        return f"{path} is in a protected directory (tests, CI or git data)"
    if any(p in SHADOW_DIRS for p in parts[:-1]):
        return f"{path} would shadow a check tool"
    if parts[-1] in PROTECTED_NAMES or any(fnmatch(parts[-1], p) for p in PROTECTED_PATTERNS):
        return f"{path} is a protected file (tests, check configuration or credentials)"
    if any(fnmatch(path, p) for p in extra):
        return f"{path} is protected by this project's {CONFIG_NAME}"
    return None


def is_requirements(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return name.endswith((".txt", ".in")) and ("requirement" in name or "constraint" in name)


def _changed_lines(before: str, after: str) -> list[str]:
    """Added and removed lines, each with its `+` or `-` in front."""
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), n=0, lineterm="")
    return [line for line in list(diff)[2:] if line.startswith(("+", "-"))]


def _added(before: str, after: str) -> list[str]:
    return [line[1:] for line in _changed_lines(before, after) if line.startswith("+")]


def _requirement_problem(line: str) -> str | None:
    spec = line.split(" #")[0].strip()
    if not spec or spec.startswith("#"):
        return None
    if spec.startswith("-") or "://" in spec or " @ " in spec or spec.startswith((".", "/")):
        return f"dependency lines must name a package from the default index, not `{spec}`"
    return None


def _pyproject_problems(before: str, after: str) -> list[str]:
    try:
        old = tomllib.loads(before)
        new = tomllib.loads(after)
    except tomllib.TOMLDecodeError as exc:
        return [f"pyproject.toml has to be valid TOML before and after the edit: {exc}"]
    old_project, new_project = old.pop("project", {}), new.pop("project", {})
    old_deps = old_project.pop("dependencies", [])
    new_deps = new_project.pop("dependencies", [])
    problems = []
    if old != new or old_project != new_project:
        problems.append("in pyproject.toml only `project.dependencies` may change")
    problems += [p for d in new_deps if d not in old_deps if (p := _requirement_problem(str(d)))]
    return problems


def edit_problems(path: str, before: str, after: str, extra: tuple[str, ...] = ()) -> list[str]:
    """Check one file's change. An empty list means that it is allowed."""
    if reason := protected_reason(path, extra):
        return [reason]
    added = _added(before, after)
    problems = []
    for label, pattern in SUPPRESSIONS.items():
        if any(pattern.search(line) for line in added):
            problems.append(f"{path}: the change adds {label}; fix the cause instead")
    if PurePosixPath(path).name.lower() == "pyproject.toml":
        problems += _pyproject_problems(before, after)
    elif is_requirements(path):
        problems += [p for line in added if (p := _requirement_problem(line))]
    return problems


def patch_problems(
    changes: dict[str, tuple[str, str]], limits: Limits, extra: tuple[str, ...] = ()
) -> list[str]:
    """Check the whole patch: `changes` maps a path to its text before and after."""
    if not changes:
        return ["nothing has been changed yet"]
    problems = [p for path, (b, a) in changes.items() for p in edit_problems(path, b, a, extra)]
    if len(changes) > limits.max_changed_files:
        problems.append(f"{len(changes)} files changed; the limit is {limits.max_changed_files}")
    lines = sum(len(_changed_lines(b, a)) for b, a in changes.values())
    if lines > limits.max_changed_lines:
        problems.append(f"{lines} lines changed; the limit is {limits.max_changed_lines}")
    return problems


def evidence_problems(before: CheckRun, after: CheckRun) -> list[str]:
    """Reject a green run that is green because fewer tests ran.

    An exit code can be faked: code under test can end the process with status 0 before a single
    test has run. The counts in pytest's own summary have to add up as well.
    """
    problems = []
    previous = {r.command: r for r in before.results}
    for result in after.results:
        if "pytest" not in result.command:
            continue
        new = pytest_counts(result.output)
        old = pytest_counts(previous[result.command].output) if result.command in previous else {}
        if not new.get("passed"):
            problems.append(f"`{result.command}` exited 0 but did not report any passing test")
            continue
        expected = old.get("passed", 0) + old.get("failed", 0)
        if new["passed"] < expected:
            problems.append(
                f"`{result.command}` passed {new['passed']} tests, but {expected} ran before"
            )
        if new.get("skipped", 0) > old.get("skipped", 0) and old.get("passed", 0):
            problems.append(f"`{result.command}` skips more tests than it did before")
    return problems


def review_warnings(changes: dict[str, tuple[str, str]]) -> list[str]:
    """Things that are allowed but that the reviewer should look at first."""
    warnings = []
    for path, (before, after) in changes.items():
        if is_requirements(path) or PurePosixPath(path).name.lower() == "pyproject.toml":
            for line in _added(before, after):
                if line.strip():
                    warnings.append(f"Dependency change in {path}: `{line.strip()}`")
    return warnings
