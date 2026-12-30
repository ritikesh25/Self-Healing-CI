"""The copy of the project that the agent may read and edit. It never touches the original."""

from __future__ import annotations

import difflib
import io
import shutil
from pathlib import Path

from . import policy
from .logs import clean
from .models import CheckRun

IGNORED = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}
MAX_FILE_BYTES = 400_000


class ToolError(Exception):
    """A problem to report back to the model, which can then try something else."""


def _load(path: Path) -> str:
    return path.read_bytes().decode("utf-8")  # read_text would rewrite CRLF line endings


def _store(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _lines(text: str) -> list[str]:
    return list(io.StringIO(text, newline="\n"))


def copy_project(source: Path, target: Path) -> None:
    # Symlinks are copied as links, so a link to a host file is never followed here.
    shutil.copytree(source, target, symlinks=True, ignore=shutil.ignore_patterns(*IGNORED))


class Workspace:
    def __init__(self, original: Path, root: Path, protected: tuple[str, ...] = ()):
        self.original = original.resolve()
        self.root = root.resolve()
        self.protected = protected
        self.blocked: list[str] = []
        self._changed: set[str] = set()
        copy_project(self.original, self.root)

    def _resolve(self, path: str) -> tuple[Path, str]:
        """Resolve inside the workspace. Refuse `..`, absolute paths and links that lead out."""
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise ToolError(f"{path} is outside the project")
        relative = full.relative_to(self.root).as_posix()
        if relative == ".":
            raise ToolError("a file path is required")
        return full, relative

    def _read(self, full: Path, name: str) -> str:
        if not full.is_file():
            raise ToolError(f"{name} does not exist or is not a file")
        if full.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"{name} is too large to read; use search")
        try:
            return _load(full)
        except UnicodeDecodeError as exc:
            raise ToolError(f"{name} is not a UTF-8 text file") from exc

    def _files(self) -> list[Path]:
        return sorted(
            p
            for p in self.root.rglob("*")
            if p.is_file()
            and not p.is_symlink()
            and not IGNORED.intersection(p.relative_to(self.root).parts)
        )

    def list_files(self) -> str:
        names = [p.relative_to(self.root).as_posix() for p in self._files()]
        shown = names[:500]
        if len(names) > len(shown):
            shown.append(f"[... {len(names) - 500} more files; use search to find them ...]")
        return "\n".join(shown)

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        full, name = self._resolve(path)
        lines = clean(self._read(full, name)).splitlines()
        start = max(start_line, 1)
        end = min(end_line or len(lines), start + 799, len(lines))
        body = "\n".join(f"{n:>5}  {lines[n - 1]}" for n in range(start, end + 1))
        return f"{name} (lines {start}-{end} of {len(lines)})\n{body}"

    def search(self, pattern: str) -> str:
        """Find a literal string. No regular expressions: a hostile one could hang the host."""
        if not pattern:
            raise ToolError("the search text is empty")
        hits = []
        for file in self._files():
            if file.stat().st_size > MAX_FILE_BYTES:
                continue
            try:
                text = clean(_load(file))
            except UnicodeDecodeError:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if pattern in line:
                    name = file.relative_to(self.root).as_posix()
                    hits.append(f"{name}:{number}: {line.strip()[:200]}")
                    if len(hits) == 100:
                        return "\n".join([*hits, "[... more matches; narrow the search ...]"])
        return "\n".join(hits) or "no matches"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        full, name = self._resolve(path)
        if full.exists():
            before = self._read(full, name)
            if "\r\n" in before:  # the model sees and writes plain newlines
                old_text = old_text.replace("\r\n", "\n").replace("\n", "\r\n")
                new_text = new_text.replace("\r\n", "\n").replace("\n", "\r\n")
            if not old_text:
                raise ToolError(f"{name} already exists; give the text to replace in old_text")
            count = before.count(old_text)
            if count != 1:
                raise ToolError(f"old_text occurs {count} times in {name}; it has to occur once")
            after = before.replace(old_text, new_text)
        else:
            if old_text:
                raise ToolError(f"{name} does not exist; leave old_text empty to create it")
            before, after = "", new_text
        problems = policy.edit_problems(name, self._original_text(name), after, self.protected)
        if problems:
            self.blocked.extend(problems)
            raise ToolError("edit refused: " + "; ".join(problems))
        _store(full, after)
        self._changed.add(name)
        return f"{name} updated"

    def _original_text(self, name: str) -> str:
        path = self.original / name
        return _load(path) if path.is_file() else ""

    def changes(self) -> dict[str, tuple[str, str]]:
        result = {}
        for name in sorted(self._changed):
            before = self._original_text(name)
            after = _load(self.root / name)
            if before != after:
                result[name] = (before, after)
        return result

    def review_context(self, before: CheckRun) -> dict[str, str]:
        """The original text of every changed file and of every test file named in the failure."""
        output = "\n".join(r.output for r in before.failures)
        names = set(self.changes())
        for file in self._files():
            name = file.relative_to(self.root).as_posix()
            if name in output and policy.protected_reason(name):
                names.add(name)
        context = {}
        for name in sorted(names):
            try:
                context[name] = self._original_text(name)
            except UnicodeDecodeError:
                continue
        return context

    def patch(self) -> str:
        """A patch that `git apply` accepts."""
        chunks = []
        for name, (before, after) in self.changes().items():
            is_new = not (self.original / name).is_file()
            chunks.append(f"diff --git a/{name} b/{name}\n")
            if is_new:
                chunks.append("new file mode 100644\n")
            diff = difflib.unified_diff(
                _lines(before),
                _lines(after),
                "/dev/null" if is_new else f"a/{name}",
                f"b/{name}",
            )
            for line in diff:
                chunks.append(line)
                if not line.endswith("\n"):
                    chunks.append("\n\\ No newline at end of file\n")
        return "".join(chunks)

    def export(self, target: Path) -> None:
        """Write a clean copy of the original with only the tracked edits on top."""
        copy_project(self.original, target)
        for name, (_, after) in self.changes().items():
            _store(target / name, after)
