"""Plain data types shared by the other modules."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum


class Kind(StrEnum):
    TEST = "test"
    LINT = "lint"
    DEPENDENCY = "dependency"
    UNKNOWN = "unknown"


class Outcome(StrEnum):
    HEALED = "healed"  # verified in a clean copy; ready for human review
    DECLINED = "declined"  # the agent judged that a person has to decide
    EXHAUSTED = "exhausted"  # ran out of attempts, turns or budget
    NOT_REPRODUCED = "not_reproduced"  # the build passes here: flaky or environment-specific
    ERROR = "error"  # model or infrastructure problem


@dataclass(frozen=True)
class CommandResult:
    command: str
    exit_code: int
    output: str
    seconds: float
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@dataclass(frozen=True)
class CheckRun:
    """Every configured check, run once against one copy of the project."""

    results: tuple[CommandResult, ...]

    @property
    def ok(self) -> bool:
        return bool(self.results) and all(r.ok for r in self.results)

    @property
    def failures(self) -> tuple[CommandResult, ...]:
        return tuple(r for r in self.results if not r.ok)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cost_usd += other.cost_usd
        self.calls += other.calls


@dataclass
class HealResult:
    outcome: Outcome
    kind: Kind = Kind.UNKNOWN
    root_cause: str = ""
    summary: str = ""
    patch: str = ""
    rejected_patch: str = ""  # passed every check, but the review turned it down
    attempts: int = 0
    warnings: list[str] = field(default_factory=list)
    blocked_edits: list[str] = field(default_factory=list)
    before: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    seconds: float = 0.0
    rate_limited: bool = False
    unavailable: bool = False

    def to_dict(self) -> dict:
        return asdict(self)
