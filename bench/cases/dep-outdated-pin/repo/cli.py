from pathlib import Path

import click


@click.command()
@click.argument("folder", type=click.Path(path_type=Path))
def main(folder):
    """Print the last part of a path."""
    click.echo(folder.name)
