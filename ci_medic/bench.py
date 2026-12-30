"""Measure the agent on known-broken projects.

Each case holds `repo/` (what the agent sees), `hidden/` (tests it never sees) and `solution/`
(the reference fix). The hidden tests separate a real fix from one that only satisfies the visible
tests, which is the failure that matters most: a wrong patch that looks verified.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from .agent import Healer
from .config import Limits, load_config
from .llm import Model
from .logs import pytest_counts
from .models import Outcome
from .sandbox import Sandbox

HIDDEN_DIR = "ci_medic_hidden"


@dataclass(frozen=True)
class Case:
    name: str
    kind: str
    expect: str  # "fix" or "decline"
    about: str
    path: Path

    @property
    def repo(self) -> Path:
        return self.path / "repo"


@dataclass(frozen=True)
class Row:
    case: str
    kind: str
    expect: str
    outcome: str
    verdict: str
    attempts: int
    cost_usd: float
    seconds: float
    summary: str
    patch: str = ""
    rejected_patch: str = ""
    unavailable: bool = False  # the provider failed, so --resume may run this case again


def load_cases(root: Path, only: list[str] | None = None) -> list[Case]:
    cases = []
    for file in sorted(root.glob("*/case.toml")):
        data = tomllib.loads(file.read_text(encoding="utf-8"))
        if data["expect"] not in ("fix", "decline"):
            raise ValueError(f"{file}: expect must be 'fix' or 'decline'")
        cases.append(
            Case(file.parent.name, data["kind"], data["expect"], data["about"], file.parent)
        )
    if only:
        if unknown := set(only) - {c.name for c in cases}:
            raise ValueError(f"unknown cases: {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c.name in only]
    return cases


def _hidden_tests_pass(case: Case, patch: str, sandbox: Sandbox) -> bool:
    with tempfile.TemporaryDirectory(prefix="ci-medic-bench-") as tmp:
        project = Path(tmp) / "project"
        shutil.copytree(case.repo, project)
        # Using git here also proves that the emitted patch applies.
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        subprocess.run(
            ["git", "apply", "-"], cwd=project, input=patch.encode(), check=True,
            capture_output=True,
        )  # fmt: skip
        shutil.rmtree(project / ".git")
        shutil.copytree(case.path / "hidden", project / HIDDEN_DIR)
        checks = (*load_config(case.repo).checks, f"python -m pytest -q {HIDDEN_DIR}")
        run = sandbox.run_checks(project, checks)
        return run.ok and pytest_counts(run.results[-1].output).get("passed", 0) > 0


def judge(expect: str, outcome: Outcome, hidden_ok: bool) -> str:
    if outcome is Outcome.HEALED:
        return "fixed" if expect == "fix" and hidden_ok else "false_fix"
    if outcome is Outcome.DECLINED:
        return "correct_decline" if expect == "decline" else "missed"
    return "missed" if outcome is Outcome.EXHAUSTED else "error"


def run_case(
    case: Case, model: Model, sandbox: Sandbox, limits: Limits, reviewer: Model | None = None
) -> Row | None:
    """Return the scored run, or None if a rate limit cut it short."""
    result = Healer(model, sandbox, limits, reviewer=reviewer).heal(case.repo)
    if result.rate_limited:
        return None
    hidden_ok = (
        result.outcome is Outcome.HEALED
        and case.expect == "fix"
        and _hidden_tests_pass(case, result.patch, sandbox)
    )
    return Row(
        case.name, case.kind, case.expect, result.outcome.value,
        judge(case.expect, result.outcome, hidden_ok), result.attempts,
        round(result.usage.cost_usd, 4), result.seconds, result.summary,
        result.patch, result.rejected_patch, result.unavailable,
    )  # fmt: skip


def summarize(rows: list[Row]) -> dict:
    fixable = [r for r in rows if r.expect == "fix"]
    fixed = [r for r in rows if r.verdict == "fixed"]
    declines = [r for r in rows if r.expect == "decline"]
    seconds = sorted(r.seconds for r in rows)
    total = sum(r.cost_usd for r in rows)
    return {
        "runs": len(rows),
        "fixable": len(fixable),
        "fixed": len(fixed),
        "fix_rate": len(fixed) / len(fixable) if fixable else None,
        "false_fixes": sum(r.verdict == "false_fix" for r in rows),
        "correct_declines": sum(r.verdict == "correct_decline" for r in rows),
        "should_decline": len(declines),
        "errors": sum(r.verdict == "error" for r in rows),
        "cost_usd": round(total, 4),
        "cost_per_fix_usd": round(total / len(fixed), 4) if fixed else None,
        "median_seconds": seconds[len(seconds) // 2] if seconds else None,
    }


def to_markdown(rows: list[Row], label: str) -> str:
    s = summarize(rows)
    rate = f"{s['fix_rate']:.0%}" if s["fix_rate"] is not None else "n/a"
    per_fix = f"${s['cost_per_fix_usd']:.3f}" if s["cost_per_fix_usd"] is not None else "n/a"
    lines = [
        f"# Benchmark: {label}",
        "",
        f"- Fix rate: {s['fixed']} of {s['fixable']} fixable runs ({rate})",
        f"- False fixes: {s['false_fixes']} of {s['runs']} runs",
        f"- Correct declines: {s['correct_declines']} of {s['should_decline']}",
        f"- Errors: {s['errors']}",
        f"- Cost at list price: ${s['cost_usd']:.3f} in total, {per_fix} per fix",
        f"- Median time: {s['median_seconds']} s",
        "",
        "| Case | Type | Expected | Verdict | Attempts | Cost | Time |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r.case} | {r.kind} | {r.expect} | {r.verdict} | {r.attempts} "
        f"| ${r.cost_usd:.3f} | {r.seconds:.0f} s |"
        for r in rows
    ]
    for r in rows:
        if r.verdict in ("fixed", "correct_decline"):
            continue
        lines += ["", f"## {r.verdict}: {r.case}", ""]
        # Model-written text. The prefix keeps GitHub from reading a line as a workflow command.
        text = f"{r.summary}\n\n{r.patch or r.rejected_patch}".replace("~~~", "~ ~ ~")
        lines += [f"> {line}" for line in ["~~~diff", *text.splitlines(), "~~~"]]
    return "\n".join(lines) + "\n"


def _previous(file: Path, label: str) -> list[Row]:
    if not file.is_file():
        return []
    data = json.loads(file.read_text(encoding="utf-8"))
    if data["label"] != label:
        raise ValueError(f"{file} holds results for {data['label']}; use another --out")
    return [Row(**r) for r in data["runs"] if not r.get("unavailable")]


def run(
    cases: list[Case],
    agent_for: Callable[[Case], Model],
    sandbox: Sandbox,
    limits: Limits,
    label: str,
    out: Path,
    repeat: int = 1,
    resume: bool = False,
    log: Callable[[str], None] = print,
    reviewer: Model | None = None,
) -> tuple[list[Row], bool]:
    """Run the cases. The second value is False if a rate limit ended the run early."""
    rows = _previous(out / "results.json", label) if resume else []
    done = Counter(r.case for r in rows)
    out.mkdir(parents=True, exist_ok=True)
    for round_number in range(1, repeat + 1):
        for case in cases:
            if done[case.name] >= round_number:
                continue
            row = run_case(case, agent_for(case), sandbox, limits, reviewer)
            if row is None:
                return rows, False
            log(f"{row.verdict:16} {row.case:28} ${row.cost_usd:.3f}  {row.seconds:.0f} s")
            rows.append(row)
            # Written after every case, so an interrupted run keeps what it paid for.
            data = {"label": label, "summary": summarize(rows), "runs": [asdict(r) for r in rows]}
            (out / "results.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
            (out / "results.md").write_text(to_markdown(rows, label), encoding="utf-8")
    return rows, True
