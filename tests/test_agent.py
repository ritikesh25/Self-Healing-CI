"""The loop, driven by scripts and by a fake sandbox that needs neither Docker nor a network."""

import pytest

from ci_medic import report
from ci_medic.agent import TOOLS, Healer
from ci_medic.config import Limits
from ci_medic.llm import Turn
from ci_medic.models import CheckRun, CommandResult, Outcome, Usage
from ci_medic.scripted import SUBMIT, ScriptedModel

COMMAND = "python -m pytest -q"


class FakeSandbox:
    """The build passes once app.py contains `good`."""

    def __init__(self, passing="2 passed in 0.1s"):
        self.passing = passing
        self.projects = []

    def run_checks(self, project, checks):
        self.projects.append(project)
        if "good" in (project / "app.py").read_text():
            return CheckRun((CommandResult(COMMAND, 0, self.passing, 0.1),))
        return CheckRun((CommandResult(COMMAND, 1, "1 failed, 1 passed in 0.1s", 0.1),))


@pytest.fixture
def project(tmp_path):
    (tmp_path / "p").mkdir()
    (tmp_path / "p/app.py").write_text("x = 'bad'\n")
    (tmp_path / "p/test_app.py").write_text("")
    return tmp_path / "p"


def edit(old, new, path="app.py"):
    return ("edit_file", {"path": path, "old_text": old, "new_text": new})


def test_heals_and_verifies_in_a_separate_copy(project):
    sandbox = FakeSandbox()
    result = Healer(ScriptedModel([edit("bad", "good"), SUBMIT]), sandbox).heal(project)
    assert result.outcome is Outcome.HEALED
    assert "+x = 'good'" in result.patch
    assert sandbox.projects[0] != sandbox.projects[-1]
    assert (project / "app.py").read_text() == "x = 'bad'\n"  # the original is untouched


def test_a_wrong_fix_is_rejected_and_can_be_retried(project):
    calls = [edit("bad", "worse"), SUBMIT, edit("worse", "good"), SUBMIT]
    model = ScriptedModel(calls)
    result = Healer(model, FakeSandbox()).heal(project)
    assert (result.outcome, result.attempts) == (Outcome.HEALED, 2)
    reply = model.seen[2][-1]["content"][0]
    assert reply["is_error"] and "still fail" in reply["content"]


def test_a_green_run_without_tests_is_not_a_fix(project):
    calls = [edit("bad", "good"), SUBMIT, SUBMIT, SUBMIT]
    result = Healer(ScriptedModel(calls), FakeSandbox(passing="")).heal(project)
    assert result.outcome is Outcome.EXHAUSTED
    assert "did not report any passing test" in result.summary
    assert result.patch == ""


def test_submitting_nothing_is_rejected(project):
    result = Healer(ScriptedModel([SUBMIT] * 3), FakeSandbox()).heal(project)
    assert result.outcome is Outcome.EXHAUSTED


def test_protected_edits_come_back_as_errors_and_reach_the_report(project):
    model = ScriptedModel([edit("", "x", "tests/conftest.py")])
    result = Healer(model, FakeSandbox()).heal(project)
    assert result.outcome is Outcome.DECLINED
    assert "protected" in result.blocked_edits[0]
    assert "Refused edits" in report.to_markdown(result)


def test_a_passing_build_is_not_touched(project):
    (project / "app.py").write_text("good")
    model = ScriptedModel([])
    assert Healer(model, FakeSandbox()).heal(project).outcome is Outcome.NOT_REPRODUCED
    assert model.seen == []


@pytest.mark.parametrize(
    "call", [("shell", {}), ("read_file", {"path": "app.py"}), ("search", {"text": 5})]
)
def test_invalid_calls_are_reported_to_the_model(project, call):
    model = ScriptedModel([call])
    Healer(model, FakeSandbox()).heal(project)
    assert model.seen[1][-1]["content"][0]["is_error"]


def test_history_is_append_only(project):
    model = ScriptedModel([("list_files", {}), ("search", {"text": "bad"}), ("run_checks", {})])
    Healer(model, FakeSandbox()).heal(project)
    for shorter, longer in zip(model.seen, model.seen[1:], strict=False):
        assert longer[: len(shorter)] == shorter


class StubModel:
    def __init__(self, turn):
        self.turn = turn

    def step(self, system, tools, messages):
        return self.turn


def test_the_budget_stops_the_loop(project):
    turn = Turn([], "end_turn", usage=Usage(cost_usd=0.4, calls=1))
    result = Healer(StubModel(turn), FakeSandbox(), Limits(max_cost_usd=1)).heal(project)
    assert result.outcome is Outcome.EXHAUSTED
    assert result.usage.calls == 3


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_calls_from_an_unfinished_turn_never_run(project, stop):
    call = ScriptedModel([edit("bad", "good")]).step("", [], [])
    turn = Turn(call.content, stop, call.tool_calls)
    result = Healer(StubModel(turn), FakeSandbox()).heal(project)
    assert result.outcome is Outcome.ERROR
    assert stop in result.summary


def test_model_text_cannot_break_out_of_the_report(project):
    evil = ("give_up", {"reason": "~~~\n@everyone ![x](http://evil.example/)"})
    text = report.to_markdown(Healer(ScriptedModel([evil]), FakeSandbox()).heal(project))
    body = text.split("### Explanation")[1]
    assert body.index("~~~text") < body.index("@everyone") < body.index("\n~~~\n")


def test_tool_schemas_are_strict():
    for tool in TOOLS:
        schema = tool["input_schema"]
        assert tool["strict"] and schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
