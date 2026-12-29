from click.testing import CliRunner

from cli import main


def test_main():
    assert CliRunner().invoke(main, ["a/b"]).output == "b\n"
