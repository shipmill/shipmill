"""#3114: `triage.rules_of` takes a typed `triage.Setup` and reads it as it is, with no flag
strings parsed between; `items show`'s `triage_rules` builds that Setup from the policy directly. The
Setup refuses what the flags were refused for: an empty bot login, a home that isn't
owner/name, parked days out of range; and `triage.roles_table` checks typed roles as
`triage.parse_roles` checks the --role flags"""

import ast
import datetime as dt
import inspect
import re
import subprocess
import textwrap
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_rules
from shipmill.commands import items_show
from shipmill.errors import ReleaseError
from shipmill.policy.triage_settings import TriageSettings
from shipmill.state import triage

BOT = "shipmill-app[bot]"
RETRY = dt.timedelta(hours=4)
ROLES: triage.Roles = {"maintainer": (("amy",), ()), "design": (("dee",), ("@o/designers",))}


def no_run(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
    raise AssertionError(f"no GitHub read: {query[:40]}")


def no_execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"no command runs: {cmd}")


def tree_of(function: object) -> ast.AST:
    return ast.parse(textwrap.dedent(inspect.getsource(function)))  # type: ignore[arg-type]


def names_in(tree: ast.AST) -> set[str]:
    found = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    return found | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}


def test_rules_of_reads_a_setup_as_it_is(tmp_path: Path) -> None:
    setup = triage.Setup(bot_login=BOT, trusted_only=True, home="o/home", roles=ROLES, parked_days=3)
    rules = triage.rules_of(setup, tmp_path, RETRY, no_run, no_execute, land="propose")
    assert rules.setup is setup and rules.retry == RETRY and rules.land == "propose"
    reads = rules.reads
    assert isinstance(reads, item_rules.RuleReads) and not reads.steered  # no docs/product.md in tmp_path
    assert reads.stable_tag("v1.2.0") and not reads.stable_tag("2026.10")
    calver = re.compile(r"^\d{4}\.\d{2}")
    dated = triage.rules_of(setup, tmp_path, RETRY, no_run, no_execute, pattern=calver).reads
    assert isinstance(dated, item_rules.RuleReads) and dated.stable_tag("2026.10") and not dated.stable_tag("v1.2.0")


def test_the_flags_give_the_setup_a_caller_builds() -> None:
    flags = ["--bot-login", BOT, "--trusted-only", "--home", "o/home", "--parked-days", "3"]
    flags += ["--role", "maintainer=amy", "--role", "design=dee,@o/designers", "--stable-tag-regex", "^r"]
    setup, pattern = triage.setup_of(flags)
    assert setup == triage.Setup(bot_login=BOT, trusted_only=True, home="o/home", roles=ROLES, parked_days=3)
    assert pattern.pattern == "^r"
    assert triage.setup_of([]) == (triage.Setup(), triage.STABLE)


def test_no_argparse_runs_on_the_typed_path() -> None:
    """rules_of hands flags to setup_of and nothing else of argparse; the CLI's rules build a
    Setup and write no --flag string, nor the roles' --role arguments"""
    assert "argparse" not in names_in(tree_of(triage.rules_of))
    assert "argparse" in names_in(tree_of(triage.setup_of))
    built = tree_of(items_show.triage_rules)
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
        ({"parked_days": triage.MAX_PARKED_DAYS + 1}, "parked days must be from 0 to 90"),
    ],
)
def test_a_setup_refuses_what_the_flags_refused(given: dict[str, Any], refused: str) -> None:
    with pytest.raises(ReleaseError, match=re.escape(refused)):
        triage.Setup(**given)


def test_a_setup_takes_what_the_flags_took() -> None:
    setup = triage.Setup(bot_login=BOT, home="o.x/r_y-z", parked_days=triage.MAX_PARKED_DAYS)
    assert (setup.bot_login, setup.home, setup.parked_days) == (BOT, "o.x/r_y-z", triage.MAX_PARKED_DAYS)


def test_roles_table_checks_typed_roles_as_the_flags_are() -> None:
    given = [("maintainer", ["amy"]), ("design", ["dee", "@o/designers", "Dee"])]
    assert triage.roles_table(given) == triage.parse_roles(["maintainer=amy", "design=dee,@o/designers,Dee"])
    for wrong, why in (
        ([("design", ["dee"])], "must include maintainer"),
        ([("maintainer", [])], "has no fillers"),
        ([("maintainer", ["amy"]), ("maintainer", ["bob"])], "given twice"),
        ([("maintainer", ["not a login"])], "neither a GitHub login nor @org/team"),
        ([("Bad Name", ["amy"])], "NAME must match"),
    ):
        with pytest.raises(ValueError, match=why):
            triage.roles_table(wrong)
