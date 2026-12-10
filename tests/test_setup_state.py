"""shipmill-setup's checklist script, without gh or the network"""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "shipmill-setup" / "scripts" / "setup_state.py"
CALLER = "jobs:\n  prepare:\n    uses: shipmill/shipmill/.github/workflows/prepare.yml@v0\n"


@pytest.fixture(scope="module")
def ss() -> ModuleType:
    spec = importlib.util.spec_from_file_location("setup_state", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


def write(root: Path, path: str, text: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text, encoding="utf-8")


def bot(ss: ModuleType, root: Path) -> str:
    state: str = ss.release_row(root).state
    return state


def test_a_repo_without_a_config_needs_releases_set_up(ss: ModuleType, tmp_path: Path) -> None:
    assert bot(ss, tmp_path) == "RELEASE_MISSING"


@pytest.mark.parametrize(
    ("mode", "state"), [("release", "RELEASE_READY"), ("dry-run", "RELEASE_DRY_RUN"), ("off", "RELEASE_OFF")]
)
def test_the_config_mode_sets_the_release_state(ss: ModuleType, tmp_path: Path, mode: str, state: str) -> None:
    write(tmp_path, ".github/shipmill.toml", f'name = "demo"\nmode = "{mode}"  # comment\n')
    write(tmp_path, ".github/workflows/release.yml", CALLER)
    assert bot(ss, tmp_path) == state


def test_a_release_workflow_from_shipmills_old_path_counts(ss: ModuleType, tmp_path: Path) -> None:
    # a repo set up before shipmill moved from romamo/shipmill to the shipmill org
    write(tmp_path, ".github/shipmill.toml", 'mode = "release"\n')
    write(tmp_path, ".github/workflows/release.yml", CALLER.replace("shipmill/shipmill/", "romamo/shipmill/"))
    assert bot(ss, tmp_path) == "RELEASE_READY"


def test_a_release_workflow_from_another_tool_is_foreign(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", 'mode = "release"\n')
    write(tmp_path, ".github/workflows/release.yml", "jobs:\n  release:\n    uses: someone/else/x.yml@v1\n")
    assert bot(ss, tmp_path) == "RELEASE_FOREIGN"


def test_an_unknown_mode_fails(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", 'mode = "yolo"\n')
    write(tmp_path, ".github/workflows/release.yml", CALLER)
    with pytest.raises(SystemExit) as exc:
        ss.release_row(tmp_path)
    assert exc.value.code == 2


def test_enabling_the_plugin_keeps_other_settings(ss: ModuleType) -> None:
    settings = {
        "permissions": {"allow": ["Bash(uv run:*)"]},
        "extraKnownMarketplaces": {"mine": {"source": {"source": "github", "repo": "me/mine"}}},
        "enabledPlugins": {"other@mine": True},
    }
    assert ss.plugin_row(settings).state == "PLUGIN_MISSING"
    merged = ss.enable_plugin(settings)
    assert ss.plugin_row(merged).state == "PLUGIN_OK"
    assert merged["permissions"] == settings["permissions"]
    assert set(merged["extraKnownMarketplaces"]) == {"mine", "shipmill"}
    assert merged["enabledPlugins"] == {"other@mine": True, "shipmill@shipmill": True}
    assert settings["extraKnownMarketplaces"] == {"mine": {"source": {"source": "github", "repo": "me/mine"}}}


def test_an_existing_shipmill_marketplace_is_kept(ss: ModuleType) -> None:
    fork = {"source": {"source": "github", "repo": "me/shipmill-fork"}}
    merged = ss.enable_plugin({"extraKnownMarketplaces": {"shipmill": fork}})
    assert merged["extraKnownMarketplaces"]["shipmill"] == fork


ENABLED = {"enabledPlugins": {"shipmill@shipmill": True}}


def test_an_outdated_install_is_one_row_each_and_not_done(ss: ModuleType) -> None:
    # #233: setup called a repo with a stale install healthy while 0.32.1 was out
    found = [
        ss.Row("PLUGIN_OUTDATED", "plugin user: 0.31.1, latest v0.32.1; claude plugin marketplace update ..."),
        ss.Row("PLUGIN_SHADOWING", "plugin keyed: 1 project- or local-scope install of shipmill@shipmill ..."),
    ]
    rows = ss.plugin_rows(ENABLED, lambda: found)
    assert rows == found
    assert "PLUGIN_OUTDATED" not in ss.DONE and "PLUGIN_SHADOWING" not in ss.DONE


def test_current_installs_read_as_ok(ss: ModuleType) -> None:
    assert [r.state for r in ss.plugin_rows(ENABLED, lambda: [])] == ["PLUGIN_OK"]


@pytest.mark.parametrize("settings", [{}, {"enabledPlugins": {"shipmill@shipmill": False}}])
def test_installs_are_read_only_with_the_plugin_enabled(ss: ModuleType, settings: dict[str, object]) -> None:
    def unread() -> list[object]:
        raise AssertionError("the installs should not be read")

    assert [r.state for r in ss.plugin_rows(settings, unread)] in (["PLUGIN_MISSING"], ["PLUGIN_DISABLED"])


def test_the_stale_install_a_session_loads_adds_a_gate_row(ss: ModuleType) -> None:
    # #417: setup names the install the gate's sessions load when it lags; spec 031: no pause
    ws = ss.watch_module()
    plugins = [
        {"id": "shipmill@shipmill", "scope": "user", "version": "0.48.0"},
        {"id": "shipmill@shipmill", "scope": "local", "version": "0.25.0", "projectPath": "/w/r/tmp/shipmill-gate"},
    ]
    rows = ws.plugin_rows(plugins, None, "v0.50.0", [Path("/w/r")], [Path("/w/r/tmp/shipmill-gate")], Path("/w/r"))
    fake = type("Ws", (), {"Refused": ws.Refused, "shipmill_rows": staticmethod(lambda repo, root, *, host_wide: rows)})
    found = ss.outdated_installs("o/r", Path("/w/r"), fake)
    assert found[1] == ss.Row("PLUGIN_OUTDATED", "gate: a session loads user 0.48.0 (/w/r), older than v0.50.0")
    assert not any("starts no session" in r.detail for r in found)
    # the user install's update, the gate row, and the keyed install's one row (spec 039)
    states = ["PLUGIN_OUTDATED", "PLUGIN_OUTDATED", "PLUGIN_SHADOWING"]
    assert [r.state for r in ss.plugin_rows(ENABLED, lambda: found)] == states


def test_the_installs_are_read_through_watch_state(ss: ModuleType) -> None:
    assert ss.WATCH_STATE.is_file()
    assert callable(ss.watch_module().shipmill_rows)


def test_a_plugin_turned_off_on_purpose_is_reported_not_missing(ss: ModuleType) -> None:
    assert ss.plugin_row({"enabledPlugins": {"shipmill@shipmill": False}}).state == "PLUGIN_DISABLED"


def test_a_missing_settings_file_reads_as_empty(ss: ModuleType, tmp_path: Path) -> None:
    assert ss.load_settings(tmp_path / ".claude" / "settings.json") == {}


@pytest.mark.parametrize("text", ["{not json", "[]", json.dumps({"enabledPlugins": []})])
def test_malformed_settings_fail(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".claude/settings.json", text)
    with pytest.raises(SystemExit) as exc:
        ss.load_settings(tmp_path / ".claude" / "settings.json")
    assert exc.value.code == 2


def test_the_blocker_label_follows_the_policy(ss: ModuleType, tmp_path: Path) -> None:
    assert set(ss.wanted_labels(tmp_path)) == {"postponed", "blocked", "shipmill-hold", "text-wait", "release-blocker"}
    write(tmp_path, ".github/shipmill.toml", '[gates]\nblocker_label = "hold"\n')
    assert set(ss.wanted_labels(tmp_path)) == {"postponed", "blocked", "shipmill-hold", "text-wait", "hold"}


def test_a_local_copy_of_shipmills_workflows_counts(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", 'mode = "release"\n')
    write(tmp_path, ".github/workflows/release.yml", "jobs:\n  p:\n    uses: ./.github/workflows/prepare.yml\n")
    write(tmp_path, ".github/workflows/prepare.yml", "name: other prepare\n")
    assert bot(ss, tmp_path) == "RELEASE_FOREIGN"
    write(tmp_path, ".github/workflows/prepare.yml", "name: shipmill prepare\n")
    assert bot(ss, tmp_path) == "RELEASE_READY"


def test_a_gate_only_config_has_no_release(ss: ModuleType, tmp_path: Path) -> None:
    agents = '[agents]\nprompt = "/github-issue-triage {repo}"\napp_id = 1\nmode = "interactive"\n'
    write(tmp_path, ".github/shipmill.toml", agents)
    assert bot(ss, tmp_path) == "RELEASE_MISSING"
    assert ss.agents_row(tmp_path).state == "AGENTS_OK"


@pytest.mark.parametrize(
    "text",
    ["", 'mode = "release"\n', "[agents]\nprs = true\n", '[agents]\n[lanes]\nprompt = "x"\n'],
)
def test_agents_without_a_prompt_are_missing(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    assert ss.agents_row(tmp_path).state == "AGENTS_MISSING"


class FakeGh:
    """Records each gh call and answers the repo-setting read and the PATCH with canned output"""

    def __init__(self, read: str, patched: str = "true\n") -> None:
        self.read = read
        self.patched = patched
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        return self.patched if "PATCH" in cmd else self.read


READ = ["gh", "api", "repos/me/demo", "-q", ".delete_branch_on_merge"]
PATCH = [
    "gh",
    "api",
    "-X",
    "PATCH",
    "repos/me/demo",
    "-F",
    "delete_branch_on_merge=true",
    "-q",
    ".delete_branch_on_merge",
]


def test_branch_delete_on_counts_as_done(ss: ModuleType) -> None:
    gh = FakeGh("true\n")
    row = ss.branch_delete_row("me/demo", False, gh)
    assert row.state == "BRANCH_DELETE_ON"
    assert row.state in ss.DONE
    assert gh.calls == [READ]


def test_branch_delete_off_without_fix_is_reported_and_never_patched(ss: ModuleType) -> None:
    gh = FakeGh("false\n")
    row = ss.branch_delete_row("me/demo", False, gh)
    assert row.state == "BRANCH_DELETE_OFF"
    assert row.state not in ss.DONE
    assert gh.calls == [READ]


def test_fix_turns_branch_delete_on(ss: ModuleType) -> None:
    gh = FakeGh("false\n")
    assert ss.branch_delete_row("me/demo", True, gh).state == "BRANCH_DELETE_ON"
    assert gh.calls == [READ, PATCH]


def test_fix_leaves_branch_delete_alone_when_already_on(ss: ModuleType) -> None:
    gh = FakeGh("true\n")
    assert ss.branch_delete_row("me/demo", True, gh).state == "BRANCH_DELETE_ON"
    assert gh.calls == [READ]


@pytest.mark.parametrize(("read", "patched"), [("", "true"), ("null\n", "true"), ("false", "false")])
def test_an_unreadable_or_unchanged_setting_fails_rather_than_reading_as_off(
    ss: ModuleType, read: str, patched: str
) -> None:
    with pytest.raises(SystemExit) as exc:
        ss.branch_delete_row("me/demo", True, FakeGh(read, patched))
    assert exc.value.code == 2


def test_a_gh_api_failure_fails_loudly(ss: ModuleType) -> None:
    def broken(cmd: list[str]) -> str:
        return str(ss.run(["false"]))  # a nonzero exit, the way gh ends on a 403 or a network error

    with pytest.raises(SystemExit) as exc:
        ss.branch_delete_row("me/demo", False, broken)
    assert exc.value.code == 2


HEADLESS = '[agents]\nprompt = "/github-issue-triage {repo}"\nmode = "headless"\n'
NO_APP = (
    "no app connected: sessions write as the host's gh login, so you can't approve their PRs"
    " and GitHub won't notify you of their mentions; run shipmill-setup's step 3 (app-create)"
)
ROLE_LABELS = {"role:maintainer"}  # spec 036: wanted wherever needs-decision is
BASE_LABELS = {"postponed", "blocked", "shipmill-hold", "text-wait", "release-blocker"}  # text-wait: spec 126
BASE_DETAIL = "postponed, blocked, shipmill-hold, text-wait, and the blocker label exist"
# D-21, spec 017, spec 014's "not now", spec 038's report for another repo, spec 030's notify
# decision, spec 034's question for a missing direction, spec 068's opportunity and its accept,
# spec 070's classes of service
AGENT_LABELS = {
    "needs-decision",
    "human",
    "shipmill-upgrade-later",
    "upstream",
    "decided",
    "shipmill-direction",
    "opportunity",
    "planned",
    "expedite",
    "fixed-date",
    "rule-proposal",  # spec 077: the weekly retro's proposed rule
}


def test_s005_16_headless_wants_the_needs_decision_label(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", HEADLESS)
    wanted = ss.wanted_labels(tmp_path)
    assert set(wanted) == BASE_LABELS | AGENT_LABELS | ROLE_LABELS
    assert wanted["needs-decision"] == ("d876e3", "A shipmill session asked a question here; waits for a reply")
    row = ss.labels_row(["needs-decision"], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "needs-decision")
    assert ss.labels_row([], wanted).detail == (
        "postponed, blocked, shipmill-hold, text-wait, needs-decision, human, shipmill-upgrade-later, upstream,"
        " decided, shipmill-direction, opportunity, planned, expedite, fixed-date, and the blocker label exist"
    )


@pytest.mark.parametrize(
    "text",
    [
        '[agents]\nprompt = "x"\n',
        '[agents]\nprompt = "x"\nmode = "interactive"\n',
        '[agents]\nprompt = "x"\napp_id = 1\n',
    ],
)
def test_d21_interactive_wants_the_needs_decision_label_too(ss: ModuleType, tmp_path: Path, text: str) -> None:
    # #206, D-21: an interactive gate session posts its questions as needs-decision too
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    app = {"shipmill-permission"} if "app_id" in text else set()  # spec 060: only with app_id
    assert set(wanted) == BASE_LABELS | AGENT_LABELS | ROLE_LABELS | app
    assert ss.labels_row([], wanted).detail == (
        "postponed, blocked, shipmill-hold, text-wait, needs-decision, human, shipmill-upgrade-later, upstream,"
        " decided, shipmill-direction, opportunity, planned, expedite, fixed-date,"
        f"{' shipmill-permission,' if app else ''} and the blocker label exist"
    )


OPPORTUNITY_LABEL = ("0e8a16", "A user outcome waiting for the maintainer to accept or decline")
PLANNED_LABEL = ("1d76db", "Accepted opportunity, goes through the spec gate")


# proves: S-068-13
@pytest.mark.parametrize("text", [HEADLESS, '[agents]\nprompt = "x"\n', '[agents]\nprompt = "x"\napp_id = 1\n'])
def test_s068_13_labels_missing_names_opportunity_and_planned_with_agents(
    ss: ModuleType, tmp_path: Path, text: str
) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert wanted["opportunity"] == OPPORTUNITY_LABEL
    assert wanted["planned"] == PLANNED_LABEL
    have = (BASE_LABELS | ROLE_LABELS | AGENT_LABELS | {"shipmill-permission"}) - {"opportunity", "planned"}
    row = ss.labels_row([name for name in wanted if name not in have], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "opportunity, planned")
    gh = FakeGh("")
    ss.create_labels("me/demo", wanted, ["opportunity", "planned"], ["gh"], gh)
    assert gh.calls == [
        [
            *["gh", "label", "create", "opportunity", "-R", "me/demo", "--color", OPPORTUNITY_LABEL[0]],
            *["--description", OPPORTUNITY_LABEL[1]],
        ],
        [
            *["gh", "label", "create", "planned", "-R", "me/demo", "--color", PLANNED_LABEL[0]],
            *["--description", PLANNED_LABEL[1]],
        ],
    ]


# proves: S-068-13
@pytest.mark.parametrize("text", ["", 'mode = "release"\n', "[roadmap]\n"])
def test_s068_13_opportunity_and_planned_arent_wanted_without_agents(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert "opportunity" not in wanted
    assert "planned" not in wanted


PERMISSION_LABEL = ("d93f0b", "A permission the App's owner grants and accepts on its installation")


# proves: S-060-10
@pytest.mark.parametrize(
    "text",
    [
        '[agents]\nprompt = "x"\napp_id = 7\nmode = "headless"\n',
        "[agents]\napp_id = 7\n",
        "[agents]\n  app_id = 7  # indented\n",
    ],
)
def test_s060_10_labels_missing_names_shipmill_permission_with_app_id(
    ss: ModuleType, tmp_path: Path, text: str
) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert wanted["shipmill-permission"] == PERMISSION_LABEL
    have = BASE_LABELS | AGENT_LABELS | ROLE_LABELS
    row = ss.labels_row([name for name in wanted if name not in have], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "shipmill-permission")
    gh = FakeGh("")
    ss.create_labels("me/demo", wanted, ["shipmill-permission"], ["gh"], gh)
    assert gh.calls == [
        [
            *["gh", "label", "create", "shipmill-permission", "-R", "me/demo", "--color", "d93f0b"],
            *["--description", PERMISSION_LABEL[1]],
        ]
    ]


# proves: S-060-10
@pytest.mark.parametrize("text", ["", 'mode = "release"\n', HEADLESS, '[agents]\nprompt = "x"\n# app_id = 7\n'])
def test_s060_10_shipmill_permission_isnt_wanted_without_app_id(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert "shipmill-permission" not in wanted
    assert "shipmill-permission" not in ss.labels_row([], wanted).detail


@pytest.mark.parametrize("text", ["", 'mode = "release"\n', '[lanes.dev]\nmode = "headless"\n'])
def test_s005_16_no_agents_doesnt_want_the_label(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert set(wanted) == BASE_LABELS
    assert ss.labels_row([], wanted).detail == BASE_DETAIL
    assert ss.agents_row(tmp_path).state == "AGENTS_MISSING"


def test_s005_16_a_headless_mode_outside_agents_doesnt_count(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\napp_id = 1\n[lanes.dev]\nmode = "headless"\n')
    # the [agents] section, D-21, and its app_id's shipmill-permission (spec 060)
    assert set(ss.wanted_labels(tmp_path)) == BASE_LABELS | AGENT_LABELS | ROLE_LABELS | {"shipmill-permission"}
    assert ss.agents_row(tmp_path).state == "AGENTS_NO_MODE"  # another table's mode isn't [agents]'s


def test_s005_16_fix_creates_the_label_only_when_wanted(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeGh("")
    write(tmp_path, ".github/shipmill.toml", HEADLESS)
    ss.create_labels("me/demo", ss.wanted_labels(tmp_path), ["needs-decision"], ["gh"], gh)
    description = "A shipmill session asked a question here; waits for a reply"
    create = ["gh", "label", "create", "needs-decision", "-R", "me/demo", "--color", "d876e3"]
    assert gh.calls == [[*create, "--description", description]]

    write(tmp_path, ".github/shipmill.toml", 'mode = "release"\n')
    wanted = ss.wanted_labels(tmp_path)
    gh.calls.clear()
    ss.create_labels("me/demo", wanted, [name for name in wanted if name == "release-blocker"], ["gh"], gh)
    assert [call[3] for call in gh.calls] == ["release-blocker"]


@pytest.mark.parametrize(
    "text", [HEADLESS, '[agents]\nprompt = "x"\n', '[agents]\nprompt = "x"\napp_id = 1\n', "", 'mode = "release"\n']
)
def test_s017_21_human_is_wanted_wherever_needs_decision_is(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert ("human" in wanted) is ("needs-decision" in wanted)
    if "human" not in wanted:
        return
    description = "A person's item: its assignees do it, and a shipmill session hands it off"
    assert wanted["human"] == ("0e8a16", description)
    row = ss.labels_row(["needs-decision", "human"], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "needs-decision, human")
    gh = FakeGh("")
    ss.create_labels("me/demo", wanted, ["needs-decision", "human"], ["gh"], gh)
    assert [call[3] for call in gh.calls] == ["needs-decision", "human"]
    assert gh.calls[1] == [
        *["gh", "label", "create", "human", "-R", "me/demo", "--color", "0e8a16"],
        *["--description", description],
    ]


@pytest.mark.parametrize(
    "text", [HEADLESS, '[agents]\nprompt = "x"\n', '[agents]\nprompt = "x"\napp_id = 1\n', "", 'mode = "release"\n']
)
def test_s038_24_upstream_is_wanted_wherever_needs_decision_is(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert ("upstream" in wanted) is ("needs-decision" in wanted)
    if "upstream" not in wanted:
        return
    description = "A report for another repo: the product's coordinator or the maintainer routes it"
    assert wanted["upstream"] == ("5319e7", description)
    row = ss.labels_row(["needs-decision", "upstream"], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "needs-decision, upstream")
    gh = FakeGh("")
    ss.create_labels("me/demo", wanted, ["needs-decision", "upstream"], ["gh"], gh)
    assert gh.calls[1] == [
        *["gh", "label", "create", "upstream", "-R", "me/demo", "--color", "5319e7"],
        *["--description", description],
    ]


@pytest.mark.parametrize("text", [HEADLESS, '[agents]\nprompt = "x"\n', '[agents]\nprompt = "x"\napp_id = 1\n'])
def test_s030_20_decided_is_wanted_with_agents(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    description = "A shipmill session decided here without waiting; the maintainer may veto it"
    assert wanted["decided"] == ("bfd4f2", description)
    have = (BASE_LABELS | ROLE_LABELS | AGENT_LABELS | {"shipmill-permission"}) - {"decided"}
    row = ss.labels_row([name for name in wanted if name not in have], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "decided")
    gh = FakeGh("")
    ss.create_labels("me/demo", wanted, ["decided"], ["gh"], gh)
    assert gh.calls == [
        [*["gh", "label", "create", "decided", "-R", "me/demo", "--color", "bfd4f2"], *["--description", description]]
    ]


LAND_WINDOW = '[land.window]\ntimezone = "UTC"\nlabels = ["rollout:high"]\n'


@pytest.mark.parametrize(
    ("text", "queued"),
    [
        (LAND_WINDOW + 'queued_label = "rollout:queued"\n', "rollout:queued"),
        (LAND_WINDOW, "land-queued"),  # the default
        ('[agents]\nprompt = "x"\n\n' + LAND_WINDOW, "land-queued"),  # with [agents] too
    ],
)
def test_s056_13_labels_missing_names_the_queued_label(ss: ModuleType, tmp_path: Path, text: str, queued: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    description = "A held pull request queued for the land window; it merges once the window allows"
    assert wanted[queued] == ("fef2c0", description)
    row = ss.labels_row([name for name in wanted if name == queued], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", queued)
    assert f" {queued}, and the blocker label exist" in ss.labels_row([], wanted).detail
    gh = FakeGh("")
    ss.create_labels("me/demo", wanted, [queued], ["gh"], gh)
    assert gh.calls == [
        [*["gh", "label", "create", queued, "-R", "me/demo", "--color", "fef2c0"], "--description", description]
    ]


@pytest.mark.parametrize(
    "text", ["", 'mode = "release"\n', '[agents]\nprompt = "x"\n', '# the land window comes later\nmode = "off"\n']
)
def test_s056_13_no_queued_label_is_wanted_without_land_window(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert "land-queued" not in wanted and ss.QUEUED_STYLE not in wanted.values()


@pytest.mark.parametrize(
    ("text", "queued"),
    [
        (LAND_WINDOW + "queued_label = 'rollout:queued'  # the queue\n", "rollout:queued"),
        (LAND_WINDOW, "land-queued"),
        ('mode = "off"\n', None),
        ('[land]\n\n[gates]\nblocker_label = "x"\n', None),
    ],
)
def test_s056_13_python_310_reads_the_queued_label_from_a_plain_table(
    ss: ModuleType, tmp_path: Path, text: str, queued: str | None
) -> None:
    ws = ss.watch_module()
    write(tmp_path, ".github/shipmill.toml", text)
    assert ss.queued_label_310(text, tmp_path / ".github/shipmill.toml", ws) == queued
    assert ss.queued_label(tmp_path, ws) == queued  # tomllib's reading agrees


@pytest.mark.parametrize(
    "text",
    ['land.window.timezone = "UTC"\n', '[land]\nwindow = { timezone = "UTC" }\n', LAND_WINDOW + "queued_label = 1\n"],
)
def test_s056_13_python_310_refuses_a_section_it_cant_read(ss: ModuleType, tmp_path: Path, text: str) -> None:
    with pytest.raises(SystemExit) as exc:
        ss.queued_label_310(text, tmp_path / ".github/shipmill.toml", ss.watch_module())
    assert exc.value.code == 2


@pytest.mark.parametrize("level", ["propose", "act"])
@pytest.mark.parametrize("on_310", [False, True])
def test_s079_1_labels_missing_names_revert_once_the_key_isnt_observe(
    ss: ModuleType, tmp_path: Path, level: str, on_310: bool
) -> None:
    write(tmp_path, ".github/shipmill.toml", f'[autonomy]\nrevert = "{level}"\n')
    ws = ss.watch_module()
    reader = SimpleNamespace(tomllib=None, autonomy_string_310=ws.autonomy_string_310, Refused=ws.Refused)
    wanted = ss.wanted_labels(tmp_path, reader if on_310 else ws)
    assert wanted["revert"] == ("b60205", "Backs out merges that turned the default branch red (spec 079)")
    row = ss.labels_row(["revert"], wanted)
    assert (row.state, row.detail) == ("LABELS_MISSING", "revert")
    assert " revert, and the blocker label exist" in ss.labels_row([], wanted).detail


@pytest.mark.parametrize(
    "text", ["", '[autonomy]\nrevert = "observe"\n', '[autonomy]\nland = "act"\n', "# revert comes later\n"]
)
def test_s079_1_no_revert_label_is_wanted_under_observe(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    assert "revert" not in ss.wanted_labels(tmp_path)


def test_s079_1_a_revert_level_outside_the_three_exits_2(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", '[autonomy]\nrevert = "auto"\n')
    with pytest.raises(SystemExit) as exc:
        ss.wanted_labels(tmp_path)
    assert exc.value.code == 2


@pytest.mark.parametrize("text", ["", 'mode = "release"\n', "[decisions]\nveto_hours = 12\n"])
def test_s030_20_decided_isnt_wanted_without_agents(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    wanted = ss.wanted_labels(tmp_path)
    assert "decided" not in wanted
    assert ss.labels_row([], wanted).detail == BASE_DETAIL


# the plugin's pinned CLI (spec 031): the version in .claude-plugin/plugin.json
PINNED = json.loads((SCRIPT.parents[3] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
APP_GH = ["uvx", f"shipmill=={PINNED}", "--repo"]


def test_290_fix_creates_labels_through_shipmill_gh_with_app_id(ss: ModuleType, tmp_path: Path) -> None:
    # #290, spec 012: with [agents] app_id set, --fix's labels post as the App, not the person
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\napp_id = 7\nmode = "interactive"\n')
    write_gh = ss.gh_writer(tmp_path, ss.watch_module())
    assert write_gh == [*APP_GH, str(tmp_path.resolve()), "gh"]
    gh = FakeGh("")
    ss.create_labels("me/demo", ss.wanted_labels(tmp_path), ["needs-decision"], write_gh, gh)
    assert gh.calls[0][: len(write_gh) + 3] == [*write_gh, "label", "create", "needs-decision"]


@pytest.mark.parametrize("text", [None, 'mode = "release"\n'])
def test_290_fix_creates_labels_with_plain_gh_without_agents(ss: ModuleType, tmp_path: Path, text: str | None) -> None:
    if text is not None:
        write(tmp_path, ".github/shipmill.toml", text)
    assert ss.gh_writer(tmp_path, ss.watch_module()) == ["gh"]


# proves: S-050-7
def test_s050_7_fix_creates_labels_through_shipmill_gh_with_agents_but_no_app_id(
    ss: ModuleType, tmp_path: Path
) -> None:
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\n')
    assert ss.gh_writer(tmp_path, ss.watch_module()) == [*APP_GH, str(tmp_path.resolve()), "gh"]


def test_290_a_malformed_config_fails_rather_than_writing_as_the_person(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", "[agents\napp_id = 7\n")
    with pytest.raises(SystemExit) as exc:
        ss.gh_writer(tmp_path, ss.watch_module())
    assert exc.value.code == 2


def test_290_a_failing_shipmill_gh_stops_and_is_never_retried(ss: ModuleType, tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def app_gh(cmd: list[str]) -> str:
        calls.append(cmd)
        return str(ss.run(["false"]))  # shipmill gh exits 2: no key, App not installed

    with pytest.raises(SystemExit) as exc:
        ss.create_labels("me/demo", {"a": ("ffffff", "a"), "b": ("ffffff", "b")}, ["a", "b"], APP_GH, app_gh)
    assert exc.value.code == 2
    assert len(calls) == 1 and calls[0][0] == "uvx"


def test_s005_16_headless_without_app_id_reads_agents_no_app(ss: ModuleType, tmp_path: Path) -> None:
    # D-19 supersedes S-005-16's "leaves the exit code as AGENTS_OK would": it is an action now
    write(tmp_path, ".github/shipmill.toml", HEADLESS)
    row = ss.agents_row(tmp_path)
    assert (row.state, row.detail) == ("AGENTS_NO_APP", NO_APP)
    assert "AGENTS_NO_APP" not in ss.DONE and "AGENTS_OK" in ss.DONE
    write(tmp_path, ".github/shipmill.toml", HEADLESS + "app_id = 123   # the App\n")
    assert ss.agents_row(tmp_path).state == "AGENTS_OK"
    write(tmp_path, ".github/shipmill.toml", HEADLESS + "# app_id = 123\n")
    assert ss.agents_row(tmp_path).state == "AGENTS_NO_APP"


def test_s005_16_the_agents_mode_never_reads_as_the_release_mode(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", HEADLESS)
    assert bot(ss, tmp_path) == "RELEASE_MISSING"
    write(tmp_path, ".github/shipmill.toml", 'mode = "release"\n' + HEADLESS)
    write(tmp_path, ".github/workflows/release.yml", CALLER)
    assert bot(ss, tmp_path) == "RELEASE_READY"


@pytest.mark.parametrize("mode", ["", 'mode = "interactive"\n', 'mode = "headless"\n'])
def test_a_gate_without_an_app_is_unfinished_in_either_mode(ss: ModuleType, tmp_path: Path, mode: str) -> None:
    # #204, D-19: an interactive gate with no app_id read AGENTS_OK and went live posting as the maintainer
    agents = '[agents]\nprompt = "/github-issue-triage {repo}"\n' + mode
    write(tmp_path, ".github/shipmill.toml", agents)
    row = ss.agents_row(tmp_path)
    assert (row.state, row.detail) == ("AGENTS_NO_APP", NO_APP)
    assert row.state not in ss.DONE  # so setup_state.py exits 1 on it
    write(tmp_path, ".github/shipmill.toml", agents + "app_id = 7\n")
    assert ss.agents_row(tmp_path).state == ("AGENTS_OK" if mode else "AGENTS_NO_MODE")


PROMPT_ONLY = '[agents]\nprompt = "/github-issue-triage {repo}"\n'


def no_login() -> str:
    raise AssertionError("the host's login is read only for identity = host with a mode")


def test_1429_identity_host_skips_the_app_and_names_the_hosts_login(ss: ModuleType, tmp_path: Path) -> None:
    # #1429, D-98: the owner chose to write as their own login, so setup stops asking for an App
    write(tmp_path, ".github/shipmill.toml", PROMPT_ONLY + 'identity = "host"\nmode = "headless"\n')
    row = ss.agents_row(tmp_path, "host", lambda: "octo")
    assert row.state == "AGENTS_OK" and row.state in ss.DONE
    assert row.detail == '[agents] has a prompt and mode, and identity = "host": sessions write as octo'


def test_1429_identity_host_still_needs_a_mode(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", PROMPT_ONLY + 'identity = "host"\n')
    row = ss.agents_row(tmp_path, "host", no_login)
    assert (row.state, row.detail) == ("AGENTS_NO_MODE", NO_MODE)


@pytest.mark.parametrize("mode", ["", 'mode = "interactive"\n'])
def test_1429_identity_none_with_a_gate_prompt_reads_no_write(ss: ModuleType, tmp_path: Path, mode: str) -> None:
    # #1429, D-98: agents don't write here, so a gate's sessions stop at their first write
    write(tmp_path, ".github/shipmill.toml", PROMPT_ONLY + 'identity = "none"\n' + mode)
    row = ss.agents_row(tmp_path, "none", no_login)
    assert row.state == "AGENTS_NO_WRITE" and row.state not in ss.DONE
    assert row.detail.startswith('identity = "none": the gate\'s sessions stop at their first write')
    assert 'identity = "host"' in row.detail and "app-create" in row.detail


@pytest.mark.parametrize("identity", ["app", "none", "host"])
def test_1429_no_prompt_reads_agents_missing_whatever_the_identity(
    ss: ModuleType, tmp_path: Path, identity: str
) -> None:
    write(tmp_path, ".github/shipmill.toml", f'[agents]\nidentity = "{identity}"\n')
    assert ss.agents_row(tmp_path, identity, no_login).state == "AGENTS_MISSING"


def test_1429_identity_app_without_app_id_still_reads_no_app(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", PROMPT_ONLY + 'identity = "app"\nmode = "headless"\n')
    row = ss.agents_row(tmp_path, "app", no_login)
    assert (row.state, row.detail) == ("AGENTS_NO_APP", NO_APP)


NO_MODE = (
    'no mode in [agents]: the gate runs interactive by default, which nobody chose; set mode = "interactive"'
    ' or mode = "headless" (shipmill-setup\'s step 4)'
)


@pytest.mark.parametrize("mode", ['mode = "interactive"\n', 'mode = "headless"\n', "mode = 'headless'  # unattended\n"])
def test_a_gate_with_an_explicit_mode_is_done(ss: ModuleType, tmp_path: Path, mode: str) -> None:
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\napp_id = 7\n' + mode)
    assert ss.agents_row(tmp_path).state == "AGENTS_OK"


@pytest.mark.parametrize("extra", ["", '# mode = "headless"\n', '[operate]\nmode = "interactive"\n'])
def test_a_gate_without_a_mode_key_is_unfinished(ss: ModuleType, tmp_path: Path, extra: str) -> None:
    # #205, D-20: setup skipped the mode question and an unattended gate ran interactive
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\napp_id = 7\n' + extra)
    row = ss.agents_row(tmp_path)
    assert (row.state, row.detail) == ("AGENTS_NO_MODE", NO_MODE)
    assert row.state not in ss.DONE  # so setup_state.py exits 1 on it


def test_a_missing_app_reads_before_a_missing_mode(ss: ModuleType, tmp_path: Path) -> None:
    # one row for the section: AGENTS_NO_APP first, then AGENTS_NO_MODE once app_id is set
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\n')
    assert ss.agents_row(tmp_path).state == "AGENTS_NO_APP"


def test_shipmills_own_config_passes_its_agents_check(ss: ModuleType) -> None:
    # #205: the repo runs its own gate interactive, and says so
    assert ss.agents_row(SCRIPT.parents[3]).state == "AGENTS_OK"


def test_an_indented_app_id_counts(ss: ModuleType, tmp_path: Path) -> None:
    # TOML allows an indented key, and the gate and watch_state.py read it: the checklist must too
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\n  app_id = 1\nmode = "interactive"\n')
    assert ss.agents_row(tmp_path).state == "AGENTS_OK"


def test_an_indented_mode_counts(ss: ModuleType, tmp_path: Path) -> None:
    # TOML allows an indented key, as for app_id: the gate reads it, so the checklist must too
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "x"\napp_id = 1\n  mode = "headless"\n')
    assert ss.agents_row(tmp_path).state == "AGENTS_OK"


GATE = '[agents]\nprompt = "x"\napp_id = 1\nmode = "headless"\n'


def test_s040_13_autonomy_implicit_replaces_landing_off(ss: ModuleType, tmp_path: Path) -> None:
    # spec 040: [autonomy] land decides whether the gate lands, so no row reads [agents] prs
    write(tmp_path, ".github/shipmill.toml", GATE + "prs = false  # the gate opens PRs only\n")
    assert ss.autonomy_rows(tmp_path, ss.watch_module()) == [ss.Row("AUTONOMY_IMPLICIT", ss.IMPLICIT)]
    assert not {"LANDING_OK", "LANDING_OFF"} & {*ss.DONE, *ss.WARNINGS}
    assert "LANDING_" not in SCRIPT.read_text(encoding="utf-8")


# -- spec 040: AUTONOMY_IMPLICIT ------------------------------------------------------------


@pytest.mark.parametrize(
    "extra",
    [
        "",
        '\n[autonomy]\nrelease = "act"\nrollback = "act"\n',  # the release side only: init's [autonomy]
        '\n[autonomy]\nupgrade = "propose"\n# triage = "act"\n',  # a comment sets nothing
        '\n[lanes.stable]\ntriage = "act"\n',  # the key in another table
    ],
)
def test_s040_13_agents_without_an_agent_stage_level_is_implicit(ss: ModuleType, tmp_path: Path, extra: str) -> None:
    write(tmp_path, ".github/shipmill.toml", GATE + extra)
    rows = ss.autonomy_rows(tmp_path, ss.watch_module())
    assert rows == [ss.Row("AUTONOMY_IMPLICIT", ss.IMPLICIT)]
    assert "shipmill-setup's Autonomy step" in rows[0].detail  # its fix
    assert ss.exit_code([*(ss.Row(state, "") for state in sorted(ss.DONE)), *rows]) == 1


@pytest.mark.parametrize(
    "extra",
    [
        '\n[autonomy]\ntriage = "act"\n',
        '\n[autonomy]\nfix = "observe"\n',
        '\n[autonomy]\n  land = "propose"  # a person merges\n',
        '\n[autonomy]\nrelease = "act"\ntriage = "propose"\nfix = "act"\nland = "act"\n',
    ],
)
def test_s040_13_any_agent_stage_set_is_not_implicit(ss: ModuleType, tmp_path: Path, extra: str) -> None:
    write(tmp_path, ".github/shipmill.toml", GATE + extra)
    assert ss.autonomy_rows(tmp_path, ss.watch_module()) == []


@pytest.mark.parametrize("text", ['mode = "release"\n', '[autonomy]\nrelease = "act"\n'])
def test_s040_13_no_agents_section_is_not_implicit(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    assert ss.autonomy_rows(tmp_path, ss.watch_module()) == []


def test_s040_13_an_autonomy_that_isnt_a_table_fails(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", 'autonomy = "act"\n' + GATE)
    with pytest.raises(SystemExit) as exc:
        ss.autonomy_rows(tmp_path, ss.watch_module())
    assert exc.value.code == 2


def test_s040_13_the_310_reader_reads_the_stages_as_tomllib_does(ss: ModuleType) -> None:
    ws, where = ss.watch_module(), Path(".github/shipmill.toml")
    for text in (
        GATE,
        GATE + '\n[autonomy]\nrelease = "act"\n',
        GATE + '\n[autonomy]\n"fix" = "act"\nland = "act"\n',
        GATE + '\n[autonomy]\ntriage = "act"\n\n[autonomy.deploy]\nproduction = "propose"\n',
    ):
        table = ws.tomllib.loads(text).get("autonomy", {})
        assert ss.agent_stages_set_310(text, where, ws) == [s for s in ss.AGENT_STAGES if s in table]
    with pytest.raises(SystemExit):
        ss.agent_stages_set_310('autonomy.triage = "act"\n' + GATE, where, ws)


def test_s040_13_autonomy_implicit_runs_under_python_310(tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", GATE + '\n[autonomy]\nrelease = "act"\n')
    write(tmp_path, "set/.github/shipmill.toml", GATE + '\n[autonomy]\nland = "propose"\n')
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the skill scripts"
    code = (
        "import importlib.util, sys; from pathlib import Path\n"
        "spec = importlib.util.spec_from_file_location('setup_state', sys.argv[1])\n"
        "ss = importlib.util.module_from_spec(spec); sys.modules['setup_state'] = ss; spec.loader.exec_module(ss)\n"
        "ws = ss.watch_module(); assert ws.tomllib is None, 'tomllib on 3.10'\n"
        "root = Path(sys.argv[2])\n"
        "print([r.state for r in ss.autonomy_rows(root, ws)], ss.autonomy_rows(root / 'set', ws))\n"
    )
    command = [uv, "run", "--no-project", "--python", "3.10", "python", "-c", code, str(SCRIPT), str(tmp_path)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "['AUTONOMY_IMPLICIT'] []"


def test_s040_13_the_skill_and_the_docstring_name_the_row(ss: ModuleType) -> None:
    skill = (SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8")
    assert "`AUTONOMY_IMPLICIT`" in skill
    assert "AUTONOMY_IMPLICIT" in (ss.__doc__ or "")


ROOT = SCRIPT.parents[3]
SKILLS = ["github-issue-resolve", "github-issue-triage", "github-pr-triage", "github-ship-watch", "product-intake"]


@pytest.mark.parametrize(
    ("prompt", "found"),
    [
        ("/github-issue-triage {repo} triage; then /github-pr-triage", ["github-issue-triage", "github-pr-triage"]),
        ("/github-ship-watch {repo}. Then /github-ship-watch again", ["github-ship-watch"]),
        ("/shipmill:github-issue-triage {repo} merge when green", []),
        ("run skills/github-issue-triage/scripts/triage_state.py, see /github-issue-triage/x", []),
        ("/github-issue-triager {repo} or /my-skill or github-issue-triage", []),
        ("/other:github-issue-triage {repo}", []),
    ],
)
def test_a_prompt_calls_a_shipmill_skill_only_by_its_slash_name(ss: ModuleType, prompt: str, found: list[str]) -> None:
    assert ss.unprefixed(prompt, SKILLS) == found


@pytest.mark.parametrize("quote", ['"', "'"])
def test_an_unprefixed_prompt_is_unfinished_with_the_prefixed_fix(ss: ModuleType, tmp_path: Path, quote: str) -> None:
    # #236: every gate prompt named /github-issue-triage, so a link in ~/.claude/skills ran in place of the plugin
    prompt = f"{quote}/github-issue-triage {{repo}} triage the new issues; merge when green{quote}"
    write(tmp_path, ".github/shipmill.toml", f"[agents]\nprompt = {prompt}\napp_id = 1\nmode = 'headless'\n")
    (row,) = ss.prompt_rows(tmp_path, ss.watch_module())
    assert (row.state, row.detail) == (
        "AGENTS_UNPREFIXED",
        "[agents] prompt calls /github-issue-triage: a skill of that name in ~/.claude/skills or ~/.agents/skills"
        " runs in place of the plugin's; write /shipmill:github-issue-triage",
    )
    assert row.state not in ss.DONE  # so setup_state.py exits 1 on it
    assert ss.agents_row(tmp_path).state == "AGENTS_OK"  # its own row, beside the section's


@pytest.mark.parametrize(
    "text", ["", 'mode = "release"\n', "[agents]\nprs = true\n", '[agents]\nprompt = "/shipmill:github-pr-triage"\n']
)
def test_no_unprefixed_row_without_a_bare_call(ss: ModuleType, tmp_path: Path, text: str) -> None:
    write(tmp_path, ".github/shipmill.toml", text)
    assert ss.prompt_rows(tmp_path, ss.watch_module()) == []


def test_a_malformed_config_fails_the_prompt_check(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", '[agents]\nprompt = "unclosed\n')
    with pytest.raises(SystemExit) as exc:
        ss.prompt_rows(tmp_path, ss.watch_module())
    assert exc.value.code == 2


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
        "src/shipmill/init.py",
    ],
)
def test_every_prompt_shipmill_writes_or_recommends_names_the_plugins_skills(ss: ModuleType, path: str) -> None:
    # #236: the prompts in shipmill's config, setup, and docs call /shipmill:<skill>
    text = (ROOT / path).read_text(encoding="utf-8")
    assert ss.unprefixed(text, ss.watch_module().skill_names()) == []


def test_shipmills_own_prompt_is_prefixed(ss: ModuleType) -> None:
    assert ss.prompt_rows(ROOT, ss.watch_module()) == []


def test_a_shadowing_link_in_the_home_folder_is_unfinished(ss: ModuleType, tmp_path: Path) -> None:
    # #236: the checklist names each link with its fix, and never touches the real home folder
    home, checkout = tmp_path / "home", tmp_path / "work" / "github-issue-triage"
    checkout.mkdir(parents=True)
    (checkout / "SKILL.md").write_text("---\nname: github-issue-triage\n---\n", encoding="utf-8")
    (home / ".claude" / "skills").mkdir(parents=True)
    link = home / ".claude" / "skills" / "github-issue-triage"
    link.symlink_to(checkout)
    (row,) = ss.skill_rows(home, ss.watch_module())
    assert row.state == "SKILL_SHADOWED"
    assert row.detail.startswith(f"github-issue-triage: {link} is a link to {checkout.resolve()}: ")
    assert row.detail.endswith(f"remove it (rm {link}) or call the skill as /shipmill:github-issue-triage")
    assert row.state not in ss.DONE
    assert link.is_symlink()  # reported, never removed


def test_a_home_folder_without_shadowing_skills_is_done(ss: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".agents" / "skills" / "unrelated").mkdir(parents=True)
    (row,) = ss.skill_rows(tmp_path, ss.watch_module())
    assert row.state == "SKILLS_OK"
    assert row.state in ss.DONE


# -- spec 015: RUNNER_SHARED ----------------------------------------------------------------

RUNNER_CALLER = """name: Release
on:
  push:
    branches: [main]
jobs:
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
    needs: [prepare, ci]
    uses: shipmill/shipmill/.github/workflows/land.yml@v0
    with:
      sha: ${{ needs.prepare.outputs.sha }}
      runs-on: RUNNER
"""
RUNNER_CONFIG = """name = "demo"
mode = "release"

[lanes.stable]
QUIET
dispatch = [
  "publish.yml",  # PyPI
]

[environments.production]
lane = "stable"
workflow = "deploy.yml"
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
    environment: ${{ inputs.environment }}
    steps:
      - run: |
          echo deploy
"""


def runner_repo(root: Path, runner: str | None, labels: str, quiet: str = "quiet_minutes = 30") -> Path:
    caller = RUNNER_CALLER.replace("RUNNER", runner) if runner else CALLER
    write(root, ".github/workflows/release.yml", caller)
    write(root, ".github/shipmill.toml", RUNNER_CONFIG.replace("QUIET", quiet))
    write(root, ".github/workflows/deploy.yml", DEPLOY.replace("LABELS", labels))
    return root


@pytest.mark.parametrize(
    ("runner", "labels"),
    [
        ("self-hosted", "self-hosted"),  # the same set
        ('\'["self-hosted","linux"]\'', "self-hosted"),  # the deploy's set is a subset
        ("self-hosted", "[self-hosted, linux]"),  # a superset, as an inline list
        ('\'["self-hosted","linux"]\'', "\n      - linux\n      - Self-Hosted  # labels ignore case"),
        ("'self-hosted' # quoted, with a comment", "'self-hosted'"),
    ],
)
def test_s015_12_a_deploy_on_shipmills_runner_reads_runner_shared(
    ss: ModuleType, tmp_path: Path, runner: str, labels: str
) -> None:
    runner_repo(tmp_path, runner, labels)
    (row,) = ss.runner_rows(tmp_path, ss.watch_module())
    assert row.state == "RUNNER_SHARED"
    assert row.detail.startswith("deploy.yml's job deploy runs on ")
    assert "the settle wait holds it for up to 30 minutes after each push" in row.detail
    assert "give shipmill a runner of its own (another label or instance), or drop quiet_minutes" in row.detail


def test_s015_12_a_dispatch_workflow_on_shipmills_runner_is_named(ss: ModuleType, tmp_path: Path) -> None:
    runner_repo(tmp_path, "self-hosted", "deploy-box")
    write(tmp_path, ".github/workflows/publish.yml", DEPLOY.replace("LABELS", "[self-hosted]"))
    (row,) = ss.runner_rows(tmp_path, ss.watch_module())
    assert row.detail.startswith("publish.yml's job deploy runs on self-hosted, as shipmill's release jobs do")


@pytest.mark.parametrize(
    ("runner", "labels", "quiet"),
    [
        ("self-hosted", "self-hosted", ""),  # quiet_minutes unset
        ("self-hosted", "self-hosted", "quiet_minutes = 0"),
        ("self-hosted", "deploy-box", "quiet_minutes = 30"),  # disjoint labels
        ('\'["self-hosted","build"]\'', "[self-hosted, deploy]", "quiet_minutes = 30"),  # overlapping only
        (None, "ubuntu-latest", "quiet_minutes = 30"),  # no runs-on in release.yml
        ("ubuntu-latest", "ubuntu-latest", "quiet_minutes = 30"),  # the default, written out
        ("${{ vars.RUNNER }}", "self-hosted", "quiet_minutes = 30"),  # only the run resolves it
        ("self-hosted", "${{ matrix.runner }}", "quiet_minutes = 30"),  # an expression isn't compared
        ("self-hosted", "\n      group: deployers\n      labels: [self-hosted]", "quiet_minutes = 30"),  # a group
    ],
)
def test_s015_12_no_runner_shared_row_otherwise(
    ss: ModuleType, tmp_path: Path, runner: str | None, labels: str, quiet: str
) -> None:
    runner_repo(tmp_path, runner, labels, quiet)
    assert ss.runner_rows(tmp_path, ss.watch_module()) == []


def test_s015_12_a_yaml_list_passed_to_the_string_input_fails(ss: ModuleType, tmp_path: Path) -> None:
    runner_repo(tmp_path, "[self-hosted, linux]", "self-hosted")
    with pytest.raises(SystemExit) as exc:
        ss.runner_rows(tmp_path, ss.watch_module())
    assert exc.value.code == 2


def test_s015_12_runner_shared_is_a_warning_not_a_done_state(ss: ModuleType) -> None:
    done = [ss.Row(state, "") for state in sorted(ss.DONE)]
    assert ss.exit_code([*done, ss.Row("RUNNER_SHARED", "deploy.yml")]) == 0
    assert "RUNNER_SHARED" not in ss.DONE
    assert ss.exit_code([*done, ss.Row("AUTONOMY_IMPLICIT", "")]) == 1


def test_s015_12_the_310_reader_reads_lanes_and_environments_as_tomllib_does(ss: ModuleType) -> None:
    ws, where = ss.watch_module(), Path(".github/shipmill.toml")
    text = RUNNER_CONFIG.replace("QUIET", "quiet_minutes = 30") + '\n[lanes.dev]\ndispatch = ["dev.yml"]\n'
    want = (30, ["publish.yml", "dev.yml", "deploy.yml"])
    assert ss.lane_runner_config(ws.tomllib.loads(text), where) == want
    assert ss.lane_runner_config_310(text, where, ws) == want
    with pytest.raises(SystemExit):
        ss.lane_runner_config_310("[lanes]\nstable = { quiet_minutes = 30 }\n", where, ws)


def test_s015_12_runner_shared_runs_under_python_310(tmp_path: Path) -> None:
    runner_repo(tmp_path, '\'["self-hosted","linux"]\'', "[self-hosted]")
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the skill scripts"
    code = (
        "import importlib.util, sys; from pathlib import Path\n"
        "spec = importlib.util.spec_from_file_location('setup_state', sys.argv[1])\n"
        "ss = importlib.util.module_from_spec(spec); sys.modules['setup_state'] = ss; spec.loader.exec_module(ss)\n"
        "ws = ss.watch_module(); assert ws.tomllib is None, 'tomllib on 3.10'\n"
        "print(sys.version_info[:2], [r.state for r in ss.runner_rows(Path(sys.argv[2]), ws)])\n"
    )
    command = [uv, "run", "--no-project", "--python", "3.10", "python", "-c", code, str(SCRIPT), str(tmp_path)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "(3, 10) ['RUNNER_SHARED']"


# -- #496, D-42: CHANGELOG_RULES ------------------------------------------------------------

FRAGMENTS_CONFIG = 'name = "demo"\nmode = "release"\n\n[changelog]\nfragments = "changelog.d"\n'
CONTRIBUTING = "# Contributing\n\nRun the tests.\nAdd your entry under `## [Unreleased]` in CHANGELOG.md.\n"


def rules_repo(root: Path, config: str = FRAGMENTS_CONFIG) -> Path:
    write(root, ".github/shipmill.toml", config)
    write(root, "CONTRIBUTING.md", CONTRIBUTING)
    write(root, "CLAUDE.md", "# Rules\n\n- Every PR edits Unreleased\n- Never edit unreleased tags\n")
    write(root, ".github/CONTRIBUTING.md", "Unreleased first.\n")
    write(root, "README.md", "## Unreleased features\n")  # not a contributor rules file
    return root


def test_496_fragments_on_reports_each_unreleased_line_as_file_and_line(ss: ModuleType, tmp_path: Path) -> None:
    rows = ss.changelog_rule_rows(rules_repo(tmp_path), ss.watch_module())
    assert [row.state for row in rows] == ["CHANGELOG_RULES"] * 3
    where = ["CLAUDE.md:3", "CONTRIBUTING.md:4", ".github/CONTRIBUTING.md:1"]
    assert [row.detail.split(" ", 1)[0] for row in rows] == where
    assert rows[1].detail == (
        "CONTRIBUTING.md:4 mentions Unreleased: with fragments on, each pull request adds"
        " changelog.d/<issue>-<slug>.md and leaves CHANGELOG.md alone; the change is yours (D-42)"
    )


@pytest.mark.parametrize(
    "config",
    [
        'name = "demo"\nmode = "release"\n',  # fragments off (init --no-fragments)
        'name = "demo"\n\n[changelog]\nstyle = "keep-a-changelog"\n',
        'name = "demo"\n\n[agents]\nfragments = "changelog.d"\n',  # the key in another table
    ],
)
def test_496_no_row_without_fragments(ss: ModuleType, tmp_path: Path, config: str) -> None:
    assert ss.changelog_rule_rows(rules_repo(tmp_path, config), ss.watch_module()) == []


def test_496_no_row_without_a_config(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, "CONTRIBUTING.md", CONTRIBUTING)
    assert ss.changelog_rule_rows(tmp_path, ss.watch_module()) == []


def test_496_the_rules_files_are_read_never_written(ss: ModuleType, tmp_path: Path) -> None:
    rules_repo(tmp_path)
    before = {path: path.read_bytes() for path in tmp_path.rglob("*.md")}
    ss.changelog_rule_rows(tmp_path, ss.watch_module())
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.md")} == before
    doc = ss.__doc__ or ""
    assert "CHANGELOG_RULES" in doc and "--fix leaves them" in doc


def test_496_the_skill_names_every_rules_file_the_script_reads(ss: ModuleType) -> None:
    skill = " ".join((SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8").split())
    paths = [name for name in ss.RULES_FILES if "/" in name]
    assert paths == [".github/CONTRIBUTING.md", "docs/CONTRIBUTING.md"]
    assert all(f"`{name}`" in skill for name in paths)
    assert "in the root's CLAUDE.md, AGENTS.md, or CONTRIBUTING.md" in skill


def test_496_changelog_rules_is_a_warning_not_a_done_state(ss: ModuleType) -> None:
    done = [ss.Row(state, "") for state in sorted(ss.DONE)]
    assert ss.exit_code([*done, ss.Row("CHANGELOG_RULES", "CONTRIBUTING.md:4")]) == 0
    assert "CHANGELOG_RULES" not in ss.DONE


def test_496_a_rules_file_that_isnt_utf8_fails(ss: ModuleType, tmp_path: Path) -> None:
    write(tmp_path, ".github/shipmill.toml", FRAGMENTS_CONFIG)
    (tmp_path / "AGENTS.md").write_bytes(b"\xff\xfe Unreleased")
    with pytest.raises(SystemExit) as exc:
        ss.changelog_rule_rows(tmp_path, ss.watch_module())
    assert exc.value.code == 2


def test_496_changelog_rules_runs_under_python_310(tmp_path: Path) -> None:
    rules_repo(tmp_path)
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the skill scripts"
    code = (
        "import importlib.util, sys; from pathlib import Path\n"
        "spec = importlib.util.spec_from_file_location('setup_state', sys.argv[1])\n"
        "ss = importlib.util.module_from_spec(spec); sys.modules['setup_state'] = ss; spec.loader.exec_module(ss)\n"
        "print(sys.version_info[:2], [r.detail.split(' ')[0] for r in ss.changelog_rule_rows(Path(sys.argv[2]),"
        " ss.watch_module())])\n"
    )
    command = [uv, "run", "--no-project", "--python", "3.10", "python", "-c", code, str(SCRIPT), str(tmp_path)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "(3, 10) ['CLAUDE.md:3', 'CONTRIBUTING.md:4', '.github/CONTRIBUTING.md:1']"


# -- product (spec 043) ----------------------------------------------------------------------

APP = GATE.replace("app_id = 1", "app_id = 42")
OTHER_APP = GATE.replace("app_id = 1", "app_id = 7")
LISTING_CMD = "--paginate"
WRITES = {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input"}


class FakeOwner:
    """gh for the sibling reads: the login (None: an App's installation token, which `gh api
    user` refuses with a 403), the owner's type, its listing as `<archived> <owner/name>`
    lines, and each repo's config (None for a 404, absent for a failure)"""

    def __init__(
        self,
        configs: dict[str, str | None],
        archived: tuple[str, ...] = (),
        login: str | None = "me",
        kind: str = "User",
    ) -> None:
        self.configs, self.archived, self.login, self.kind = configs, archived, login, kind
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> str | None:
        self.calls.append(cmd)
        if cmd[:3] == ["gh", "api", "user"]:
            if self.login is None:
                raise SystemExit(2)  # gh_get's end of "Resource not accessible by integration (HTTP 403)"
            return self.login + "\n"
        if cmd[2].startswith("users/"):
            return self.kind + "\n"
        if LISTING_CMD in cmd:
            names = ["me/demo", *self.configs, *self.archived]
            return "".join(f"{str(name in self.archived).lower()} {name}\n" for name in names)
        name = cmd[-1].removeprefix("repos/").removesuffix("/contents/.github/shipmill.toml")
        if name not in self.configs:
            raise SystemExit(2)  # gh_get's end of a 403 or a network error
        return self.configs[name]

    def reads(self) -> list[str]:
        return [c[-1].removeprefix("repos/").split("/contents/")[0] for c in self.calls if "/contents/" in c[-1]]


def product_repo(root: Path, config: str = APP) -> Path:
    write(root, ".github/shipmill.toml", config)
    return root


def test_s043_3_siblings_are_the_owners_repos_with_the_same_app_id(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner(
        {"me/api": APP, "me/Web": APP, "me/other": OTHER_APP, "me/bare": None, "me/plain": 'mode = "release"\n'},
        archived=("me/old",),
    )
    rows = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert [r.state for r in rows] == ["PRODUCT_SIBLINGS"]
    assert rows[0].detail.startswith("me/api, me/Web set app_id 42 too")
    for left_out in ("me/other", "me/bare", "me/plain", "me/old", "me/demo"):
        assert left_out not in rows[0].detail
    assert "me/old" not in gh.reads() and "me/demo" not in gh.reads()  # archived and this repo aren't read
    assert ss.exit_code([*(ss.Row(s, "") for s in sorted(ss.DONE)), *rows]) == 1


def test_s043_3_the_listing_follows_the_owner(ss: ModuleType, tmp_path: Path) -> None:
    mine = FakeOwner({"me/api": APP})
    ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), mine)
    assert mine.calls[0][:3] == ["gh", "api", "users/me"]
    assert mine.calls[2][:4] == ["gh", "api", "--paginate", "user/repos?affiliation=owner&per_page=100"]
    other = FakeOwner({"me/api": APP}, login="someone")
    ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), other)
    assert other.calls[2][:4] == ["gh", "api", "--paginate", "users/me/repos?per_page=100"]
    org = FakeOwner({"me/api": APP}, login="someone", kind="Organization")
    ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), org)
    assert org.calls[0][:3] == ["gh", "api", "users/me"]
    assert org.calls[1][:4] == ["gh", "api", "--paginate", "orgs/me/repos?per_page=100"]


def test_s043_3_an_org_owner_is_listed_under_an_installation_token(ss: ModuleType, tmp_path: Path) -> None:
    # a gate session's gh runs on the App's installation token, which `gh api user` refuses
    # (403): an organization's listing needs no login, so the row reads as on the host's login
    gh = FakeOwner({"me/api": APP}, login=None, kind="Organization")
    (row,) = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert row.state == "PRODUCT_SIBLINGS"
    assert ["gh", "api", "user", "--jq", ".login"] not in gh.calls


@pytest.mark.parametrize("listed", ["me/demo", "ME/Demo"])
def test_s043_4_a_sibling_listing_this_repo_reads_product_listed(ss: ModuleType, tmp_path: Path, listed: str) -> None:
    home = APP + f'\n[product]\nrepos = ["{listed}", "me/web"]\n'
    gh = FakeOwner({"me/api": APP, "me/product": home})
    rows = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert [r.state for r in rows] == ["PRODUCT_LISTED"]  # before PRODUCT_SIBLINGS, though me/api is one
    assert 'write [product] home = "me/product"' in rows[0].detail
    assert ss.exit_code([rows[0]]) == 1


def test_s043_4_two_homes_listing_it_are_both_named(ss: ModuleType, tmp_path: Path) -> None:
    home = APP + '\n[product]\nrepos = ["me/demo"]\n'
    gh = FakeOwner({"me/a": home, "me/b": home})
    (row,) = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert row.state == "PRODUCT_LISTED"
    assert 'home = "me/a" or home = "me/b"' in row.detail and "picks one" in row.detail


def test_s043_4_a_home_of_another_app_isnt_a_sibling(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner({"me/product": OTHER_APP + '\n[product]\nrepos = ["me/demo"]\n'})
    (row,) = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert row.state == "PRODUCT_OK"


@pytest.mark.parametrize(
    "product",
    ["[product]\nstandalone = true\n", '[product]\nhome = "me/product"\n', '[product]\nrepos = ["me/api"]\n'],
)
def test_s043_5_any_product_table_reads_ok_with_no_sibling_read(ss: ModuleType, tmp_path: Path, product: str) -> None:
    gh = FakeOwner({"me/api": APP})
    rows = ss.product_rows("me/demo", product_repo(tmp_path, APP + "\n" + product), ss.watch_module(), gh)
    assert [r.state for r in rows] == ["PRODUCT_OK"]
    assert "PRODUCT_OK" in ss.DONE
    assert gh.calls == []


@pytest.mark.parametrize("config", [None, '[agents]\nprompt = "x"\nmode = "headless"\n', 'mode = "release"\n'])
def test_s043_5_no_app_id_reads_ok_with_no_sibling_read(ss: ModuleType, tmp_path: Path, config: str | None) -> None:
    if config is not None:
        product_repo(tmp_path, config)
    gh = FakeOwner({"me/api": APP})
    assert [r.state for r in ss.product_rows("me/demo", tmp_path, ss.watch_module(), gh)] == ["PRODUCT_OK"]
    assert gh.calls == []


def test_s043_5_no_sibling_found_reads_ok(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner({"me/other": OTHER_APP, "me/bare": None})
    (row,) = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert row == ss.Row("PRODUCT_OK", "no other repo of me sets app_id 42")


def test_s043_6_a_sibling_read_failing_other_than_404_exits_2(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner({"me/api": APP, "me/bare": None})

    def failing(cmd: list[str]) -> str | None:
        if "repos/me/api/contents/.github/shipmill.toml" in cmd:
            raise SystemExit(2)  # gh_get's end of a 403 or a network error
        return gh(cmd)

    with pytest.raises(SystemExit) as exc:
        ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), failing)
    assert exc.value.code == 2


def test_s043_6_gh_get_reads_a_404_as_none_and_fails_on_anything_else(ss: ModuleType) -> None:
    def gh(stderr: str, code: int) -> list[str]:
        return [sys.executable, "-c", f"import sys; sys.stderr.write({stderr!r}); sys.exit({code})"]

    assert ss.gh_get(gh("", 0)) == ""
    assert ss.gh_get(gh("gh: Not Found (HTTP 404)", 1)) is None
    for stderr in ("gh: Forbidden (HTTP 403)", "error connecting to api.github.com"):
        with pytest.raises(SystemExit) as exc:
            ss.gh_get(gh(stderr, 1))
        assert exc.value.code == 2


def test_s043_6_a_failed_sibling_read_names_the_repo(ss: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    script = "import sys; sys.stderr.write('gh: Forbidden (HTTP 403)'); sys.exit(1)"
    cmd = [sys.executable, "-c", script, "-H", ss.RAW, "repos/me/api/contents/.github/shipmill.toml"]
    with pytest.raises(SystemExit):
        ss.gh_get(cmd)
    assert "repos/me/api/contents/.github/shipmill.toml" in capsys.readouterr().err


def test_s043_6_a_sibling_config_it_cant_parse_is_named_and_skipped(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner({"me/api": APP, "me/broken": "[agents\napp_id = 42\n", "me/bad": APP + "\n[product]\nrepos = []\n"})
    (row,) = ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert row.state == "PRODUCT_SIBLINGS"
    assert row.detail.startswith("me/api sets app_id 42 too")
    assert "skipped, its config can't be read: me/bad:.github/shipmill.toml" in row.detail
    assert "skipped, its config can't be read: me/broken:.github/shipmill.toml" in row.detail


def test_s043_6_the_product_rows_only_read(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner({"me/api": APP, "me/product": APP + '\n[product]\nrepos = ["me/demo"]\n', "me/bare": None})
    ss.product_rows("me/demo", product_repo(tmp_path), ss.watch_module(), gh)
    assert gh.calls and all(not WRITES & set(cmd) for cmd in gh.calls)
    assert "fix" not in ss.product_rows.__code__.co_varnames  # --fix never reaches the Product row
    main = SCRIPT.read_text(encoding="utf-8")
    assert "*product_rows(args.repo, repo_dir, ws)," in main


def test_s043_6_a_malformed_own_product_table_exits_2(ss: ModuleType, tmp_path: Path) -> None:
    gh = FakeOwner({"me/api": APP})
    with pytest.raises(SystemExit) as exc:
        ss.product_rows(
            "me/demo", product_repo(tmp_path, APP + "\n[product]\nstandalone = false\n"), ss.watch_module(), gh
        )
    assert exc.value.code == 2
    assert gh.calls == []


def test_s043_3_the_product_rows_run_under_python_310(tmp_path: Path) -> None:
    product_repo(tmp_path)
    write(tmp_path, "set/.github/shipmill.toml", APP + "\n[product]\nstandalone = true\n")
    configs = {"me/api": APP, "me/product": APP + '\n[product]\nrepos = ["me/demo"]\n', "me/bare": None}
    uv = shutil.which("uv")
    assert uv is not None, "uv runs the skill scripts"
    code = (
        "import importlib.util, json, sys; from pathlib import Path\n"
        "spec = importlib.util.spec_from_file_location('setup_state', sys.argv[1])\n"
        "ss = importlib.util.module_from_spec(spec); sys.modules['setup_state'] = ss; spec.loader.exec_module(ss)\n"
        "ws = ss.watch_module(); assert ws.tomllib is None, 'tomllib on 3.10'\n"
        "configs = json.loads(sys.argv[3])\n"
        "def gh(cmd):\n"
        "    if cmd[:3] == ['gh', 'api', 'user']: return 'me'\n"
        "    if cmd[:3] == ['gh', 'api', 'users/me']: return 'User'\n"
        "    if '--paginate' in cmd: return ''.join(f'false {n}\\n' for n in configs)\n"
        "    return configs[cmd[-1].removeprefix('repos/').split('/contents/')[0]]\n"
        "root = Path(sys.argv[2])\n"
        "print([r.state for r in ss.product_rows('me/demo', root, ws, gh)],"
        " [r.state for r in ss.product_rows('me/demo', root / 'set', ws, gh)])\n"
    )
    command = [uv, "run", "--no-project", "--python", "3.10", "python", "-c", code, str(SCRIPT), str(tmp_path)]
    done = subprocess.run([*command, json.dumps(configs)], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "['PRODUCT_LISTED'] ['PRODUCT_OK']"


def test_s043_3_the_skill_and_the_docstring_name_the_rows(ss: ModuleType) -> None:
    skill = (SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8")
    for state in ("PRODUCT_LISTED", "PRODUCT_SIBLINGS", "PRODUCT_OK"):
        assert f"`{state}`" in skill
        assert state in (ss.__doc__ or "")


# -- #1156: GATE_IN_TMP --------------------------------------------------------------------


def test_1156_a_gate_job_under_the_repos_tmp_is_a_warning_naming_the_move(ss: ModuleType, tmp_path: Path) -> None:
    main, home = tmp_path / "web", tmp_path / "home"
    ws = ss.watch_module()
    job = {"WorkingDirectory": str(main / "tmp" / "shipmill-gate")}
    rows = ss.gate_rows("acme/web", main, home, job, ws)
    assert [row.state for row in rows] == ["GATE_IN_TMP"]
    assert rows[0].detail == (
        f"the gate's checkout {main / 'tmp' / 'shipmill-gate'} is under the repo's tmp/, which a cleanup of tmp/"
        " deletes, and launchd then fails every tick (#1155); move it to"
        f" {home / '.local/share/shipmill/gates/acme/web'} with shipmill-setup's Move the gate step"
    )
    done = [ss.Row(state, "") for state in sorted(ss.DONE)]
    assert ss.exit_code([*done, *rows]) == 0  # a warning: an old gate keeps working (D-63)
    skill = (SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8")
    assert "`GATE_IN_TMP`" in skill and "### Move the gate" in skill and "GATE_IN_TMP" in (ss.__doc__ or "")


def test_1156_no_gate_row_outside_the_repos_tmp_or_without_a_job(ss: ModuleType, tmp_path: Path) -> None:
    main, home = tmp_path / "web", tmp_path / "home"
    ws = ss.watch_module()
    outside = {"WorkingDirectory": str(ws.gate_home("acme/web", home))}
    assert ss.gate_rows("acme/web", main, home, outside, ws) == []
    assert ss.gate_rows("acme/web", main, home, {"WorkingDirectory": str(main / "tmpx")}, ws) == []
    assert ss.gate_rows("acme/web", main, home, None, ws) == []
    with pytest.raises(SystemExit) as exc:
        ss.gate_rows("acme/web", main, home, {"Label": "x"}, ws)
    assert exc.value.code == 2
