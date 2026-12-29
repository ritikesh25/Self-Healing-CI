"""Write the pull request text and the machine-readable result."""

from __future__ import annotations

import json
from pathlib import Path

from .logs import clean
from .models import HealResult, Outcome


def _quote(text: str, limit: int = 1500) -> str:
    """Show model-written text as inert text: no mentions, links, images or hidden comments.

    The model has read untrusted input, so what it writes is untrusted as well.
    """
    text = clean(text)[:limit].replace("~~~", "~ ~ ~")
    return f"~~~text\n{text}\n~~~"


def _code_line(text: str) -> str:
    return text.replace("\n", " ")[:300]


def to_markdown(result: HealResult) -> str:
    title = {
        Outcome.HEALED: "A verified fix is ready for review",
        Outcome.DECLINED: "This failure needs a person",
        Outcome.EXHAUSTED: "No verified fix found",
        Outcome.NOT_REPRODUCED: "The failure could not be reproduced",
        Outcome.ERROR: "The repair run itself failed",
    }[result.outcome]
    parts = [f"## {title}", f"Failure type: **{result.kind}**"]
    if result.root_cause:
        parts += ["### Root cause", _quote(result.root_cause)]
    if result.summary:
        parts += ["### Explanation", _quote(result.summary)]
    if result.warnings:
        parts += [
            "### Look at this first",
            "\n".join(f"- {_code_line(w)}" for w in result.warnings),
        ]
    if result.blocked_edits:
        parts += [
            "### Refused edits",
            "The agent tried these changes and the policy stopped them:",
            "\n".join(f"- {_code_line(b)}" for b in result.blocked_edits[:10]),
        ]
    if result.before:
        checks = ["Before:", *result.before]
        if result.after:
            checks += ["", "After, in a clean copy:", *result.after]
        parts += ["### Checks", _quote("\n".join(checks))]
    parts.append(
        f"_{result.attempts} attempt(s), {result.usage.calls} model calls, "
        f"about ${result.usage.cost_usd:.3f} at list price, {result.seconds:.0f} s. "
        "The explanation was written by a model. Review the diff before merging._"
    )
    return "\n\n".join(parts) + "\n"


def write(result: HealResult, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    (out / "report.md").write_text(to_markdown(result), encoding="utf-8")
    (out / "fix.patch").write_bytes(result.patch.encode("utf-8"))
