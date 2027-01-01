"""#3818, step 1, the rest after #3870 and #3881: the AGENT_SESSION, RUNS_ACTIVE and SHIPMILL_VERSION rows carry
what their detail says as fields, so status, its host checks and doctor take the fields and never the detail:
whose session it is and what it does, an active run's link, and shipmill's latest release, the plugin's installs
without their folders, the versions they name and the install a session loads. Each producer builds the detail
from the same values, so what prints is unchanged"""

import datetime as dt
import json
import re
from pathlib import Path

import pytest

from shipmill.domain.gate.status_report import LiveRun, RunKind
from shipmill.domain.gate.watch_host import session_rows
from shipmill.domain.gate.watch_operate import ActiveRun, active_rows
from shipmill.domain.gate.watch_plugin import plugin_rows
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.ops.host_checks import gate_sessions, session_values, shipmill_check
from shipmill.ops.status_report import report
from shipmill.policy.requires import Requires

from .doctoring import plugin_checks
from .test_status_picture import facts

NOW = dt.datetime(2026, 10, 7, 12, 0, tzinfo=dt.UTC)
REPO = Path("/work/r")
GATE = REPO / "tmp" / "shipmill-gate"


def started(minutes_ago: int) -> int:
    return int((NOW - dt.timedelta(minutes=minutes_ago)).timestamp() * 1000)


def test_3818_a_session_row_carries_whose_it_is_and_what_it_does() -> None:
    sessions = [
        {
            "name": "shipmill o/r 1",
            "cwd": "/x",
            "startedAt": started(2),
            "status": "busy",
            "state": "blocked",
            "id": "a",
        },
        {"name": "mine", "cwd": "/work/r", "startedAt": started(3), "status": "busy", "kind": "interactive", "pid": 2},
    ]
    gate, mine = session_rows(json.dumps(sessions), "o/r", REPO, NOW)
    assert (gate.detail, gate.who, gate.doing) == (
        "gate busy/blocked, started 2 min ago: shipmill o/r 1",
        "gate",
        "busy/blocked",
    )
    assert (mine.detail, mine.who, mine.doing) == ("interactive busy, started 3 min ago: mine", "interactive", "busy")
    assert gate_sessions([gate, mine]) == [gate]
    assert session_values([gate, mine], None, NOW) == ["1: gate busy/blocked (a)"]


def test_3818_the_gates_sessions_are_read_by_their_holder_never_the_details_words() -> None:
    worded = WatchRow("AGENT_SESSION", "s1", "a detail in another form", False, who="gate", doing="busy")
    other = WatchRow("AGENT_SESSION", "s2", "gate busy, but not the gate's", False, who="interactive", doing="busy")
    assert [run.title for run in report(facts(worded, other)).running] == ["gate session s1"]


def test_3818_an_active_run_carries_its_link_and_status_lists_it_whatever_its_branch_says() -> None:
    url = "https://github.com/acme/web/actions/runs/9"
    run = ActiveRun("CI", "in_progress", "push", "fix; a, b", NOW - dt.timedelta(minutes=1), url, 9)
    (row,) = active_rows([run], NOW, lambda _: [])
    assert (row.detail, row.run) == (f"in_progress 1 min: push on fix; a, b, {url}; no job started", url)
    assert report(facts(row)).running == (LiveRun(RunKind.WORKFLOW, "CI", url=url),)


def install(scope: str, version: str, where: Path | None = None) -> dict[str, object]:
    found: dict[str, object] = {"id": "shipmill@shipmill", "scope": scope, "version": version}
    return found if where is None else {**found, "projectPath": str(where)}


def versions_row(plugins: object, session: Path | None = REPO) -> WatchRow:
    rows = plugin_rows(
        plugins,
        None,
        "v0.32.1",
        [REPO],
        [GATE],
        session,
        None,
        None,
        is_dir=lambda _: True,
        resolve=lambda path: path,
        pinned_cli=lambda: ("uvx", "shipmill==0.32.1"),
    )
    return rows[0]


def test_3818_the_versions_row_carries_the_latest_release_the_installs_and_what_a_session_loads() -> None:
    row = versions_row([install("user", "0.32.1"), install("local", "0.31.0", REPO)])
    assert row.detail == (
        f"latest v0.32.1; plugin: user 0.32.1, local 0.31.0 ({REPO}); a session loads local 0.31.0 ({REPO}),"
        " older than v0.32.1"
    )
    assert (row.latest, row.loads) == ("v0.32.1", ("local", "0.31.0"))
    assert row.plugin == "user 0.32.1, local 0.31.0; a session loads local 0.31.0, older than v0.32.1"
    assert row.versions == ("0.32.1", "0.31.0", "0.31.0", "0.32.1")
    unread = versions_row(None)
    assert (unread.detail, unread.latest, unread.plugin, unread.versions, unread.loads) == (
        "latest v0.32.1; plugin: claude isn't on PATH, not read",
        "v0.32.1",
        "claude isn't on PATH, not read",
        (),
        None,
    )
    none = versions_row([install("user", "0.32.1")], GATE / "elsewhere")
    assert none.plugin == "user 0.32.1; a session loads user 0.32.1" and none.loads == ("user", "0.32.1")


@pytest.mark.parametrize(
    ("plugins", "session"),
    [
        ([install("user", "0.32.1")], None),
        ([], REPO),
        ([install("user", "0.30.0"), install("project", "0.31.0", REPO), install("local", "0.25.0", GATE)], REPO),
        ([install("user", "0.33.0rc1")], GATE / "elsewhere"),
        ([install("local", "0.31.0", GATE / "elsewhere")], GATE / "elsewhere"),
    ],
)
def test_3818_the_fields_say_what_the_detail_said_to_a_reader_before(plugins: object, session: Path | None) -> None:
    # what host_checks read out of the detail before #3818, each the same as the field that replaces it
    row = versions_row(plugins, session)
    said = re.match(r"^latest (\S+); plugin: (.*)$", row.detail)
    assert said is not None and row.latest == said.group(1)
    assert row.plugin == re.sub(r" \([^)]*\)", "", said.group(2))
    assert row.versions == tuple(re.findall(r"\d+\.\d+\.\d+[^\s,;]*", row.plugin))
    loads = re.search(r"; a session loads (\w+) (\d+\.\d+\.\d+\S*) \(", row.detail)
    assert row.loads == (None if loads is None else (loads.group(1), loads.group(2)))


def test_3818_the_shipmill_check_and_doctor_read_the_versions_row_by_its_fields() -> None:
    row = versions_row([install("user", "0.32.1"), install("local", "0.31.0", REPO)])
    check = shipmill_check([row], "0.32.1", None, None, "o/r", "shipmill")
    assert check.value == (
        "0.32.1, plugin user 0.32.1, local 0.31.0; a session loads local 0.31.0, older than v0.32.1, up to date"
    )
    current = versions_row([install("user", "0.32.1")])
    assert shipmill_check([current], "0.32.1", None, None, "o/r", "shipmill").value == "0.32.1, up to date"
    checks = plugin_checks(lambda: [row], bound=Requires(0, 32))
    (requires,) = [c for c in checks if c.name == "requires"]
    assert "load shipmill@shipmill 0.31.0 (local scope)" in requires.detail


def test_3818_the_new_fields_join_no_comparison_and_only_their_state_has_them() -> None:
    assert made("AGENT_SESSION", "s", "gate busy", who="gate", doing="busy") == WatchRow(
        "AGENT_SESSION", "s", "gate busy", False
    )
    assert made("RUNS_ACTIVE", "CI", "queued", run="u").json() == WatchRow("RUNS_ACTIVE", "CI", "queued", False).json()
    for given in ({"who": "gate"}, {"doing": "busy"}, {"latest": "v1.0.0"}, {"versions": ("1.0.0",)}, {"run": "u"}):
        with pytest.raises(ValueError, match="as what its detail says"):
            made("LOOP", "x", "y", **given)
    with pytest.raises(ValueError, match="as what its detail says"):
        made("LOOP", "x", "y", loads=("user", "1.0.0"))
