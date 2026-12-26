"""Spec 175, slice 3: `state setup` runs from `commands/` and reads the config through `policy` alone
(S-175-7), writes nothing without `--fix` and three things with it (S-175-8), and creates a label as the
identity [agents] names (S-175-9)"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill import commands
from shipmill.commands import state_setup
from shipmill.commands._state_setup.row import DONE, State
from shipmill.domain.errors import ShipmillError
from shipmill.policy.wanted_labels import wanted_labels
from shipmill.views import state_setup as view

from .conftest import POLICY
from .setup_out import AGENTS, APP, CONFIG, PERSON, REPO, FakeHub, Setups, with_app

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ".claude/settings.json"
ENABLED = '{"enabledPlugins": {"shipmill@shipmill": true}}'
BARE = tuple(str(label.name) for label in wanted_labels(None))
IDENTITIES = {
    "no config": (None, PERSON),
    "no [agents]": (CONFIG, PERSON),
    "identity host": (CONFIG + AGENTS + 'identity = "host"\n', PERSON),
    "app_id": (CONFIG + with_app(), APP),
}
NOBODY = {
    "unchosen": (AGENTS, "app_id"),
    "none": (AGENTS + 'identity = "none"\n', "none"),
}


# -- S-175-7: the command, and its one reader of the config ----------------------------------------


def test_s175_7_the_command_is_the_modules_and_the_old_one_is_gone() -> None:
    """S-175-7"""
    assert commands.MOVED["state", "setup"] == "state_setup"
    old = ROOT / "src" / "shipmill" / "state"
    assert not (old / "setup.py").exists() and not (old / "watch.py").exists()


@pytest.mark.parametrize(
    "changelog",
    [
        '\n[changelog]\nstyle = "keep-a-changelog"\nfragments = "changelog.d"\n',
        'changelog = { style = "keep-a-changelog", fragments = "changelog.d" }\n',
        'changelog.style = "keep-a-changelog"\nchangelog.fragments = "changelog.d"\n',
    ],
    ids=["table", "inline", "dotted"],
)
def test_s175_7_every_form_of_the_changelog_table_is_read(tmp_path: Path, changelog: str) -> None:
    """S-175-7, #3250: setup told nothing of the rules files where the config wrote [changelog] inline"""
    setups = Setups.at(tmp_path, CONFIG + changelog)
    setups.write("CONTRIBUTING.md", "# Rules\n\nAdd your entry under Unreleased\n")
    said = setups.details()["CHANGELOG_RULES"]
    assert said.startswith("CONTRIBUTING.md:3 mentions Unreleased") and "changelog.d/<issue>-<slug>.md" in said


@pytest.mark.parametrize("changelog", ["", "changelog = { style = 'keep-a-changelog' }\n"])
def test_s175_7_no_rules_row_without_fragments(tmp_path: Path, changelog: str) -> None:
    """S-175-7"""
    setups = Setups.at(tmp_path, CONFIG + changelog)
    setups.write("CONTRIBUTING.md", "Add your entry under Unreleased\n")
    assert "CHANGELOG_RULES" not in setups.details()


@pytest.mark.parametrize(
    ("config", "said"),
    [
        ("[agents\n", "shipmill.toml"),
        (CONFIG.replace("off", "yolo"), "mode"),
        (CONFIG + AGENTS + 'identity = "nobody"\n', "identity"),
        (CONFIG + with_app() + 'identity = "none"\n', "app_id"),
        (CONFIG + AGENTS + 'plugin = "both"\n', "plugin"),
        (CONFIG + '\n[autonomy]\nrevert = "auto"\n', "revert"),
        ("autonomy = 1\n", "autonomy"),
    ],
)
def test_s175_7_a_config_policy_refuses_stops_setup_before_any_write(tmp_path: Path, config: str, said: str) -> None:
    """S-175-7: the refusal is `policy`'s, and --fix has written nothing by then"""
    setups = Setups.at(tmp_path, config, FakeHub(deletes="false"))
    before = setups.files()
    with pytest.raises(ShipmillError, match=said):
        setups.run("--fix")
    assert setups.hub.writes == [] and setups.files() == before


# -- S-175-8: what it writes -----------------------------------------------------------------------


@pytest.mark.parametrize("config", [config for config, _ in IDENTITIES.values()], ids=IDENTITIES.keys())
@pytest.mark.parametrize("settings", [None, ENABLED])
def test_s175_8_without_fix_nothing_is_written(tmp_path: Path, config: str | None, settings: str | None) -> None:
    """S-175-8"""
    setups = Setups.at(tmp_path, config, FakeHub(deletes="false"))
    if settings is not None:
        setups.write(SETTINGS, settings)
    before = setups.files()
    found = setups.details()
    assert setups.hub.writes == [] and setups.files() == before
    assert "LABELS_MISSING" in found and "BRANCH_DELETE_OFF" in found
    assert ("PLUGIN_COMMITTED" in found) is (settings is not None)


def test_s175_8_with_fix_it_writes_the_labels_the_plugins_lines_and_the_branch_setting(tmp_path: Path) -> None:
    """S-175-8: the labels it lacks alone, one of them there under another case, and no other file"""
    held = ["BLOCKED", *(name for name in BARE if name not in ("blocked", "postponed"))]
    setups = Setups.at(tmp_path, CONFIG + with_app() + 'plugin = "repo"\n', FakeHub(list(held), deletes="false"))
    setups.write("CONTRIBUTING.md", "Add your entry under Unreleased\n")
    setups.write(SETTINGS, '{\n    "model": "opus"\n}\n')
    before = setups.files()
    found = setups.details("--fix")
    created = [name for who, name in setups.hub.writes if who == APP]
    assert "postponed" in created and "needs-decision" in created
    assert not {name.casefold() for name in held} & set(created)
    assert setups.hub.writes == [*((APP, name) for name in created), (PERSON, "delete_branch_on_merge")]
    after = setups.files()
    assert {name for name in after if after[name] != before.get(name)} == {SETTINGS} and set(after) == set(before)
    text = after[SETTINGS].decode()
    assert text.startswith('{\n    "model": "opus",\n    "extraKnownMarketplaces"') and text.endswith("}\n")
    assert json.loads(text)["enabledPlugins"] == {"shipmill@shipmill": True}
    assert {"PLUGIN_OK", "LABELS_OK", "BRANCH_DELETE_ON"} <= set(found)


def test_s151_13_a_label_there_in_another_case_is_not_missing_and_not_created(tmp_path: Path) -> None:
    """S-151-13"""
    setups = Setups.at(tmp_path, CONFIG + with_app(), FakeHub(["NEEDS-DECISION"]))
    assert "needs-decision" not in setups.details()["LABELS_MISSING"]
    setups.run("--fix")
    assert (APP, "needs-decision") not in setups.hub.writes


def test_s175_8_a_second_fix_writes_nothing(tmp_path: Path) -> None:
    """S-175-8"""
    setups = Setups.at(tmp_path, CONFIG + with_app() + 'plugin = "repo"\n', FakeHub(deletes="false"))
    setups.run("--fix")
    setups.hub.writes.clear()
    before = setups.files()
    setups.run("--fix")
    assert setups.hub.writes == [] and setups.files() == before


def test_s175_8_a_plugin_committed_against_the_config_is_taken_out(tmp_path: Path) -> None:
    """S-175-8: a file the plugin's lines alone filled goes with them"""
    setups = Setups.at(tmp_path)
    setups.write(SETTINGS, ENABLED)
    assert "PLUGIN_OK" in setups.details("--fix")
    assert not (setups.root / SETTINGS).exists()


@pytest.mark.parametrize("plugin", ["host", "repo"])
def test_s175_8_a_plugin_turned_off_on_purpose_is_left(tmp_path: Path, plugin: str) -> None:
    """S-175-8"""
    text = ENABLED.replace("true", "false")
    setups = Setups.at(tmp_path, CONFIG + with_app() + f'plugin = "{plugin}"\n')
    setups.write(SETTINGS, text)
    assert "PLUGIN_DISABLED" in setups.details("--fix")
    assert (setups.root / SETTINGS).read_text(encoding="utf-8") == text


def test_s175_8_a_setting_github_doesnt_take_is_refused(tmp_path: Path) -> None:
    """S-175-8"""
    setups = Setups.at(tmp_path, hub=FakeHub(list(BARE), deletes="false", takes="false"))
    with pytest.raises(ShipmillError, match="didn't turn delete_branch_on_merge on"):
        setups.run("--fix")


@pytest.mark.parametrize("read", ["", "null"])
def test_s175_8_a_setting_the_login_cant_see_is_never_off(tmp_path: Path, read: str) -> None:
    """S-175-8"""
    setups = Setups.at(tmp_path, hub=FakeHub(deletes=read))
    with pytest.raises(ShipmillError, match="expected true or false"):
        setups.run("--fix")
    assert setups.hub.writes == []


def test_s175_8_a_label_another_run_made_first_is_there(tmp_path: Path) -> None:
    """S-175-8"""
    setups = Setups.at(tmp_path, hub=FakeHub(raced=("blocked",)))
    assert "LABELS_OK" in setups.details("--fix")
    assert (PERSON, "blocked") not in setups.hub.writes


def test_s175_8_a_failure_names_what_was_made_before_it(tmp_path: Path) -> None:
    """S-175-8: no later write is tried, and a run after it makes the rest"""
    setups = Setups.at(tmp_path, hub=FakeHub(deletes="false", refuses=(BARE[1],)))
    with pytest.raises(ShipmillError, match=f"422.*before that, --fix had created the label {BARE[0]}"):
        setups.run("--fix")
    assert setups.hub.writes == [(PERSON, BARE[0])]
    setups.hub.refuses = ()
    assert "LABELS_OK" in setups.details("--fix") and setups.hub.deletes == "true"


# -- S-175-9: who creates a label ------------------------------------------------------------------


# proves: S-050-7
@pytest.mark.parametrize(("config", "who"), IDENTITIES.values(), ids=IDENTITIES.keys())
def test_s175_9_a_label_is_created_as_the_identity_agents_names(tmp_path: Path, config: str | None, who: str) -> None:
    """S-175-9, S-050-7; the branch setting is the person's to turn on, since the App has no right to"""
    setups = Setups.at(tmp_path, config, FakeHub(deletes="false"))
    setups.run("--fix")
    *labels, branch = setups.hub.writes
    assert labels and {login for login, _ in labels} == {who}
    assert branch == (PERSON, "delete_branch_on_merge")


@pytest.mark.parametrize(("agents", "said"), NOBODY.values(), ids=NOBODY.keys())
@pytest.mark.parametrize("held", [(), None], ids=["labels missing", "every label there"])
def test_s175_9_nothing_is_written_when_agents_names_no_identity(
    tmp_path: Path, agents: str, said: str, held: tuple[str, ...] | None
) -> None:
    """S-175-9: no label, no line of the settings file, and no branch setting"""
    config = CONFIG + agents + 'plugin = "repo"\n'
    setups = Setups.at(tmp_path, config, FakeHub(deletes="false"))
    if held is None:
        setups.hub.labels = [name.strip() for name in setups.details()["LABELS_MISSING"].split(",")]
    before = setups.files()
    with pytest.raises(ShipmillError, match=said):
        setups.run("--fix")
    assert setups.hub.writes == [] and setups.files() == before


def test_s175_9_an_app_without_its_key_never_falls_back_to_the_person(tmp_path: Path) -> None:
    """S-175-9, D-14"""
    setups = Setups.at(tmp_path, CONFIG + with_app(), FakeHub(deletes="false"))
    setups.environ["SHIPMILL_APP_KEY"] = str(tmp_path / "gone.pem")
    before = setups.files()
    with pytest.raises(ShipmillError):
        setups.run("--fix")
    assert setups.hub.writes == [] and setups.files() == before


# -- the command as it is run ----------------------------------------------------------------------


def test_the_view_prints_a_line_per_row_and_exits_1_on_an_action(tmp_path: Path) -> None:
    config = POLICY + with_app() + '\n[autonomy]\nland = "propose"\n'
    found = Setups.at(tmp_path, config).run("--fix")
    assert found.action is False and view.VIEWS[0].exits is not None
    said = view.lines(found, ())
    assert said[0] == "RELEASE_READY     mode = release" and len(said) == len(found.rows)
    assert Setups.at(tmp_path / "bare", None).run().action is True


def test_every_state_is_done_or_named_in_the_skill() -> None:
    skill = (ROOT / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
    watch = (ROOT / "skills" / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    unnamed = {state for state in set(State) - DONE if state not in skill and state not in watch}
    first_steps = {State.RELEASE_MISSING, State.RELEASE_FOREIGN, State.RELEASE_OFF, State.RELEASE_DRY_RUN}
    assert unnamed <= first_steps | {State.AGENTS_MISSING}  # their rows name the step


def test_another_repos_checkout_is_refused(tmp_path: Path) -> None:
    setups = Setups.at(tmp_path)
    with pytest.raises(ShipmillError):
        state_setup.run(["romamo/other", "--repo", str(setups.root), "--fix"], setups.machine)
    assert setups.hub.calls == []


def test_the_script_and_the_cli_run_the_command() -> None:
    script = ROOT / "skills" / "shipmill-setup" / "scripts" / "setup_state.py"
    for command in ([sys.executable, str(script)], [sys.executable, "-m", "shipmill", "state", "setup"]):
        ran = subprocess.run([*command, "not-a-repo"], capture_output=True, text=True, check=False)
        assert ran.returncode == 2 and "not-a-repo" in ran.stdout + ran.stderr, ran


def test_repo_dir_is_another_name_of_repo(tmp_path: Path) -> None:
    setups = Setups.at(tmp_path)
    assert state_setup.run([REPO, "--repo-dir", str(setups.root)], setups.machine) == setups.run()
