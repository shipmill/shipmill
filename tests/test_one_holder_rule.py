"""#2485: S-094-4's holder rule, computed once in triage_state.py and read by the rest: a person's
item assigned to the resolved maintainer is held by `maintainer`, else by `people`. The gate keeps
the script's `--json` line (its tier 6 reading), and `shipmill status` parses the holder from it.
What `queue`, `status --item` and `status --summary` read of it went with them (#3048, D-205)"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.item_status import parse_issues
from shipmill.domain.items.holder import Holder
from shipmill.ops.status_report import Facts, Issue
from tests.test_status_picture import facts
from tests.test_triage_human import handoff, person, run_script
from tests.test_triage_state import first_page

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

ROLES = ("--role", "maintainer=Maria", "--role", "legal=@acme/legal")


def handed(number: int, people: tuple[str, ...], label: str = "role:maintainer") -> dict[str, Any]:
    """A person's item, labelled ``label`` and assigned ``people``, handed off: WITH_PERSON"""
    item = person([handoff()], people=people, labels=(label,))
    item["number"] = number
    return item


def lines(tmp_path: Path, *flags: str) -> dict[int, dict[str, Any]]:
    """The script's --json issue lines for #7 (the maintainer's, by a login of another case),
    #8 (someone else's), #9 (role:legal, waiting on its role's team), by number"""
    issues = [handed(7, ("maria",)), handed(8, ("ana",)), handed(9, (), label="role:legal")]
    proc = run_script(tmp_path, first_page(issues), *flags)
    assert proc.returncode in (0, 1), proc.stderr  # 1: without --role flags, #9 reads NO_ASSIGNEE
    found = (json.loads(line) for line in proc.stdout.splitlines())
    return {r["number"]: r for r in found if "number" in r}


def read(tmp_path: Path) -> Facts:
    out = lines(tmp_path, *ROLES)
    text = "".join(json.dumps(out[n]) + "\n" for n in sorted(out))
    return facts(issues=parse_issues(text), maintainer=())  # the holder comes from the line alone


def test_2485_the_script_s_line_carries_s094_4_s_holder(tmp_path: Path) -> None:
    out = lines(tmp_path, *ROLES)
    assert {n: (r["state"], r["holder"]) for n, r in out.items()} == {
        7: ("WITH_PERSON", "maintainer"),
        8: ("WITH_PERSON", "people"),
        9: ("WITH_PERSON", "people"),
    }
    assert out[9]["teams"] == ["@acme/legal"]


def test_2485_a_team_of_the_maintainer_role_holds_it_compared_case_blind(tmp_path: Path) -> None:
    # S-094-4 reads the item's teams too: role:legal's team is the maintainer's, and so is
    # role:maintainer's own, whoever is assigned
    out = lines(tmp_path, "--role", "maintainer=maria,@ACME/Core", "--role", "legal=@acme/core")
    assert {n: r["holder"] for n, r in out.items()} == {7: "maintainer", 8: "maintainer", 9: "maintainer"}


def test_2485_without_role_flags_no_maintainer_is_resolved(tmp_path: Path) -> None:
    out = lines(tmp_path)
    assert (out[7]["holder"], out[8]["holder"]) == ("people", "people")


def test_2485_status_parses_the_script_s_holder(tmp_path: Path) -> None:
    found = read(tmp_path)
    assert [i.holder for i in found.issues] == [Holder.MAINTAINER, Holder.PEOPLE, Holder.PEOPLE]


@pytest.mark.parametrize("value", ["boss", 3])
def test_2485_a_holder_no_holder_names_is_refused(value: object) -> None:
    line = {"number": 5, "state": "WITH_PERSON", "note": "", "assignees": ["ana"], "holder": value}
    with pytest.raises(ShipmillError, match="holder"):
        parse_issues(json.dumps(line) + "\n")


def test_2485_a_line_without_a_holder_still_parses() -> None:
    line = {"number": 5, "state": "NEEDS_PR", "note": ""}
    assert parse_issues(json.dumps(line) + "\n") == [Issue(5, "NEEDS_PR")]
