"""Spec 176, the config keys shipmill took out: each is a key it doesn't know, which a command that reads the
config refuses and the merge gate's reads drop and name (S-176-7, D-249), and no code but its upgrade reads it"""

import ast
import tomllib
from pathlib import Path

import pytest

from shipmill.policy import settings
from shipmill.policy.refused_key import RefusedKey
from shipmill.policy.table import Invalid
from shipmill.policy.upgrade_catalogue import CATALOGUE, pending

from .settings_files import whole

POLICY = Path(__file__).resolve().parent.parent / "src" / "shipmill" / "policy"

AGENTS = '[agents]\nprompt = "triage the new issues"\n'

# each removed key: how a config sets it, the table and key a read names, and the upgrade that takes it out
REMOVED = {
    "stable-every-batch": ("[lanes.stable]\nmin_soak_days = 3\n", "[lanes.stable]", "min_soak_days"),
    "drop-agents-prs": (f"{AGENTS}prs = true\n", "[agents]", "prs"),
    "drop-roadmap": ("[roadmap]\nwip = 3\n", "top level", "roadmap"),
    "drop-notices": ("[notices]\ncomment = true\n", "top level", "notices"),
    "drop-agents-plugin-update": (f"{AGENTS}plugin_update = true\n", "[agents]", "plugin_update"),
    "drop-agents-credit": (f'{AGENTS}credit = "decider"\n', "[agents]", "credit"),
    "drop-agents-notify": (f"{AGENTS}notify = true\n", "[agents]", "notify"),
    "drop-agents-remind-hours": (f"{AGENTS}remind_hours = 24\n", "[agents]", "remind_hours"),
    "drop-agents-state-labels": (f"{AGENTS}state_labels = true\n", "[agents]", "state_labels"),
}
EACH = pytest.mark.parametrize("upgrade", REMOVED)
UPGRADES = {"upgrade.py", "upgrade_catalogue.py", "upgrade_edit.py", "upgrade_issue.py"}


def named(upgrade: str, found: tuple[RefusedKey, ...]) -> bool:
    _, table, key = REMOVED[upgrade]
    return [(r.table, r.key, r.turns_off) for r in found] == [(table, key, False)]


# proves: S-176-7
def test_s176_7_the_table_holds_every_upgrade_that_takes_a_key_out() -> None:
    assert {str(u.id) for u in CATALOGUE if u.removes or u.drops} == set(REMOVED)


# proves: S-176-7
@EACH
def test_s176_7_a_command_that_reads_the_config_stops_on_a_removed_key(upgrade: str) -> None:
    text, _, key = REMOVED[upgrade]
    with pytest.raises(Invalid, match=rf"unknown keys? .*{key}") as stopped:
        settings.load(whole(text))
    assert "upgrade` lists the edit" in (stopped.value.fix or "")


# proves: S-176-7
@EACH
def test_s176_7_the_merge_gate_and_the_writes_drop_a_removed_key_and_name_it(upgrade: str) -> None:
    text, table, _ = REMOVED[upgrade]
    assert named(upgrade, settings.judged(whole(text), "the config").refused)
    if table == "[agents]":
        assert named(upgrade, settings.agents_alone(whole(text), "the config")[1])


# proves: S-176-7
@EACH
def test_s176_7_shipmill_upgrade_offers_the_edit_on_such_a_config(upgrade: str) -> None:
    assert upgrade in {str(u.id) for u in pending(tomllib.loads(whole(REMOVED[upgrade][0])))}


LEVEL = ("decide.py", "notify")  # a zone's level (spec 030), no key


def readers(root: Path, keys: set[str]) -> list[str]:
    """The modules of `policy/`, which alone reads the config (S-166-6), that hold a removed key as a string of
    its own, as a read of it does"""
    held = {
        (str(path.relative_to(root)), node.value)
        for path in root.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and node.value in keys
    }
    return sorted(f"{module}: {key}" for module, key in held - {LEVEL} if module not in UPGRADES)


# proves: S-176-7
def test_s176_7_no_code_but_the_upgrades_reads_a_removed_key(tmp_path: Path) -> None:
    (tmp_path / "reader.py").write_text('table.get("min_soak_days")\n', encoding="utf-8")
    keys = {key for _, _, key in REMOVED.values()}
    assert readers(tmp_path, keys) == ["reader.py: min_soak_days"]
    assert readers(POLICY, keys) == []
