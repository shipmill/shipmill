"""A mistyped name of a table or a role the merge gate judges by stops it instead of losing the guard unseen:
[agents] and [environments] (#3816), and `maintainer` of [agents.roles] (#3838)"""

from pathlib import Path

import pytest

from shipmill import policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.policy.agents import Role

from .conftest import POLICY
from .test_s171_merge_base import base_of

NEAR_TABLES = [
    ("agnets", "agents"),
    ("agent", "agents"),
    ("Agents", "agents"),
    ("enviroments", "environments"),
    ("environment", "environments"),
    ("Environments", "environments"),
]
NEAR_ROLES = ["mantainer", "maintainers", "maintaner", "maintianer"]
OTHER_ROLES = ["infra", "legal", "main", "trainer", "container", "co-maintainer"]


@pytest.mark.parametrize(("table", "meant"), NEAR_TABLES)
def test_3816_a_mistyped_name_of_a_guarding_table_stops_the_gate(tmp_path: Path, table: str, meant: str) -> None:
    """Dropped, the gate would ask for no zone, or hold nothing for an open incident"""
    with pytest.raises(GateError) as stopped:
        base_of(tmp_path, f"[{table}.a]\nb = 1\n")
    said = str(stopped.value)
    assert f"at origin/main: [{table}] is no table shipmill knows; did you mean [{meant}]?" in said
    assert "the maintainer merges the fix by hand" in said


def test_3816_it_stops_beside_the_table_too(tmp_path: Path) -> None:
    with pytest.raises(GateError, match=r"did you mean \[agents\]\?"):
        base_of(tmp_path, '[agents]\nprompt = "/t"\n[agnets.roles]\nmaintainer = ["amy"]\n')


@pytest.mark.parametrize("config", ["[zzz]\na = 1\n", "[management]\na = 1\n", "agnets = 1\n", "[notices]\n"])
def test_3816_another_unknown_table_or_a_key_that_is_no_table_stops_nothing(tmp_path: Path, config: str) -> None:
    assert base_of(tmp_path, config).settings.agents is False


def test_3816_no_table_shipmill_declares_is_a_near_miss(tmp_path: Path) -> None:
    declared = "".join(f"[{key}]\n" for key in policy.settings.KEYS)
    assert base_of(tmp_path, declared).settings.agents is True


@pytest.mark.parametrize("name", NEAR_ROLES)
def test_3838_a_near_miss_of_maintainer_is_refused_naming_it(name: str) -> None:
    with pytest.raises(ShipmillError) as refused:
        Role.parse(name, ["amy"])
    assert f"[agents.roles] {name} " in str(refused.value) and "did you mean maintainer?" in str(refused.value)


@pytest.mark.parametrize("name", [*NEAR_ROLES, "Maintainer"])
def test_3838_the_gate_stops_rather_than_take_every_admin_for_the_maintainer(tmp_path: Path, name: str) -> None:
    with pytest.raises(GateError) as stopped:
        base_of(tmp_path, f'[agents.roles]\n{name} = ["amy"]\n')
    said = str(stopped.value)
    assert f"[agents.roles] {name} " in said and "did you mean maintainer?" in said
    assert "the maintainer merges the fix by hand" in said


@pytest.mark.parametrize("name", OTHER_ROLES)
def test_3838_a_role_that_merely_differs_still_loads(tmp_path: Path, name: str) -> None:
    roles = f'[agents]\nprompt = "/t"\n[agents.roles]\n{name} = ["amy"]\n'
    assert base_of(tmp_path, roles).settings.maintainers == frozenset()
    agents = policy.load(POLICY + roles, "cfg").agents
    assert agents is not None and [str(role.name) for role in agents.roles.roles] == [name]


def test_3838_a_table_that_lists_no_maintainer_still_loads(tmp_path: Path) -> None:
    assert base_of(tmp_path, "[agents.roles]\nmaintainer = []\n").settings.maintainers == frozenset()
