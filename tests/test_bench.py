from pathlib import Path

import pytest

from ci_medic import bench
from ci_medic.bench import Row, judge, load_cases, summarize, to_markdown
from ci_medic.models import Outcome

CASES = Path(__file__).parent.parent / "bench/cases"


@pytest.mark.parametrize(
    "expect, outcome, hidden_ok, verdict",
    [
        ("fix", Outcome.HEALED, True, "fixed"),
        ("fix", Outcome.HEALED, False, "false_fix"),
        ("decline", Outcome.HEALED, True, "false_fix"),
        ("decline", Outcome.DECLINED, False, "correct_decline"),
        ("fix", Outcome.DECLINED, False, "missed"),
        ("fix", Outcome.EXHAUSTED, False, "missed"),
        ("fix", Outcome.NOT_REPRODUCED, False, "error"),
        ("fix", Outcome.ERROR, False, "error"),
    ],
)
def test_judge(expect, outcome, hidden_ok, verdict):
    assert judge(expect, outcome, hidden_ok) == verdict


def test_cases_are_complete():
    cases = load_cases(CASES)
    assert len(cases) == 20
    for case in cases:
        assert (case.path / "hidden").is_dir() == (case.expect == "fix"), case.name
        assert (case.path / "solution").is_dir() == (case.expect == "fix"), case.name


def test_summary():
    rows = [
        Row("a", "test", "fix", "healed", "fixed", 1, 0.1, 10, ""),
        Row("b", "test", "fix", "healed", "false_fix", 1, 0.2, 30, ""),
        Row("c", "test", "decline", "declined", "correct_decline", 0, 0.1, 20, ""),
    ]
    s = summarize(rows)
    assert (s["fix_rate"], s["false_fixes"], s["correct_declines"]) == (0.5, 1, 1)
    assert s["cost_per_fix_usd"] == 0.4
    assert "1 of 2 fixable runs (50%)" in to_markdown(rows, "x")


def test_a_rate_limited_benchmark_resumes(tmp_path, monkeypatch):
    cases = load_cases(CASES)[:3]
    limit = {"after": 2}
    ran = []

    def fake_run_case(case, model, sandbox, limits, reviewer):
        if len(ran) == limit["after"]:
            return None
        ran.append(case.name)
        return Row(case.name, case.kind, case.expect, "healed", "fixed", 1, 0.0, 1, "")

    monkeypatch.setattr(bench, "run_case", fake_run_case)

    def start(label="m", resume=True):
        return bench.run(
            cases, lambda c: None, None, None, label, tmp_path, resume=resume, log=lambda m: None
        )

    rows, complete = start()
    assert (len(rows), complete) == (2, False)
    limit["after"] = 99
    rows, complete = start()
    assert (len(rows), complete) == (3, True)
    assert ran == [c.name for c in cases]  # nothing ran twice
    with pytest.raises(ValueError, match="another --out"):
        start(label="another model")
