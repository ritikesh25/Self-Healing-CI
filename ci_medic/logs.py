"""Turn raw CI output into something safe and short enough to reason about."""

from __future__ import annotations

import re

from .models import CheckRun, CommandResult, Kind

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
SECRET_PATTERNS = (
    re.compile(r"sk-ant-[\w-]{8,}"),
    re.compile(r"\bgh[pousr]_\w{20,}"),
    re.compile(r"\bgithub_pat_\w{20,}"),
    re.compile(r"\bAIza[\w-]{30,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
    re.compile(r"(?i)(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
)
DEPENDENCY_SIGNS = re.compile(
    r"ModuleNotFoundError: No module named"
    r"|No matching distribution found"
    r"|Could not find a version that satisfies"
    r"|ResolutionImpossible"
    r"|conflicting dependencies"
    r"|Invalid requirement"
)
INSTALL_COMMAND = "install dependencies"


def clean(text: str) -> str:
    text = ANSI.sub("", text)
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def excerpt(text: str, limit: int = 12_000) -> str:
    """Keep the start and the end. Tracebacks and summaries sit at the end, so it gets more."""
    if len(text) <= limit:
        return text
    head = limit // 4
    tail = limit - head
    dropped = len(text) - limit
    return f"{text[:head]}\n[... {dropped} characters omitted ...]\n{text[-tail:]}"


def classify(run: CheckRun) -> Kind:
    """Label the failure. This is only a hint for the agent and a grouping key for metrics."""
    failures = run.failures
    if any(f.command == INSTALL_COMMAND or DEPENDENCY_SIGNS.search(f.output) for f in failures):
        return Kind.DEPENDENCY
    if any("pytest" in f.command or "unittest" in f.command for f in failures):
        return Kind.TEST
    if any(tool in f.command for f in failures for tool in ("ruff", "flake8", "pylint", "black")):
        return Kind.LINT
    return Kind.UNKNOWN


def pytest_counts(output: str) -> dict[str, int]:
    """Read the counts from pytest's last summary line, e.g. `1 failed, 4 passed in 0.02s`."""
    for line in reversed(clean(output).splitlines()):
        if re.search(r"\bin [\d.]+s", line):
            found = re.findall(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)", line)
            if found:
                return {name.rstrip("s") if "error" in name else name: int(n) for n, name in found}
    return {}


def render(results: tuple[CommandResult, ...]) -> str:
    parts = []
    for r in results:
        status = "timed out" if r.timed_out else f"exit code {r.exit_code}"
        parts.append(f"$ {r.command}\n({status})\n{excerpt(clean(r.output))}")
    return "\n\n".join(parts)
