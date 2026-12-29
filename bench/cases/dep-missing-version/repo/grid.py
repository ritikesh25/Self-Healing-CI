from tabulate import tabulate


def grid(rows: list[list]) -> str:
    return tabulate(rows, tablefmt="github")
