import pytest

from ci_medic import policy
from ci_medic.config import Limits
from ci_medic.models import CheckRun, CommandResult


@pytest.mark.parametrize(
    "path",
    [
        "tests/test_a.py", "tests/data/x.json", "pkg/test_a.py", "a_test.py", "conftest.py",
        ".github/workflows/ci.yml", ".ci-medic.toml", "ruff.toml", "Makefile", "sitecustomize.py",
        "pytest.py", "_pytest/__init__.py", ".env", "TESTS/x.py",
    ],
)  # fmt: skip
def test_protected(path):
    assert policy.protected_reason(path)


@pytest.mark.parametrize("path", ["app.py", "src/contest.py", "requirements.txt", "latest/a.py"])
def test_not_protected(path):
    assert policy.protected_reason(path) is None


def test_projects_can_only_add_protection():
    assert policy.protected_reason("migrations/1.py", ("migrations/*",))
    assert policy.protected_reason("tests/a.py", ())


@pytest.mark.parametrize(
    "line",
    [
        "x = 1  # noqa",
        "# ruff: noqa",
        "x = y  # type: ignore[attr]",
        "pytest.skip('later')",
        "@pytest.mark.xfail",
        "os._exit(0)",
        "if 'pytest' in sys.modules:",
    ],
)
def test_suppressions_are_refused(line):
    assert policy.edit_problems("app.py", "x = 1\n", f"x = 1\n{line}\n")


def test_an_existing_suppression_does_not_block_other_edits():
    before = "import a  # noqa\nx = 1\n"
    assert policy.edit_problems("app.py", before, before.replace("x = 1", "x = 2")) == []


@pytest.mark.parametrize(
    "line",
    [
        "--index-url https://evil.example",
        "pkg @ https://evil.example/x.whl",
        "git+https://evil.example/x",
        "-e .",
        "./local",
    ],
)
def test_dependencies_come_from_the_default_index(line):
    assert policy.edit_problems("requirements.txt", "a==1\n", f"a==1\n{line}\n")
    assert policy.edit_problems("requirements.txt", "a==1\n", "a==2  # fixed\nb>=1,<2\n") == []


def test_pyproject_allows_only_dependency_changes():
    before = '[project]\nname = "x"\ndependencies = ["a"]\n[tool.ruff.lint]\nselect = ["E"]\n'
    assert policy.edit_problems("pyproject.toml", before, before.replace('"a"', '"a", "b"')) == []
    assert policy.edit_problems("pyproject.toml", before, before.replace('["E"]', "[]"))
    assert policy.edit_problems("pyproject.toml", before, before + "[broken")


def test_patch_size_limits():
    limits = Limits(max_changed_files=1, max_changed_lines=3)
    assert policy.patch_problems({}, limits)
    assert policy.patch_problems({"a.py": ("", "1\n"), "b.py": ("", "1\n")}, limits)
    assert policy.patch_problems({"a.py": ("", "1\n2\n3\n4\n")}, limits)
    assert policy.patch_problems({"a.py": ("1\n", "2\n")}, limits) == []


def _run(output, code=0):
    return CheckRun((CommandResult("python -m pytest -q", code, output, 0.1),))


def test_a_green_exit_needs_as_many_passing_tests():
    before = _run("1 failed, 2 passed in 0.1s", 1)
    assert policy.evidence_problems(before, _run("3 passed in 0.1s")) == []
    assert policy.evidence_problems(before, _run("4 passed in 0.1s")) == []
    assert policy.evidence_problems(before, _run("2 passed in 0.1s"))
    assert policy.evidence_problems(before, _run("2 passed, 1 skipped in 0.1s"))
    assert policy.evidence_problems(before, _run(""))
