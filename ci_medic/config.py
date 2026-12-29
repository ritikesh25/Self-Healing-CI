"""Project configuration, read from `.ci-medic.toml` with sensible detection when it is absent.

The file comes from the commit under repair, so it is untrusted. It can choose which commands run
(they run in the sandbox) and it can only *add* protected paths, never remove the built-in ones.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_NAME = ".ci-medic.toml"


@dataclass(frozen=True)
class Limits:
    """Set by the operator on the command line, never by the repository under repair."""

    max_attempts: int = 3
    max_turns: int = 30
    max_cost_usd: float = 1.00
    max_changed_files: int = 5
    max_changed_lines: int = 200


@dataclass(frozen=True)
class ProjectConfig:
    checks: tuple[str, ...]
    protected: tuple[str, ...] = field(default=())


class ConfigError(ValueError):
    pass


def _toml(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path.name} is not valid TOML: {exc}") from exc


def _strings(data: dict, key: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{CONFIG_NAME}: `{key}` must be a list of strings")
    return tuple(value)


def load_config(root: Path) -> ProjectConfig:
    data = _toml(root / CONFIG_NAME)
    checks = _strings(data, "checks") or _detect_checks(root)
    if not checks:
        raise ConfigError(f"no checks found; list them under `checks` in {CONFIG_NAME}")
    return ProjectConfig(checks=checks, protected=_strings(data, "protected"))


def _detect_checks(root: Path) -> tuple[str, ...]:
    checks = []
    try:
        has_ruff_table = "ruff" in _toml(root / "pyproject.toml").get("tool", {})
    except ConfigError:
        has_ruff_table = False
    if has_ruff_table or (root / "ruff.toml").exists() or (root / ".ruff.toml").exists():
        checks.append("python -m ruff check .")
    if any(root.rglob("test_*.py")) or any(root.rglob("*_test.py")):
        checks.append("python -m pytest -q")
    return tuple(checks)
