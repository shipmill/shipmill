"""`state setup`'s rows: the state each part of a repository's setup reads, and what its row says to do. What the
command writes, and as whom, is test_s175_setup.py's"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands._state_setup import config_rows, host_rows, texts
from shipmill.commands._state_setup.config_rows import Config, Sibling
from shipmill.commands._state_setup.row import DONE, Row, State
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.host.setup_tree import RULES, SetupTree, app_keys
from shipmill.policy.agents import Plugin
from shipmill.policy.plugin_settings import PluginSettings
from shipmill.store.watch_host import skill_names

from .conftest import POLICY
from .setup_out import AGENTS, CALLER, CONFIG, REPO, FakeHub, Setups, with_app
from .test_app import APP_ID

ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "skills" / "shipmill-setup" / "SKILL.md").read_text(encoding="utf-8")
SKILLS = skill_names(ROOT / "skills")


def config(text: str) -> Config:
    return Config.of(CONFIG + text, REPO)


# -- releases --------------------------------------------------------------------------------------


def released(text: str | None, **workflows: str) -> State:
    files = {f"{name}.yml": body for name, body in workflows.items()}
    return config_rows.release_row(None if text is None else Config.of(text, REPO), files.get).state


@pytest.mark.parametrize(
    ("mode", "state"),
    [("release", State.RELEASE_READY), ("dry-run", State.RELEASE_DRY_RUN), ("off", State.RELEASE_OFF)],
)
def test_the_config_mode_sets_the_release_state(mode: str, state: State) -> None:
    assert released(POLICY.replace('mode = "release"', f'mode = "{mode}"'), release=CALLER) is state


@pytest.mark.parametrize("text", [None, "", AGENTS, f'name = "demo"\n{AGENTS}'])
def test_a_repo_without_release_keys_needs_releases_set_up(text: str | None) -> None:
    assert released(text, release=CALLER) is State.RELEASE_MISSING


def test_a_release_workflow_counts_by_whose_it_calls() -> None:
    old = CALLER.replace("shipmill/shipmill/", "romamo/shipmill/")  # shipmill's path before it moved to the org
    local = "jobs:\n  p:\n    uses: ./.github/workflows/prepare.yml\n"
    assert released(POLICY, release=old) is State.RELEASE_READY
    assert released(POLICY, release=local, prepare="name: shipmill prepare\n") is State.RELEASE_READY
    assert released(POLICY, release=local, prepare="name: other prepare\n") is State.RELEASE_FOREIGN
    assert released(POLICY, release="jobs:\n  r:\n    uses: someone/else/x.yml@v1\n") is State.RELEASE_FOREIGN
    assert released(POLICY) is State.RELEASE_FOREIGN


# -- agents ----------------------------------------------------------------------------------------


def no_login() -> str:
    raise AssertionError("the login is read only where sessions write as the person")


def agents(text: str) -> list[Row]:
    return config_rows.agents_rows(config(text), SKILLS, no_login)


PROMPT = '\n[agents]\nprompt = "/t"\n'
LEVELS = '\n[autonomy]\nland = "propose"\n'


@pytest.mark.parametrize(
    ("text", "state"),
    [
        ("", State.AGENTS_MISSING),
        (PROMPT, State.AGENTS_NO_APP),  # before a missing mode
        (PROMPT + 'identity = "app"\nmode = "headless"\n', State.AGENTS_NO_APP),  # #1429
        (PROMPT + "app_id = 7\n", State.AGENTS_NO_MODE),  # #205, D-20
        (PROMPT + 'app_id = 7\n\n[operate]\nincident_label = "x"\n', State.AGENTS_NO_MODE),  # another table is no mode
        (PROMPT + '  app_id = 7\n  mode = "interactive"\n', State.AGENTS_OK),
        (PROMPT + 'identity = "host"\n', State.AGENTS_NO_MODE),
        (PROMPT + 'identity = "none"\nmode = "interactive"\n', State.AGENTS_NO_WRITE),  # #1429, D-98
    ],
)
def test_s005_16_the_agents_section_reads_the_first_state_that_applies(text: str, state: State) -> None:
    """S-005-16, D-19"""
    assert agents(text)[0].state is state


def test_1429_identity_host_names_the_login_sessions_write_as() -> None:
    held = config(PROMPT + 'identity = "host"\nmode = "headless"\n' + LEVELS)
    (row,) = config_rows.agents_rows(held, SKILLS, lambda: "octo")
    assert row.state is State.AGENTS_OK and row.detail.endswith("sessions write as octo")


@pytest.mark.parametrize(
    "extra",
    [
        "",
        '\n[autonomy]\nrelease = "act"\nrollback = "act"\n',  # the release side only: init's [autonomy]
        '\n[autonomy]\nupgrade = "propose"\n# triage = "act"\n',  # a comment sets nothing
    ],
)
def test_s040_13_agents_without_an_agent_stage_level_is_implicit(extra: str) -> None:
    """S-040-13"""
    ok, row = agents(with_app() + extra)
    assert ok.state is State.AGENTS_OK and row.state is State.AUTONOMY_IMPLICIT and row.action
    assert "shipmill-setup's Autonomy step" in row.detail and "`AUTONOMY_IMPLICIT`" in SKILL


@pytest.mark.parametrize("stage", ['triage = "act"', 'fix = "observe"', 'land = "propose"'])
def test_s040_13_any_agent_stage_set_is_not_implicit(stage: str) -> None:
    """S-040-13"""
    assert [row.state for row in agents(f"{with_app()}\n[autonomy]\n{stage}\n")] == [State.AGENTS_OK]


@pytest.mark.parametrize(
    ("prompt", "found"),
    [
        ("/github-issue-triage {repo} triage; then /github-pr-triage", ("github-issue-triage", "github-pr-triage")),
        ("/github-ship-watch {repo}. Then /github-ship-watch again", ("github-ship-watch",)),
        ("/shipmill:github-issue-triage {repo} merge when green", ()),
        ("run skills/github-issue-triage/scripts/triage_state.py, see /github-issue-triage/x", ()),
        ("/github-issue-triager {repo} or /my-skill or github-issue-triage", ()),
        ("/other:github-issue-triage {repo}", ()),
    ],
)
def test_a_prompt_calls_a_shipmill_skill_only_by_its_slash_name(prompt: str, found: tuple[str, ...]) -> None:
    assert texts.bare_calls(prompt, SKILLS) == found


def test_an_unprefixed_prompt_is_a_row_of_its_own_with_the_fix() -> None:
    """#236: a link in ~/.claude/skills ran in place of the plugin's skill"""
    ok, row = agents(with_app(AGENTS.replace("shipmill:", "")) + LEVELS)
    assert ok.state is State.AGENTS_OK and row.state is State.AGENTS_UNPREFIXED and row.action
    assert row.detail.endswith("runs in place of the plugin's; write /shipmill:github-issue-triage")


@pytest.mark.parametrize(
    "path",
    [
        ".github/shipmill.toml",
        "README.md",
        "docs/install.md",
        "docs/flow.md",
        "docs/design/agent-modes.md",
        "skills/shipmill-setup/SKILL.md",
        "skills/github-ship-watch/SKILL.md",
        "src/shipmill/policy/callers.py",
        "src/shipmill/policy/starting_config.py",
    ],
)
def test_every_prompt_shipmill_writes_or_recommends_names_the_plugins_skills(path: str) -> None:
    assert texts.bare_calls((ROOT / path).read_text(encoding="utf-8"), SKILLS) == ()  # #236


def test_shipmills_own_config_passes_its_agents_check() -> None:
    own = Config.of((ROOT / ".github" / "shipmill.toml").read_text(encoding="utf-8"), "shipmill/shipmill")
    assert [row.state for row in config_rows.agents_rows(own, SKILLS, no_login)] == [State.AGENTS_OK]


# -- whom agents write as --------------------------------------------------------------------------


def unread() -> list[Sibling]:
    raise AssertionError("the siblings are read only where nobody chose")


# proves: S-082-1
@pytest.mark.parametrize(
    ("text", "state", "named"),
    [
        (with_app(), State.IDENTITY_APP, str(APP_ID)),
        (AGENTS + 'identity = "host"\n', State.IDENTITY_HOST, 'identity = "host"'),
        (AGENTS + 'identity = "none"\n', State.IDENTITY_NONE, 'identity = "none"'),
    ],
)
def test_s082_7_a_recorded_choice_is_done_and_reads_no_sibling(text: str, state: State, named: str) -> None:
    """S-082-1, S-082-7"""
    row = config_rows.identity_row(config(text), {}, unread)
    assert row.state is state and named in row.detail and not row.action


def test_s082_7_unchosen_names_each_app_the_person_has_and_each_config_unread(tmp_path: Path) -> None:
    """S-082-7, #1375: by a key file's name, never opened, and by a sibling's config"""
    folder = tmp_path / ".config" / "shipmill"
    folder.mkdir(parents=True)
    for name in ("app-77.pem", f"app-{APP_ID}.pem", "app-x.pem", "other.pem"):
        (folder / name).write_text("not a key\n", encoding="utf-8")
        (folder / name).chmod(0)
    siblings = [
        Sibling("me/api", APP_ID),
        Sibling("me/bare"),
        Sibling.of("me/broken", "[agents\napp_id = 5\n"),
        Sibling("me/down", unread="HTTP 502"),
        Sibling("me/web", 9),
    ]
    row = config_rows.identity_row(config(AGENTS), app_keys(tmp_path), lambda: siblings)
    assert row.state is State.IDENTITY_UNCHOSEN and row.action
    assert row.detail.endswith(
        "the host's Apps: 9 (me/web), 77 (key at ~/.config/shipmill/app-77.pem),"
        f" {APP_ID} (key at ~/.config/shipmill/app-{APP_ID}.pem, me/api);"
        " a sibling's app_id may be missing: me/down (unread: HTTP 502)"
    )
    for choice in ("app_id = <id>", "shipmill app-create", 'identity = "host"', 'identity = "none"'):
        assert choice in row.detail


@pytest.mark.parametrize("held", [None, config("")])
def test_s082_7_unchosen_is_an_action_only_with_an_agents_section(held: Config | None) -> None:
    """S-082-7"""
    row = config_rows.identity_row(held, {}, lambda: [])
    assert row.state is State.IDENTITY_UNCHOSEN and row.detail.endswith("the host has no App yet")
    assert not row.action


# -- the product -----------------------------------------------------------------------------------


def product(siblings: dict[str, str | None], extra: str = "", agents: str = with_app()) -> Row:
    found = [Sibling.of(name, text) for name, text in sorted(siblings.items())]
    return config_rows.product_row(REPO, config(agents + extra), lambda: found)


def test_s043_3_siblings_are_the_owners_repos_with_the_same_app_id() -> None:
    """S-043-3"""
    other = with_app().replace(str(APP_ID), "7")
    row = product({"me/api": with_app(), "me/bare": None, "me/other": other, "me/plain": CONFIG, "me/web": with_app()})
    assert row.state is State.PRODUCT_SIBLINGS and row.action
    assert row.detail.startswith(f"me/api, me/web set app_id {APP_ID} too")
    assert "me/other" not in row.detail and "me/bare" not in row.detail and "me/plain" not in row.detail


@pytest.mark.parametrize(
    ("hub", "route"),
    [
        (FakeHub(), "user/repos?affiliation=owner&per_page=100"),
        (FakeHub(login="someone"), "users/romamo/repos?per_page=100"),
        (FakeHub(login="someone", kind="Organization"), "orgs/romamo/repos?per_page=100"),
    ],
)
def test_s043_3_the_listing_follows_the_owner_and_leaves_archived_repos_out(
    tmp_path: Path, hub: FakeHub, route: str
) -> None:
    """S-043-3; an organization's listing needs no login, which `gh api user` refuses an App's token"""
    hub.others, hub.archived = {"romamo/api": CONFIG + with_app(), "romamo/old": None}, ("romamo/old",)
    assert "PRODUCT_SIBLINGS" in Setups.at(tmp_path, CONFIG + with_app(), hub).details()
    called = [word for call in hub.calls for word in call]
    assert route in called and not any("romamo/old/" in word for word in called)
    assert ("user" in called) is (hub.kind == "User")


@pytest.mark.parametrize("listed", ["romamo/demo", "Romamo/Demo"])
def test_s043_4_a_sibling_listing_this_repo_reads_product_listed(listed: str) -> None:
    """S-043-4: before PRODUCT_SIBLINGS, though me/api is one"""
    home = with_app() + f'\n[product]\nrepos = ["{listed}", "me/web"]\n'
    row = product({"me/api": with_app(), "me/product": home})
    assert row.state is State.PRODUCT_LISTED and row.action
    assert 'write [product] home = "me/product"' in row.detail
    both = product({"me/a": home, "me/b": home})
    assert 'home = "me/a" or home = "me/b"' in both.detail and "picks one" in both.detail
    other = product({"me/product": home.replace(str(APP_ID), "7")})
    assert other.state is State.PRODUCT_OK  # a home of another App


@pytest.mark.parametrize(
    "text",
    [
        "",
        AGENTS,
        with_app() + "\n[product]\nstandalone = true\n",
        with_app() + '\n[product]\nhome = "me/product"\n',
        with_app() + '\n[product]\nrepos = ["me/api"]\n',
    ],
)
def test_s043_5_a_product_table_or_no_app_reads_ok_with_no_sibling_read(text: str) -> None:
    """S-043-5"""
    assert config_rows.product_row(REPO, config(text), unread).state is State.PRODUCT_OK


def test_s043_5_no_sibling_found_reads_ok() -> None:
    """S-043-5"""
    assert product({"me/bare": None}) == Row(State.PRODUCT_OK, f"no other repo of romamo sets app_id {APP_ID}")


def test_s043_6_a_sibling_config_it_cant_read_is_named_and_skipped() -> None:
    """S-043-6"""
    broken = {"me/bad": with_app() + "\n[product]\nrepos = 1\n", "me/broken": "[agents\napp_id = 42\n"}
    row = product({"me/api": with_app(), **broken})
    assert row.state is State.PRODUCT_SIBLINGS and row.detail.startswith("me/api sets app_id")
    for name in broken:
        assert f"skipped, its config can't be read: {name}:.github/shipmill.toml" in row.detail


# proves: S-082-7
def test_s043_6_a_sibling_github_doesnt_give_stops_the_product_row_alone(tmp_path: Path) -> None:
    """S-043-6, S-082-7, #1375: the identity row names it and goes on"""

    def down() -> FakeHub:
        return FakeHub(others={"romamo/api": None}, down=("romamo/api",))

    with pytest.raises(ShipmillError, match="romamo/api's .github/shipmill.toml can't be read: .*502"):
        Setups.at(tmp_path / "app", CONFIG + with_app(), down()).run()
    found = Setups.at(tmp_path / "bare", CONFIG, down()).details()
    assert "romamo/api (unread: " in found["IDENTITY_UNCHOSEN"] and "BRANCH_DELETE_ON" in found


# -- where the plugin loads ------------------------------------------------------------------------

PROJECT = Path("/work/demo")
ENABLED = {"enabledPlugins": {"shipmill@shipmill": True}}


def settings(keys: dict[str, Any]) -> PluginSettings:
    return PluginSettings.of(json.dumps(keys, indent=2))


def listing(*installs: tuple[str, str | None]) -> list[dict[str, Any]]:
    """`claude plugin list --json` with shipmill@shipmill at each (scope, projectPath)"""
    found: list[dict[str, Any]] = [{"id": "other@mine", "scope": "user", "version": "1.0.0"}]
    for scope, where in installs:
        entry: dict[str, Any] = {"id": "shipmill@shipmill", "scope": scope, "version": "0.80.1"}
        found.append(entry if where is None else {**entry, "projectPath": where})
    return found


def on_host(plugins: object, watched: host_rows.Watched = (), keys: dict[str, Any] | None = None) -> list[Row]:
    return host_rows.plugin_rows(Plugin.HOST, settings(keys or {}), lambda: plugins, PROJECT, watched)


@pytest.mark.parametrize(
    ("installs", "said"),
    [
        ([("user", None)], "shipmill@shipmill 0.80.1 is installed at user scope"),
        ([("local", str(PROJECT))], f"shipmill@shipmill 0.80.1 is installed at local scope for {PROJECT}"),
        ([("user", None), ("project", str(PROJECT))], f"0.80.1 is installed at project scope for {PROJECT}"),
    ],
)
def test_s033_2_host_reads_ok_naming_the_install_that_applies(
    installs: list[tuple[str, str | None]], said: str
) -> None:
    """S-033-2"""
    (row,) = on_host(listing(*installs))
    assert row.state is State.PLUGIN_OK and row.detail.endswith(said)


@pytest.mark.parametrize(
    "installs", [[], [("project", "/work/other")], [("local", f"{PROJECT}/tmp/gate")], [("managed", None)]]
)
def test_s033_2_host_reads_missing_with_the_user_scope_install(installs: list[tuple[str, str | None]]) -> None:
    """S-033-2"""
    (row,) = on_host(listing(*installs))
    assert row.state is State.PLUGIN_MISSING and row.action
    assert row.detail.endswith("&& claude plugin install shipmill@shipmill --scope user")


def test_s033_2_host_without_claude_reads_ok() -> None:
    """S-033-2"""
    assert on_host(None) == [Row(State.PLUGIN_OK, "claude isn't on PATH, installs not read")]


@pytest.mark.parametrize("plugins", [{"not": "a list"}, [{"id": "shipmill@shipmill", "scope": 1, "version": "1"}]])
def test_s033_2_a_malformed_listing_is_refused(plugins: object) -> None:
    """S-033-2"""
    with pytest.raises(ShipmillError, match="claude plugin list --json"):
        on_host(plugins)


# proves: S-033-2
def test_s039_6_installs_behind_or_shadowing_take_the_place_of_an_ok() -> None:
    """S-033-2, S-039-6, #233, #417: the user install's lag, the one a gate session loads, and the keyed ones"""
    watched = [  # #3818: the watch's rows, the version row with the fields of what its detail says
        WatchRow(
            "SHIPMILL_VERSION",
            "plugin user",
            "0.80.1; a session loads user 0.80.1 (/w/r), older than v0.81.0",
            False,
            latest="v0.81.0",
            loads=("user", "0.80.1"),
            session=Path("/w/r"),
            behind=True,
        ),
        WatchRow(
            "SHIPMILL_OUTDATED",
            "plugin user",
            "0.80.1, latest v0.81.0; claude plugin marketplace update shipmill",
            False,
        ),
        WatchRow("PLUGIN_SHADOWING", "plugin keyed", "1 project- or local-scope install of shipmill@shipmill", False),
        WatchRow("SKILL_SHADOWED", "github-pr-triage", "a link", False),
    ]
    rows = on_host(listing(("user", None)), watched)
    assert rows == [
        Row(State.PLUGIN_OUTDATED, "plugin user: 0.80.1, latest v0.81.0; claude plugin marketplace update shipmill"),
        Row(State.PLUGIN_OUTDATED, "gate: a session loads user 0.80.1 (/w/r), older than v0.81.0"),
        Row(State.PLUGIN_SHADOWING, "plugin keyed: 1 project- or local-scope install of shipmill@shipmill"),
    ]
    assert all(row.action for row in rows)
    assert host_rows.skill_rows(watched) == [Row(State.SKILL_SHADOWED, "github-pr-triage: a link")]
    current = [
        WatchRow(
            "SHIPMILL_VERSION",
            "plugin user",
            "0.81.0; a session loads user 0.81.0 (/w/r)",
            False,
            latest="v0.81.0",
            loads=("user", "0.81.0"),
            session=Path("/w/r"),
        )
    ]
    assert [row.state for row in on_host(listing(("user", None)), current)] == [State.PLUGIN_OK]
    assert [row.state for row in host_rows.skill_rows(current)] == [State.SKILLS_OK]


# proves: S-033-4
def test_s033_3_a_committed_plugin_reads_committed_under_host_and_ok_under_repo() -> None:
    """S-033-3, S-033-4; the installs are the person's own, and not read where the file decides"""

    def never() -> object:
        raise AssertionError("the installs should not be read")

    (row,) = host_rows.plugin_rows(Plugin.HOST, settings(ENABLED), never, PROJECT, ())
    assert row.state is State.PLUGIN_COMMITTED and 'or set plugin = "repo" in [agents] to keep it' in row.detail
    repo = [host_rows.plugin_rows(Plugin.REPO, settings(keys), never, PROJECT, ()) for keys in (ENABLED, {})]
    assert [row.state for (row,) in repo] == [State.PLUGIN_OK, State.PLUGIN_MISSING]


MARKET = {"source": {"source": "github", "repo": "shipmill/shipmill"}, "autoUpdate": True}
MINE = {"source": {"source": "github", "repo": "me/mine"}}


@pytest.mark.parametrize("indent", [None, 2, 4, "\t"])
@pytest.mark.parametrize("end", ["", "\n"])
def test_s033_3_taking_the_plugin_out_keeps_every_other_key_and_the_layout(indent: int | str | None, end: str) -> None:
    """S-033-3"""
    kept = {"permissions": {"allow": ["Bash(ls)"]}, "model": "opus"}
    before = {
        **kept,
        "extraKnownMarketplaces": {"shipmill": MARKET, "mine": MINE},
        "enabledPlugins": {"shipmill@shipmill": True, "other@mine": True},
    }
    after = {**kept, "extraKnownMarketplaces": {"mine": MINE}, "enabledPlugins": {"other@mine": True}}
    text = json.dumps(before, indent=indent) + end
    assert PluginSettings.of(text).without_plugin().text == json.dumps(after, indent=indent) + end


@pytest.mark.parametrize(("on", "kept"), [(True, True), (False, False)])
def test_s033_3_the_marketplace_stays_while_another_of_its_plugins_is_on(on: bool, kept: bool) -> None:
    """S-033-3"""
    plugins = {"shipmill@shipmill": True, "extra@shipmill": on}
    left = settings({"extraKnownMarketplaces": {"shipmill": MARKET}, "enabledPlugins": plugins}).without_plugin().keys
    assert left["enabledPlugins"] == {"extra@shipmill": on} and ("extraKnownMarketplaces" in left) is kept


def test_s033_3_objects_left_empty_go_and_a_file_left_with_no_key_does_too() -> None:
    """S-033-3: an empty object that was not the plugin's stays"""
    left = settings({"permissions": {}, "extraKnownMarketplaces": {"shipmill": MARKET}, **ENABLED}).without_plugin()
    assert left.text == '{\n  "permissions": {}\n}'
    assert settings({"extraKnownMarketplaces": {"shipmill": MARKET}, **ENABLED}).without_plugin().text is None


def test_s033_4_putting_the_plugin_in_keeps_the_rest_and_a_forks_marketplace() -> None:
    """S-033-4"""
    fork = {"source": {"source": "github", "repo": "me/shipmill-fork"}}
    merged = settings({"extraKnownMarketplaces": {"shipmill": fork}, "enabledPlugins": {"other@mine": True}})
    keys = merged.with_plugin().keys
    assert keys["extraKnownMarketplaces"] == {"shipmill": fork}
    assert keys["enabledPlugins"] == {"other@mine": True, "shipmill@shipmill": True}
    fresh = PluginSettings.of(None).with_plugin()
    assert fresh.text is not None and json.loads(fresh.text)["extraKnownMarketplaces"] == {"shipmill": MARKET}


@pytest.mark.parametrize("text", ["{not json", "[]", '{"enabledPlugins": []}', '{"extraKnownMarketplaces": 1}'])
def test_malformed_settings_are_refused(text: str) -> None:
    with pytest.raises(ShipmillError, match=".claude/settings.json"):
        PluginSettings.of(text)


# -- the checkout against the config ---------------------------------------------------------------

RELEASES = """jobs:
  prepare:
    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0
    with:
      lane: ${{ inputs.lane != 'policy' && inputs.lane || '' }}
      runs-on: RUNNER
  ci:
    needs: prepare
    uses: ./.github/workflows/ci.yml
    with:
      ref: ${{ needs.prepare.outputs.sha }}
  land:
    uses: shipmill/shipmill/.github/workflows/land.yml@v0
    with:
      runs-on: RUNNER
"""
DEPLOY = """on:
  workflow_dispatch:
jobs:
  ref:
    runs-on: ubuntu-latest
    steps:
      - run: echo checked
  deploy:
    needs: ref
    runs-on: LABELS
    steps:
      - run: |
          echo deploy
"""
ENVIRONMENT = '\n[environments.production]\nlane = "stable"\nworkflow = "deploy.yml"\n'


def runners(runner: str, labels: str, quiet: int = 30, name: str = "deploy.yml") -> list[Row]:
    text = POLICY.replace("quiet_minutes = 30", f"quiet_minutes = {quiet}") + ENVIRONMENT
    files = {"release.yml": RELEASES.replace("RUNNER", runner), name: DEPLOY.replace("LABELS", labels)}
    return config_rows.runner_rows(Config.of(text, REPO), files.get)


@pytest.mark.parametrize(
    ("runner", "labels"),
    [
        ("self-hosted", "self-hosted"),
        ('\'["self-hosted","linux"]\'', "self-hosted"),
        ("self-hosted", "[self-hosted, linux]"),
        ('\'["self-hosted","linux"]\'', "\n      - linux\n      - Self-Hosted  # labels ignore case"),
        ("'self-hosted' # quoted, with a comment", "'self-hosted'"),
    ],
)
def test_s015_12_a_deploy_on_shipmills_runner_is_a_warning(runner: str, labels: str) -> None:
    """S-015-12"""
    (row,) = runners(runner, labels)
    assert row.state is State.RUNNER_SHARED and not row.action
    assert row.detail.startswith("deploy.yml's job deploy runs on ")
    assert "holds it for up to 30 minutes after each push" in row.detail


def test_s015_12_a_workflow_a_lane_dispatches_is_read_too() -> None:
    """S-015-12"""
    (row,) = runners("self-hosted", "[self-hosted]", name="publish.yml")
    assert row.detail.startswith("publish.yml's job deploy runs on self-hosted, as shipmill's release jobs do")


@pytest.mark.parametrize(
    ("runner", "labels", "quiet"),
    [
        ("self-hosted", "self-hosted", 0),
        ("self-hosted", "deploy-box", 30),
        ('\'["self-hosted","build"]\'', "[self-hosted, deploy]", 30),  # overlapping only
        ("ubuntu-latest", "ubuntu-latest", 30),  # the default, written out
        ("${{ vars.RUNNER }}", "self-hosted", 30),  # only the run resolves it
        ("self-hosted", "${{ matrix.runner }}", 30),
        ("self-hosted", "\n      group: deployers\n      labels: [self-hosted]", 30),
    ],
)
def test_s015_12_no_runner_row_otherwise(runner: str, labels: str, quiet: int) -> None:
    """S-015-12"""
    assert runners(runner, labels, quiet) == []


@pytest.mark.parametrize("runner", ["[self-hosted, linux]", "\n        - self-hosted", "'[self-hosted'", "'[]'"])
def test_s015_12_a_runner_the_input_doesnt_take_is_refused(runner: str) -> None:
    """S-015-12"""
    with pytest.raises(ShipmillError, match="release.yml: job prepare"):
        runners(runner, "self-hosted")


def test_496_each_rules_line_on_unreleased_is_a_warning_and_no_file_is_changed(tmp_path: Path) -> None:
    """#496, D-42"""
    written = {
        "CLAUDE.md": "# Rules\n\n- Every PR edits Unreleased\n- Never edit unreleased tags\n",
        "CONTRIBUTING.md": "# Contributing\n\nRun the tests.\nAdd it under `## [Unreleased]`\n",
        ".github/CONTRIBUTING.md": "Unreleased first.\n",
        "README.md": "## Unreleased features\n",  # no rules file
    }
    for name, text in written.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    held = config('\n[changelog]\nstyle = "keep-a-changelog"\nfragments = "changelog.d"\n')
    rows = config_rows.changelog_rows(held, SetupTree(tmp_path).rules())
    assert [row.detail.split()[0] for row in rows] == ["CLAUDE.md:3", "CONTRIBUTING.md:4", ".github/CONTRIBUTING.md:1"]
    assert not any(row.action for row in rows)
    assert config_rows.changelog_rows(None, SetupTree(tmp_path).rules()) == []
    assert {name: (tmp_path / name).read_text(encoding="utf-8") for name in written} == written
    (tmp_path / "AGENTS.md").write_bytes(b"\xff\xfe Unreleased")
    with pytest.raises(ShipmillError, match="AGENTS.md is not UTF-8"):
        SetupTree(tmp_path).rules()


def test_496_the_skill_names_every_rules_file_the_command_reads() -> None:
    said = " ".join(SKILL.split())
    assert all(f"`{name}`" in said for name in RULES if "/" in name)
    assert "in the root's CLAUDE.md, AGENTS.md, or CONTRIBUTING.md" in said


def test_1156_a_gate_under_the_repos_tmp_is_a_warning_naming_the_move(tmp_path: Path) -> None:
    main, home = tmp_path / "web", tmp_path / "gates"
    (row,) = host_rows.gate_rows("acme/web", main, main / "tmp" / "shipmill-gate", home)
    assert row.state is State.GATE_IN_TMP and not row.action
    assert f"move acme/web's to {home}" in row.detail and "### Move the gate" in SKILL
    for folder in (None, home, main / "tmpx"):
        assert host_rows.gate_rows("acme/web", main, folder, home) == []


def test_a_warning_and_a_done_state_are_no_action() -> None:
    assert not any(Row(state, "").action for state in DONE)
    assert all(Row(state, "").action for state in set(State) - DONE)
    assert not Row(State.RUNNER_SHARED, "", warning=True).action
