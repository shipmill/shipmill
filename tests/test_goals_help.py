"""#3232: an agent asked for a repo's goals finds the list from `shipmill goals --help` and the
top of `shipmill --help`, and the three plan commands tell themselves apart"""

import argparse
import subprocess
import sys

from shipmill import cli
from shipmill.cli import _parser

THE_LIST = "product show --section goals"


def commands(parser: argparse.ArgumentParser) -> argparse._SubParsersAction:  # type: ignore[type-arg]
    (action,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return action


def listed_help(parser: argparse.ArgumentParser, name: str) -> str:
    """The help a subcommand's line shows in its parent's listing, unwrapped"""
    (pseudo,) = [a for a in commands(parser)._choices_actions if a.dest == name]
    return pseudo.help or ""


def top_line(name: str) -> str:
    """The help on a moved command's line at the top of `shipmill --help` (spec 169)"""
    found = subprocess.run([sys.executable, "-m", "shipmill", "--help"], capture_output=True, text=True)
    (entry,) = [line for line in found.stdout.splitlines() if line.startswith(f"  {name} ")]
    return entry.removeprefix(f"  {name}").strip()


def folded(text: str) -> str:
    return " ".join(text.split())


def test_goals_help_names_the_list_of_goals() -> None:
    found = subprocess.run([sys.executable, "-m", "shipmill", "goals", "--help"], capture_output=True, text=True)
    assert f"`{THE_LIST}`" in folded(found.stdout), found.stderr
    assert "the product's included for a component" in folded(found.stdout)


def test_the_top_of_shipmill_help_has_a_goals_and_a_goal_plan_line() -> None:
    found = subprocess.run([sys.executable, "-m", "shipmill", "--help"], capture_output=True, text=True)
    (entry,) = [line for line in found.stdout.splitlines() if line.startswith("  goals report ")]
    top = (cli.__doc__ or "").split("\n\nExit codes:", 1)[0]
    lines = top.splitlines()
    (goal_plan,) = [i for i, line in enumerate(lines) if line.startswith("  goal-plan ")]
    assert f"`{THE_LIST}`" in entry
    assert "`plan`" in folded(" ".join(lines[goal_plan : goal_plan + 3]))


def test_each_plan_command_says_which_plan_and_names_the_other_two() -> None:
    parser = _parser()
    helps = {
        "plan": listed_help(parser, "plan"),
        "goal-plan": listed_help(parser, "goal-plan"),
        "product plans": top_line("product plans"),
    }
    for name, text in helps.items():
        for other in helps.keys() - {name}:
            assert f"`{other}`" in text, (name, other, text)
    assert "release" in helps["plan"]
    assert "goal's plan" in helps["goal-plan"]
    assert "rows" in helps["product plans"]
