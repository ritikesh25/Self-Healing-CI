import subprocess

import pytest

from ci_medic import logs
from ci_medic.models import CheckRun, CommandResult, Kind
from ci_medic.workspace import ToolError, Workspace


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "app.py").write_text("a = 1\nb = 2\nc = 3")  # no newline at the end
    (root / "dos.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    return root


@pytest.fixture
def workspace(project, tmp_path):
    return Workspace(project, tmp_path / "work")


@pytest.mark.parametrize("path", ["../secret", "/etc/passwd", "a/../../secret", "."])
def test_paths_stay_inside(workspace, path):
    with pytest.raises(ToolError):
        workspace.read_file(path)
    with pytest.raises(ToolError):
        workspace.edit_file(path, "", "x")


def test_links_to_the_host_are_not_followed(project, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("hunter2")
    (project / "link.txt").symlink_to(secret)
    (project / "linkdir").symlink_to(tmp_path)
    workspace = Workspace(project, tmp_path / "work2")
    for path in ("link.txt", "linkdir/secret.txt"):
        with pytest.raises(ToolError):
            workspace.read_file(path)
    assert "link" not in workspace.list_files()
    assert workspace.search("hunter2") == "no matches"


def test_an_edit_must_match_exactly_once(workspace):
    with pytest.raises(ToolError, match="3 times"):
        workspace.edit_file("app.py", " = ", " == ")
    with pytest.raises(ToolError, match="0 times"):
        workspace.edit_file("app.py", "zzz", "")


def test_refused_edits_leave_no_trace_and_are_recorded(workspace):
    with pytest.raises(ToolError, match="refused"):
        workspace.edit_file("tests/test_new.py", "", "x = 1\n")
    assert workspace.changes() == {}
    assert len(workspace.blocked) == 1


def test_the_patch_applies_with_git(project, workspace, tmp_path):
    workspace.edit_file("app.py", "c = 3", "c = 4")
    workspace.edit_file("app.py", "a = 1", "a = 0")
    workspace.edit_file("dos.py", "x = 1\ny = 2", "x = 1\ny = 5")
    workspace.edit_file("pkg/new.py", "", "z = 1\n")
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    subprocess.run(["git", "apply", "-"], cwd=project, input=workspace.patch().encode(), check=True)
    assert (project / "app.py").read_text() == "a = 0\nb = 2\nc = 4"
    assert (project / "dos.py").read_bytes() == b"x = 1\r\ny = 5\r\n"
    assert (project / "pkg/new.py").read_text() == "z = 1\n"


def test_secrets_are_redacted(project, workspace):
    token = "ghp_" + "a" * 36
    (workspace.root / "conf.py").write_text(f"T = '{token}'\nU = 'https://me:pw@host/'\n")
    shown = workspace.read_file("conf.py")
    assert token not in shown and "me:pw" not in shown
    assert logs.clean("\x1b[31mred\x1b[0m") == "red"


def _failed(command, output=""):
    return CheckRun((CommandResult(command, 1, output, 0.1),))


def test_classification():
    assert logs.classify(_failed("python -m pytest -q", "1 failed in 1s")) is Kind.TEST
    assert logs.classify(_failed("python -m ruff check .")) is Kind.LINT
    assert logs.classify(_failed(logs.INSTALL_COMMAND)) is Kind.DEPENDENCY
    missing = "ModuleNotFoundError: No module named 'x'"
    assert logs.classify(_failed("python -m pytest -q", missing)) is Kind.DEPENDENCY
    assert logs.classify(_failed("make docs")) is Kind.UNKNOWN


def test_pytest_counts():
    line = "=== 1 failed, 2 passed, 1 skipped, 2 errors in 0.12s ==="
    assert logs.pytest_counts(line) == {"failed": 1, "passed": 2, "skipped": 1, "error": 2}
    assert logs.pytest_counts("nothing here") == {}


def test_excerpt_keeps_both_ends():
    text = "START" + "x" * 50_000 + "END"
    short = logs.excerpt(text, 1000)
    assert short.startswith("START") and short.endswith("END") and len(short) < 1100
