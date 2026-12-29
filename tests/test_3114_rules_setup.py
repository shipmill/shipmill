"""#3114: `items show`'s `triage_rules` builds the rules' typed Setup from the policy directly, with no flag
strings parsed between. The Setup refuses an empty bot login, a home that isn't owner/name and parked days
out of range; and `role_table.table` checks typed roles as `role_table.parsed` checks the --role flags"""

import ast
import datetime as dt
import inspect
import re
import subprocess
import textwrap
from typing import Any

import pytest

from shipmill.commands import item_read
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item_rules
from shipmill.policy import role_table
from shipmill.policy.triage_settings import TriageSettings

BOT = "shipmill-app[bot]"
RETRY = dt.timedelta(hours=4)
ROLES: item_rules.Roles = {"maintainer": (("amy",), ()), "design": (("dee",), ("@o/designers",))}


def no_run(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
    raise AssertionError(f"no GitHub read: {query[:40]}")


def no_execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"no command runs: {cmd}")


def tree_of(function: object) -> ast.AST:
    return ast.parse(textwrap.dedent(inspect.getsource(function)))  # type: ignore[arg-type]


def names_in(tree: ast.AST) -> set[str]:
    found = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    return found | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}


def test_no_argparse_runs_on_the_typed_path() -> None:
    """The CLI's rules build a Setup and write no --flag string, nor the roles' --role arguments"""
    built = tree_of(item_read.triage_rules)
    flags = [n.value for n in ast.walk(built) if isinstance(n, ast.Constant) and str(n.value).startswith("--")]
    assert flags == []
    assert "arguments" not in names_in(built)
    assert "Setup" in names_in(tree_of(TriageSettings.setup))  # the one builder (#3505)


@pytest.mark.parametrize(
    ("given", "refused"),
    [
        ({"bot_login": ""}, "bot login must not be empty"),
        ({"bot_login": "  "}, "bot login must not be empty"),
        ({"home": "nohome"}, "home must be owner/name, got 'nohome'"),
        ({"home": "o/../x"}, "home must be owner/name"),
        ({"home": "./x"}, "home must be owner/name"),
        ({"parked_days": -1}, "parked days must be from 0 to 90"),
        ({"parked_days": item_rules.MAX_PARKED_DAYS + 1}, "parked days must be from 0 to 90"),
    ],
)
def test_a_setup_refuses_what_the_flags_refused(given: dict[str, Any], refused: str) -> None:
    with pytest.raises(ShipmillError, match=re.escape(refused)):
        item_rules.Setup(**given)


def test_a_setup_takes_what_the_flags_took() -> None:
    setup = item_rules.Setup(bot_login=BOT, home="o.x/r_y-z", parked_days=item_rules.MAX_PARKED_DAYS)
    assert (setup.bot_login, setup.home, setup.parked_days) == (BOT, "o.x/r_y-z", item_rules.MAX_PARKED_DAYS)


def test_roles_table_checks_typed_roles_as_the_flags_are() -> None:
    given = [("maintainer", ["amy"]), ("design", ["dee", "@o/designers", "Dee"])]
    assert role_table.table(given) == role_table.parsed(["maintainer=amy", "design=dee,@o/designers,Dee"])
    for wrong, why in (
        ([("design", ["dee"])], "must include maintainer"),
        ([("maintainer", [])], "has no fillers"),
        ([("maintainer", ["amy"]), ("maintainer", ["bob"])], "given twice"),
        ([("maintainer", ["not a login"])], "neither a GitHub login nor @org/team"),
        ([("Bad Name", ["amy"])], "NAME must match"),
    ):
        with pytest.raises(ShipmillError, match=why):
            role_table.table(wrong)
