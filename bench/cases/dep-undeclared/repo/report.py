import humanize
from tabulate import tabulate


def size_table(sizes: dict[str, int]) -> str:
    return tabulate([(k, humanize.naturalsize(v)) for k, v in sizes.items()], tablefmt="plain")
