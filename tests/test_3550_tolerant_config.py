"""One unknown or removed config key stops neither the commands the merge gate runs nor the merge (#3550,
D-64); a typo in a protective setting stops both"""

from pathlib import Path
from typing import Any

import pytest

from shipmill import policy, refused
from shipmill.commands import decide_classify, roles, window
from shipmill.errors import ReleaseError
from shipmill.policy.settings import RETIRED

from .conftest import POLICY, Repo
from .moved_commands import Ran, answer, command, refused_by, text
from .test_app_gh_merge import CODE, WITH_APP, FakeReads, Reader, Runner, connected, gh, sent_to_gh
from .test_decide_cli import commit
from .test_land_window import WINDOW, FakeGraphql

AGENTS = '\n[agents]\nprompt = "/t"\n'
STRAYS = {
    "an unknown top-level key": ("zzz = 1\n" + POLICY + WINDOW, "top level zzz"),
    "an unknown table": (POLICY + WINDOW + "\n[zzz]\na = 1\n", "top level zzz"),
    "an unknown key of a table": (POLICY + WINDOW + AGENTS + "zzz = 1\n", "[agents] zzz"),
    "a removed key": (POLICY + WINDOW + AGENTS + "plugin_update = true\n", "[agents] plugin_update"),
    "a removed table": (POLICY + WINDOW + "\n[notices]\n", "top level notices"),
}
NEAR = ["decision", "Decisions", "DECISION", "decisons", "descisions", "desicions", "decission", "deicsions"]
FAR = ["decision_log", "conditions", "permissions", "deci"]


def ran(repo: Repo, module: Any, *args: str) -> Ran:
    given: Any = {
        window: {"github": lambda _root: FakeGraphql()},
        roles: {"login": lambda: "hostuser", "environ": {}},
        decide_classify: {},
    }[module]
    return command(module, "--repo", str(repo.root), *args, **given)


def classified(repo: Repo) -> Ran:
    return ran(repo, decide_classify, "--files", "a.py")


@pytest.mark.parametrize("name", STRAYS)
def test_3550_window_and_roles_list_a_key_shipmill_doesnt_know_and_answer(repo: Repo, name: str) -> None:
    config, key = STRAYS[name]
    commit(repo, config)
    for module in (window, roles):
        assert [found["key"] for found in answer(ran(repo, module))["refused"]] == [key], module.NAME
    assert answer(ran(repo, window))["spacing_minutes"] == 30


@pytest.mark.parametrize("name", STRAYS)
def test_3550_the_text_form_names_the_key(repo: Repo, name: str) -> None:
    config, key = STRAYS[name]
    commit(repo, config)
    why = "was removed" if "removed" in name else "is no key shipmill reads"
    classify = ran(repo, decide_classify, "--files", "a.py", "--text")
    for found in (classify, ran(repo, roles, "--text")):
        assert f"refused: {key} {why}; " in text(found)
    assert key in text(ran(repo, window, "--text"))


def test_3550_the_answer_says_why_the_key_is_listed(repo: Repo) -> None:
    commit(repo, STRAYS["an unknown table"][0])
    [found] = answer(ran(repo, window))["refused"]
    assert found["why"] == "is no key shipmill reads"


def test_3550_a_config_without_a_window_lists_the_key_too(repo: Repo) -> None:
    commit(repo, POLICY + "\n[zzz]\na = 1\n")
    found = answer(ran(repo, window))
    assert (found["configured"], [r["key"] for r in found["refused"]]) == (False, ["top level zzz"])


@pytest.mark.parametrize(
    "table", ["land.windows", "land.windw", "land.Window", "lnad.window", "Land.window", "l.window"]
)
def test_3550_a_mistyped_name_of_the_windows_table_stops_the_gates_commands(repo: Repo, table: str) -> None:
    """Dropped, the hours the owner closed would be lost. `decide classify` stops too: the gate runs `window`
    only where the config has [land.window] by its right name"""
    commit(repo, POLICY + AGENTS + WINDOW.replace("[land.window]", f"[{table}]"))
    for found in (classified(repo), ran(repo, window), ran(repo, roles)):
        assert "did you mean [land.window]?" in refused_by(found)


def test_3550_any_other_key_of_land_stops_them(repo: Repo) -> None:
    commit(repo, POLICY + "\n[land]\nzzz = 1\n")
    for found in (classified(repo), ran(repo, window)):
        assert "[land] zzz is no key shipmill reads; did you mean [land.window]?" in refused_by(found)


def test_3550_a_window_that_is_no_table_stops_nothing(repo: Repo) -> None:
    commit(repo, POLICY + "\n[zzz]\nwindow = 1\n")
    assert [found["key"] for found in answer(classified(repo))["refused"]] == ["top level zzz"]


def test_3550_a_mistyped_key_of_the_window_stops_it_naming_the_key_it_was_meant_to_be(repo: Repo) -> None:
    """Dropped, it would turn the spacing off unseen"""
    commit(repo, POLICY + WINDOW.replace("spacing_minutes", "spacing_minuts"))
    said = refused_by(ran(repo, window))
    assert "[land.window]: unknown keys ['spacing_minuts']" in said
    assert "did you mean spacing_minutes?" in said


@pytest.mark.parametrize("table", NEAR)
def test_3550_a_table_that_is_a_near_miss_of_decisions_stops_the_gates_commands(repo: Repo, table: str) -> None:
    """Dropped, its levels would be lost and the defaults judge"""
    commit(repo, POLICY + WINDOW + AGENTS + f'\n[{table}]\nsecurity = "never"\n')
    for found in (classified(repo), ran(repo, window), ran(repo, roles)):
        said = refused_by(found)
        assert f"[{table}] is no table shipmill knows; did you mean [decisions]?" in said
        assert "the maintainer merges the fix by hand" in found.out


def test_3550_a_near_miss_below_the_table_or_beside_it_stops_them_too(repo: Repo) -> None:
    for body in ('[decision.paths.security]\n"a/**" = "never"\n', '[decisions]\n[decision]\nsecurity = "never"\n'):
        commit(repo, POLICY + "\n" + body)
        assert "did you mean [decisions]?" in refused_by(classified(repo))


@pytest.mark.parametrize("table", FAR)
def test_3550_a_table_farther_from_decisions_is_listed_and_stops_nothing(repo: Repo, table: str) -> None:
    commit(repo, POLICY + f"\n[{table}]\na = 1\n")
    assert [found["key"] for found in answer(classified(repo))["refused"]] == [f"top level {table}"]


def test_3550_a_near_miss_that_is_no_table_sets_no_level_and_stops_nothing(repo: Repo) -> None:
    commit(repo, 'decision = "ask"\n' + POLICY)
    assert [found["key"] for found in answer(classified(repo))["refused"]] == ["top level decision"]


def test_3550_a_malformed_value_still_stops_them(repo: Repo) -> None:
    commit(repo, POLICY + WINDOW.replace("= 30", '= "30"'))
    assert "spacing_minutes must be an integer" in refused_by(ran(repo, window))
    commit(repo, POLICY + AGENTS + "\n[agents.roles]\nmaintainer = 1\n")
    assert "maintainer" in refused_by(ran(repo, roles))


def test_3550_every_other_command_and_a_config_given_by_name_stay_strict(repo: Repo, tmp_path: Path) -> None:
    """A config not merged yet is shown its unknown key before it lands"""
    config, _ = STRAYS["an unknown table"]
    with pytest.raises(policy.Invalid, match=r"unknown keys \['zzz'\]"):
        policy.load(config, "cfg")
    commit(repo, POLICY)
    given = tmp_path / "given.toml"
    given.write_text(config, encoding="utf-8")
    assert "unknown keys ['zzz']" in refused_by(ran(repo, roles, "--config", str(given)))


@pytest.mark.parametrize("name", ["an unknown top-level key", "an unknown table"])
def test_3550_the_merge_names_the_key_and_runs(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    config, key = STRAYS[name]
    app_key = connected(repo, tmp_path, config + WITH_APP)
    runner = Runner()
    assert gh(repo, tmp_path, app_key, ["pr", "merge", "7"], Reader(FakeReads((CODE,))), runner) == 0
    assert [argv[1:] for argv in runner.calls] == [sent_to_gh(["pr", "merge", "7"])]
    assert f"shipmill: refused: {key} " in capsys.readouterr().err


def test_3550_the_merge_names_each_removed_key_it_reads_past(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    app_key, runner = connected(repo, tmp_path, POLICY + WITH_APP + 'credit = "off"\n[notices]\n'), Runner()
    assert gh(repo, tmp_path, app_key, ["pr", "merge", "7"], Reader(FakeReads((CODE,))), runner) == 0
    said = capsys.readouterr().err
    assert "refused: [agents] credit was removed" in said and "refused: top level notices was removed" in said


def test_3550_the_retired_keys_are_those_the_old_reader_calls_deprecated() -> None:
    old = {("", key) for key in refused.DEPRECATED} | {("[agents]", key) for key in refused.DEPRECATED_AGENTS}
    assert old == RETIRED


@pytest.mark.parametrize(
    ("body", "meant"),
    [
        ('\n[decision]\nsecurity = "never"\n', "[decisions]"),
        (WINDOW.replace("[land.window]", "[lnad.window]"), "[land.window]"),
        (WINDOW.replace("spacing_minutes", "spacing_minuts"), "spacing_minutes"),
    ],
)
def test_3550_the_merge_is_refused_for_a_typo_in_a_protective_setting(
    repo: Repo, tmp_path: Path, body: str, meant: str
) -> None:
    app_key, runner = connected(repo, tmp_path, POLICY + WITH_APP + body), Runner()
    with pytest.raises(ReleaseError) as stopped:
        gh(repo, tmp_path, app_key, ["pr", "merge", "7"], Reader(FakeReads((CODE,))), runner)
    assert f"did you mean {meant}?" in str(stopped.value)
    assert runner.calls == []
