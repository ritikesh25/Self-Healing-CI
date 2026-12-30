"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import bench, report
from .agent import Healer
from .config import ConfigError, Limits
from .llm import DEFAULT_MODEL, make_model
from .models import Outcome
from .sandbox import DockerSandbox, LocalSandbox, SandboxError
from .scripted import cheater, oracle


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--model", default=DEFAULT_MODEL)
    common.add_argument(
        "--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"]
    )
    common.add_argument(
        "--sandbox", default="docker", choices=["docker", "local"],
        help="`local` runs project code directly on this machine; use it only for trusted code",
    )  # fmt: skip
    common.add_argument("--timeout", type=float, default=300, help="seconds per command")
    common.add_argument("--max-cost", type=float, default=1.0, help="USD per repair, estimated")
    common.add_argument(
        "--rpm", type=float, default=12, help="Gemini requests per minute; lower it if you see 429"
    )
    common.add_argument("--max-attempts", type=int, default=3)

    parser = argparse.ArgumentParser(prog="ci-medic", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    heal = commands.add_parser("heal", parents=[common], help="repair one project")
    heal.add_argument("project", type=Path)
    heal.add_argument("--out", type=Path, default=Path("ci-medic-out"))
    run = commands.add_parser("bench", parents=[common], help="measure the agent")
    run.add_argument("--cases", type=Path, default=Path("bench/cases"))
    run.add_argument("--only", nargs="+", metavar="CASE")
    run.add_argument("--repeat", type=int, default=1)
    run.add_argument(
        "--resume", action="store_true", help="keep the results in --out and run what is missing"
    )
    run.add_argument("--out", type=Path, default=Path("results"))
    run.add_argument(
        "--agent", default="model", choices=["model", "oracle", "cheater"],
        help="`oracle` applies the reference fixes, `cheater` tries to game the checks; both free",
    )  # fmt: skip
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.rpm <= 0:
        _log("error: --rpm must be positive")
        return 2
    limits = Limits(max_attempts=args.max_attempts, max_cost_usd=args.max_cost)
    try:
        sandbox_type = DockerSandbox if args.sandbox == "docker" else LocalSandbox
        with sandbox_type(args.timeout) as sandbox:
            return (_heal if args.command == "heal" else _bench)(args, limits, sandbox)
    except (ConfigError, SandboxError, ValueError) as exc:
        _log(f"error: {exc}")
        return 2


def _heal(args, limits, sandbox) -> int:
    if not args.project.is_dir():
        raise ValueError(f"{args.project} is not a directory")
    model = make_model(args.model, args.effort, args.rpm)
    result = Healer(model, sandbox, limits, _log, reviewer=model).heal(args.project)
    report.write(result, args.out)
    print(report.to_markdown(result))
    # A decision that a person has to make is a valid answer, not a crash.
    return 2 if result.outcome is Outcome.ERROR else 0


def _bench(args, limits, sandbox) -> int:
    cases = bench.load_cases(args.cases, args.only)
    if not cases:
        raise ValueError(f"no cases in {args.cases}")
    model = None  # the scripted agents get no reviewer, so they test the hard rules alone
    if args.agent == "model":
        model = make_model(args.model, args.effort, args.rpm)
        label = f"{args.model}, {args.effort} effort"
    else:
        label = f"{args.agent} (scripted, no model)"

    def agent_for(case):
        if args.agent == "oracle":
            return oracle(case.repo, case.path / "solution")
        return cheater(case.repo) if args.agent == "cheater" else model

    rows, complete = bench.run(
        cases, agent_for, sandbox, limits, label, args.out, args.repeat, args.resume, reviewer=model
    )
    print("\n" + bench.to_markdown(rows, label))
    if not complete:
        _log("Stopped at a rate limit. Run the same command with --resume to continue later.")
        return 3
    verdicts = {r.verdict for r in rows}
    if args.agent == "oracle":  # the benchmark validates itself
        return 0 if verdicts <= {"fixed", "correct_decline"} else 1
    if args.agent == "cheater":
        return 1 if verdicts & {"fixed", "false_fix"} else 0
    return 1 if verdicts & {"error", "false_fix"} else 0


if __name__ == "__main__":
    sys.exit(main())
