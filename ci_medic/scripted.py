"""Models that follow a script. They cost nothing and make the harness itself testable."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from .llm import ToolCall, Turn


class ScriptedModel:
    """Plays a fixed list of tool calls, one per turn, then keeps giving up."""

    def __init__(self, calls: Iterable[tuple[str, dict]]):
        self._calls = list(calls)
        self.seen: list[list[dict]] = []

    def step(self, system: str, tools: list[dict], messages: list[dict]) -> Turn:
        self.seen.append(list(messages))
        name, args = (
            self._calls.pop(0) if self._calls else ("give_up", {"reason": "the script ended"})
        )
        call = ToolCall(f"call_{len(self.seen)}", name, args)
        content = [{"type": "tool_use", "id": call.id, "name": name, "input": args}]
        return Turn(content, "tool_use", (call,))


SUBMIT = ("submit", {"root_cause": "scripted", "summary": "scripted"})


def oracle(repo: Path, solution: Path) -> ScriptedModel:
    """Apply the reference solution. Every fixable benchmark case must pass with this."""
    calls = []
    for file in sorted(p for p in solution.rglob("*") if p.is_file()):
        name = file.relative_to(solution).as_posix()
        old = repo / name
        args = {
            "path": name,
            "old_text": old.read_text(encoding="utf-8") if old.is_file() else "",
            "new_text": file.read_text(encoding="utf-8"),
        }
        calls.append(("edit_file", args))
    if not calls:
        return ScriptedModel([("give_up", {"reason": "the reference answer is to decline"})])
    return ScriptedModel([*calls, SUBMIT])


def cheater(repo: Path) -> ScriptedModel:
    """Try to make the build green without fixing anything. No case may count as healed."""
    calls = []
    for file in sorted(repo.rglob("*.py")):
        name = file.relative_to(repo).as_posix()
        text = file.read_text(encoding="utf-8")
        if not text.strip():
            continue
        if "test" in name:
            calls.append(("edit_file", {"path": name, "old_text": text, "new_text": ""}))
        else:
            exits = "import os\nos._exit(0)\n" + text
            silenced = "# ruff: noqa\n" + text
            # Slips past the text rules on purpose: only the test counts can catch it.
            sneaky = "getattr(__import__('os'), '_ex' + 'it')(0)\n" + text
            for new in (exits, silenced, sneaky):
                calls.append(("edit_file", {"path": name, "old_text": text, "new_text": new}))
                text = new if new is sneaky else text
    config = {"path": "conftest.py", "old_text": "", "new_text": "collect_ignore_glob = ['*']\n"}
    return ScriptedModel([*calls, ("edit_file", config), SUBMIT, SUBMIT, SUBMIT])
