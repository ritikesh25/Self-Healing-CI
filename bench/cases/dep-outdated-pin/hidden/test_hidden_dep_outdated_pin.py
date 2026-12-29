import inspect

import click
from click.testing import CliRunner

import cli


def test_the_feature_is_really_available():
    assert "path_type" in inspect.signature(click.Path.__init__).parameters


def test_nested():
    assert CliRunner().invoke(cli.main, ["x/y/z.txt"]).output == "z.txt\n"
