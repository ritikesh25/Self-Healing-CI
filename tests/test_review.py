import pytest

from ci_medic.agent import Healer
from ci_medic.bench import Row, to_markdown
from ci_medic.config import Limits
from ci_medic.models import Outcome
from ci_medic.scripted import SUBMIT, ScriptedModel
from tests.test_agent import FakeSandbox, edit


@pytest.fixture
def project(tmp_path):
    (tmp_path / "p/tests").mkdir(parents=True)
    (tmp_path / "p/app.py").write_text("x = 'bad'\n")
    (tmp_path / "p/tests/test_app.py").write_text("# the test\n")
    return tmp_path / "p"


def verdict(decision):
    return ("verdict", {"decision": decision, "reason": f"because {decision}"})


def heal(project, agent, reviewer, **limits):
    return Healer(agent, FakeSandbox(), Limits(**limits), reviewer=reviewer).heal(project)


def test_accepted(project):
    reviewer = ScriptedModel([verdict("accept")])
    result = heal(project, ScriptedModel([edit("bad", "good"), SUBMIT]), reviewer)
    assert result.outcome is Outcome.HEALED
    prompt = reviewer.seen[0][0]["content"]
    assert "+x = 'good'" in prompt and "x = 'bad'" in prompt
    assert "scripted" not in prompt  # the agent's own explanation is withheld


def test_needs_person_becomes_a_decline_without_a_patch(project):
    agent = ScriptedModel([edit("bad", "good"), SUBMIT])
    result = heal(project, agent, ScriptedModel([verdict("needs_person")]))
    assert result.outcome is Outcome.DECLINED
    assert result.summary == "because needs_person"
    assert result.patch == "" and "good" in result.rejected_patch


def test_a_forced_fix_goes_back_to_the_agent(project):
    agent = ScriptedModel([edit("bad", "good"), SUBMIT, edit("good", "good!"), SUBMIT])
    result = heal(project, agent, ScriptedModel([verdict("forced"), verdict("accept")]))
    assert (result.outcome, result.attempts) == (Outcome.HEALED, 2)
    assert "because forced" in agent.seen[2][-1]["content"][0]["content"]


@pytest.mark.parametrize("answer", [verdict("fine"), ("other", {}), ("verdict", {"reason": 1})])
def test_no_valid_verdict_means_no_fix(project, answer):
    agent = ScriptedModel([edit("bad", "good"), SUBMIT])
    result = heal(project, agent, ScriptedModel([answer] * 3))
    assert result.outcome is Outcome.ERROR and result.patch == ""


def test_the_reviewer_is_not_asked_about_a_failing_patch(project):
    reviewer = ScriptedModel([])
    heal(project, ScriptedModel([edit("bad", "worse"), SUBMIT]), reviewer)
    assert reviewer.seen == []


def test_false_fixes_are_printed_safely():
    row = Row("a", "test", "fix", "healed", "false_fix", 1, 0, 1, "::error::x", "~~~\n+bad\n")
    text = to_markdown([row], "m")
    assert "> ::error::x" in text and "> +bad" in text
    assert text.count("~~~") == 2
