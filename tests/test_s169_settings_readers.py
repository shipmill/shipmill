"""Spec 169 slice 23 (S-169-34): `decide levels`, `autonomy`, `window`, `roles`, `usage`,
`product show` and `product ids` run from `commands/`, each reading the config by the strict
`policy.load`. What each answers is its own old tests', moved onto the new commands; here are the
frame's parts and the configs the old reader took and this one refuses"""

import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli_command
from shipmill.commands import (
    MOVED,
    autonomy,
    decide_levels,
    entry,
    product_ids,
    product_show,
    roles,
    usage,
    window,
)
from shipmill.policy.table import raw
from shipmill.policy.upgrade_catalogue import pending

from .conftest import POLICY, Repo
from .moved_commands import Ran, answer, command, refused_by, text
from .test_decide_cli import commit
from .test_land_window import FakeGraphql
from .test_product import WELL_FORMED

AGENTS = '\n[agents]\nprompt = "/t"\nmode = "headless"\n'
OLD_KEYS = {
    "min_soak_days": POLICY.replace("[lanes.stable]\n", "[lanes.stable]\nmin_soak_days = 3\n"),
    "plugin_update": POLICY + AGENTS + "plugin_update = true\n",
    "credit": POLICY + AGENTS + 'credit = "off"\n',
    "notify": POLICY + AGENTS + "notify = true\n",
    "remind_hours": POLICY + AGENTS + "remind_hours = 24\n",
    "state_labels": POLICY + AGENTS + "state_labels = true\n",
    "notices": POLICY + "\n[notices]\n",
    "roadmap": POLICY + "\n[roadmap]\n",
}
BROKEN = {
    "not toml": ("[lanes.stable\n", "Expected ']'"),
    "a level that is none": (POLICY + '\n[autonomy]\nland = "merge"\n', "land must be one of"),
    "a key nobody reads": ("foo = 1\n" + POLICY, "unknown keys ['foo']"),
}

JUDGING = ("window", "roles")
"""The commands the merge gate runs, which list a key shipmill doesn't read"""


def run_claude(cmd: list[str], env: Mapping[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(cmd, 0, stdout="Current session: 24% used\n", stderr="")


@pytest.fixture
def path(tmp_path: Path) -> str:
    """A PATH with a claude no test runs"""
    program = tmp_path / "bin" / "claude"
    program.parent.mkdir()
    program.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
    program.chmod(0o755)
    return str(program.parent)


def every(repo: Repo, path: str, *argv: str, tty: bool = False) -> dict[str, Ran]:
    """The seven commands run on the repo's checkout, nothing outside it read"""
    given: Sequence[tuple[Any, dict[str, Any]]] = (
        (decide_levels, {}),
        (autonomy, {"issues": lambda _root: repo.github}),
        (window, {"github": lambda _root: FakeGraphql()}),
        (roles, {"login": lambda: "hostuser", "environ": {}}),
        (usage, {"environ": {"PATH": path}, "claude": run_claude}),
        (product_show, {}),
        (product_ids, {}),
    )
    return {module.NAME: command(module, "--repo", str(repo.root), *argv, tty=tty, **extra) for module, extra in given}


def with_direction(repo: Repo, config: str) -> None:
    commit(repo, config, **{"docs/product.md": WELL_FORMED})


def test_s169_34_the_seven_commands_are_moved(repo: Repo, path: str) -> None:
    """S-169-34: each is a module of `commands/` the old CLI doesn't know, and answers with `ok`
    and its own words"""
    with_direction(repo, POLICY)
    for name, ran in every(repo, path, "--json").items():
        words = tuple(name.split())
        assert MOVED[words] == "_".join(words)
        assert words not in entry.LEFT
        found = json.loads(ran.out)
        assert (ran.code, found["ok"], found["command"], ran.err) == (0, True, name, "")
        assert ran.out.count("\n") == 1


def test_s169_34_roles_flags_and_product_ids_print_bare_text_unless_json_is_asked(repo: Repo) -> None:
    """S-169-34: a skill splices both into a command line, so off a terminal they stay text"""
    with_direction(repo, POLICY)
    given: dict[str, Any] = {"login": lambda: "octocat", "environ": {}}
    flags = "--role maintainer=octocat"
    assert text(command(roles, "--repo", str(repo.root), "--flags", **given)) == flags + "\n"
    assert answer(command(roles, "--repo", str(repo.root), "--flags", "--json", **given)) == {"flags": flags}
    lines = "U-1: A widget buyer\nG-1: Widgets reach buyers in a day\nG-3: Buyers can track a widget\n"
    lines += "Q-1: Every widget is tested\n"
    assert text(command(product_ids, "--repo", str(repo.root))) == lines
    found = answer(command(product_ids, "--repo", str(repo.root), "--json"))
    assert found["lines"] == lines
    assert found["items"][0] == {"id": "U-1", "text": "A widget buyer"}


def test_s169_34_the_others_print_json_off_a_terminal_and_text_on_one(repo: Repo, path: str) -> None:
    with_direction(repo, POLICY)
    piped, shown = every(repo, path), every(repo, path, tty=True)
    asked_json, asked_text = every(repo, path, "--json"), every(repo, path, "--text")
    for name in piped:
        if name == "product ids":
            continue
        if name != "window":  # its config has no window, so both of its answers hold no time either
            assert piped[name] == asked_json[name]
        assert shown[name] == asked_text[name]
        assert not shown[name].out.startswith("{")


@pytest.mark.parametrize("key", sorted(OLD_KEYS))
def test_s169_34_a_config_with_a_removed_key_is_refused(repo: Repo, path: str, key: str) -> None:
    """The old reader dropped the key and warned; `policy.load` refuses it, exit 2, naming the key and
    the way out (spec 166, R-4). `product ids` reads no config where no goal has a serves line, and the two
    the merge gate runs list the key (#3550)"""
    with_direction(repo, OLD_KEYS[key])
    ran = every(repo, path)
    assert ran.pop("product ids").code == 0
    for name in JUDGING:
        assert [found["key"].endswith(key) for found in answer(ran.pop(name))["refused"]] == [True], name
    for name, found in ran.items():
        said = refused_by(found)
        assert key in said and "; fix: " in said, name
        assert f"`{cli_command()} upgrade` lists the edit" in said, name


def test_s169_34_the_upgrade_a_refusal_names_lists_an_edit_for_each_removed_key() -> None:
    without = {upgrade.id for upgrade in pending(raw(POLICY + AGENTS))}
    for key, config in OLD_KEYS.items():
        assert {upgrade.id for upgrade in pending(raw(config))} - without, key
    both = POLICY + AGENTS + "notify = true\nremind_hours = 24\n"
    listed = {str(upgrade.id) for upgrade in pending(raw(both))}
    assert {"drop-agents-notify", "drop-agents-remind-hours"} <= listed


@pytest.mark.parametrize("case", sorted(BROKEN))
def test_s169_34_a_broken_config_is_refused_with_its_break(repo: Repo, path: str, case: str) -> None:
    config, why = BROKEN[case]
    with_direction(repo, config)
    ran = every(repo, path)
    assert ran.pop("product ids").code == 0
    for name in JUDGING if case == "a key nobody reads" else ():
        assert [found["key"] for found in answer(ran.pop(name))["refused"]] == ["top level foo"], name
    for name, found in ran.items():
        assert why in refused_by(found), name


def test_s169_34_product_show_local_reads_no_config(repo: Repo) -> None:
    """`--local` keeps working beside a config nobody can read, as the skills that pass it rely on"""
    with_direction(repo, BROKEN["not toml"][0])
    assert text(command(product_show, "--repo", str(repo.root), "--local", "--text")) == WELL_FORMED
    assert command(product_show, "--repo", str(repo.root), "--section", "users").code == 0  # no part of a product's


def test_s169_34_a_checkout_without_a_config(repo: Repo, path: str) -> None:
    """Without a config `decide levels`, `autonomy` and `window` have none to read; the others
    answer as for one that sets nothing"""
    with_direction(repo, POLICY)
    repo.git.run("rm", "-q", repo.policy_file)
    repo.git.run("commit", "-q", "-m", "no config")
    repo.git.run("push", "-q", "origin", "main")
    ran = every(repo, path, "--json")
    assert {name for name, found in ran.items() if found.code == 2} == {"decide levels", "autonomy", "window"}
    assert answer(ran["roles"])["roles"] == {"maintainer": {"users": ["hostuser"], "teams": [], "fallback": False}}
    assert answer(ran["usage"]) == {"windows": [{"name": "session", "used": 24}], "threshold": None, "fanout": True}


def test_s169_34_a_malformed_sandbox_key_is_listed_and_the_rest_read(repo: Repo, path: str) -> None:
    """`refused` holds what `policy.load` drops with its reason: a malformed [agents.sandbox] key (R-5)"""
    with_direction(repo, POLICY + AGENTS + '[agents.sandbox]\ndomains = "nope"\n')
    ran = every(repo, path, "--json")
    for name in ("decide levels", "autonomy", "roles"):
        [found] = answer(ran[name])["refused"]
        assert found["key"] == "[agents.sandbox] domains", name
        assert set(found) >= {"key", "spec", "off", "fix"}
    assert "refused: [agents.sandbox] domains" in text(command(decide_levels, "--repo", str(repo.root), "--text"))
