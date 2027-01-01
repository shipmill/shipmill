"""#3843: `shipmill status` answers from what this host keeps and dates it, starting neither the goals' report
nor the chain walk; `--fresh` reads everything live and keeps it; a repo with no gate here reads live"""

import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import status
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.gate_records import TickRecord
from shipmill.domain.gate.kept_report import IssueReadings, Kept, KeptPull, KeptReport, KeptWalk, Open
from shipmill.domain.gate.walk_records import Swept
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.items.agent_as_person import Flagged, Record
from shipmill.domain.items.item import MergeState, PullFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.label import Labels
from shipmill.domain.items.listing import Listed, Listing, RecordedWaits
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.ops.status_facts import Shown, together
from shipmill.policy.gate_job import Gate, Job, JobFiles
from shipmill.store.cache import Cache, NoReads
from shipmill.store.files import NAME as DATABASE
from shipmill.store.gate_records import TICK, save_tick
from shipmill.store.gate_snapshot import SNAPSHOT, save_snapshot
from shipmill.store.kept_facts import load_kept
from shipmill.store.kept_report import REPORT, WALKED, load_report, load_walk, save_report, save_walk
from shipmill.store.walk_records import SWEEP, save_swept

from .test_s169_status import NOW, REPO, URL, Ran, Reads, checkout, commit, git, host, shipmill
from .watch_out import whole

GATED = 'name = "web"\nmode = "off"\n\n[agents]\nprompt = "/t"\n'
HOUR = dt.timedelta(hours=1)
SHA = "a" * 40

FAILED = made("BOT_FAILED", "release.yml", "failure: https://x/runs/1", "rerun it", run="https://x/runs/1")
TO_LAND = made("PRS_OPEN", REPO, "#8 #9", None, ((8, SHA), (9, SHA)), named=(8, 9))
PARKED = made(
    "PRS_PARKED",
    REPO,
    "WITH_PERSON #10 (@amy); TO_MERGE #11; WAITS_ON #12 (acme/web#4)",
    people=((10, ("@amy",)),),
    to_merge=(11,),
    waits=((12, ("acme/web#4",)),),
)
ASKED = made("NEEDS_DECISION", REPO, "#5 #13", "answer them", named=(5, 13))
OUTSIDERS = made("UNTRUSTED", REPO, "#6 #14", "review them", named=(6, 14))
PLAN = made("PLAN_OPEN", REPO, "#7", "answer it", named=(7,))
GOALS = made("GOALS", REPO, "G-1 not met (3 d)")
PLANS = made("PLANS", REPO, "PLAN_DUE G-1", "/shipmill:product-intake acme/web")
STALLED = made("CHAIN_STALLED", "acme/web#4", "idle 9 days", "shipmill chains show 4")
HELD = made("HOLD", "#20", "stop; opened by @amy 2 h ago", "close #20")
UNSPLIT = made("ISSUES", "docs/specs/007-x.md", "SPEC_UNSPLIT S-007 x", "split it", spec="S-007")
FULL = (FAILED, TO_LAND, PARKED, ASKED, OUTSIDERS, PLAN, GOALS, PLANS, STALLED, HELD, UNSPLIT)


def issue(number: int, state: str, **more: object) -> TriageRow:
    return TriageRow.of({"number": number, "state": state, "title": "t", "note": "", **ROW, **more})


ROW: dict[str, object] = {"tier": None, "place": None, "holder": "agent", "step": None}
ISSUES = (issue(4, "NEW"), issue(5, "NEEDS_DECISION"), issue(3, "VERIFY_CLOSED"))
PULLS = tuple(KeptPull(n, n == 9, MergeState.BEHIND, "main") for n in (13, 12, 11, 10, 9, 8))
REPORT_READ = KeptReport(NOW, FULL, ISSUES, PULLS, Flagged((Record(f"{URL}/issues/4", "amy"),)))


def gate_here(root: Path) -> Path:
    """The state folder of a checkout whose gate has ticked"""
    state = root / ".git" / "shipmill"
    save_tick(state / TICK, TickRecord(NOW, "QUIET", "nothing", None, None))
    return state


class LiveRead(AssertionError):
    """A default run made a read of the full report"""


def no_live(tmp_path: Path, **changed: object) -> tuple[status.Host, Reads]:
    """A host whose full watch, which runs the goals' report and the chain walk, and triage refuse to run"""
    reads = Reads()

    def watch(asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
        if asked.host is None:
            raise LiveRead("the full watch ran")
        return reads.watch(asked, top, now, config)

    def triage(asked: TriageAsked, top: Path, now: dt.datetime) -> Triage:
        raise LiveRead("triage ran")

    given = host(tmp_path, reads, **{"watch": watch, "triage": triage, **OFF_HOST, **changed})
    return given, reads


def unlisted(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
    raise ShipmillError("GitHub is down")


OFF_HOST: dict[str, object] = {"listing": unlisted, "mounts": lambda: ""}


# -- the command ------------------------------------------------------------------------------------------


DIRECTION = """# web

## Mission

A site.

## Users

- U-1: a reader

## Goals

- G-1: Held: pages open fast. Threshold: p90 under 2 d. Source: the metrics

## Non-goals

- N-1: an app

## Quality bar

- Q-1: it works
"""


def directed(tmp_path: Path) -> Path:
    """A checkout whose direction at origin/HEAD has one open goal, the measure G-1"""
    root = checkout(tmp_path / "repo", GATED)
    (root / "docs").mkdir()
    (root / "docs" / "product.md").write_text(DIRECTION, encoding="utf-8")
    commit(root, GATED, "direction")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def notices(ran: Ran) -> list[str]:
    return [str(notice["what"]) for notice in ran.answer["machinery"]["notices"]]


def test_s009_28_a_default_run_starts_neither_the_goals_report_nor_the_chain_walk(tmp_path: Path) -> None:
    root = directed(tmp_path)
    save_report(gate_here(root), replace(REPORT_READ, at=NOW - 3 * HOUR))
    given, reads = no_live(tmp_path)
    ran = shipmill(given, "--repo", str(root), "status", "--json", "--limit", "all")
    assert ran.code == 1, ran.err
    assert [a.host for a in reads.asked] == ["sessions", "shipmill"]
    # the default branch's name, which this config doesn't give, and the issues of its pending upgrades
    assert [cmd[1:3] for cmd in reads.gh] == [["repo", "view"], ["issue", "list"]]
    assert "the open items weren't listed, so one closed since may still show: GitHub is down" in notices(ran)
    assert ran.answer["verdict"] == "STUCK"
    assert ran.answer["oldest_fact_at"] == (NOW - 3 * HOUR).isoformat()
    # the goals' states and the stalled chains, as the kept full read found them
    assert [(g["id"], g["state"], g["reading"]) for g in ran.answer["goals"]] == [("G-1", "not_met", "3 d")]
    assert any(n.startswith("nothing has moved for a week on an item others wait on: acme/web#4") for n in notices(ran))


def test_s009_29_the_answer_matches_the_live_reads_on_the_same_facts(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    gate_here(root)
    live = Reads(rows=FULL, issues=ISSUES)
    asked = ("--repo", str(root), "status", "--json", "--limit", "all")
    fresh = shipmill(host(tmp_path, live, **OFF_HOST), *asked, "--fresh")
    given, _ = no_live(tmp_path, now=lambda: NOW + HOUR)
    kept = shipmill(given, *asked)
    assert fresh.code == kept.code == 1
    # all but the notices, each saying the open items weren't listed, and the runs a kept answer skips (#3992)
    for key in fresh.answer.keys() - {"machinery", "skipped"}:
        assert kept.answer[key] == fresh.answer[key], key
    assert kept.answer["machinery"]["problems"] == fresh.answer["machinery"]["problems"]
    listed, unlisted_ = ([n for n in notices(ran) if "weren't listed" not in n] for ran in (kept, fresh))
    assert listed == unlisted_


def test_s009_29_an_accepted_opportunity_asks_for_no_accept_by_either_read(tmp_path: Path) -> None:
    """Its `planned` label is in the item cache's list alone, which a live read looks up too"""
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    accepted = issue(4, "TRIAGED", verdict="opportunity", proposal=True)
    save_report(state, replace(REPORT_READ, rows=(), issues=(accepted,), pulls=()))

    def listing(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        return Listing({4: listed(4, Kind.ISSUE, "opportunity", "planned")})

    asked = ("--repo", str(root), "status", "--json")
    kept = shipmill(no_live(tmp_path, listing=listing)[0], *asked)
    fresh = shipmill(host(tmp_path, Reads(rows=(), issues=(accepted,)), **OFF_HOST), *asked, "--fresh")
    for ran in (kept, fresh):
        assert "accept" not in ran.answer["waits_on_you"]["by_action"]
        assert ran.answer["waits_on_others"]["by_on"] == {"person_takes_up": 1}


def test_s009_30_fresh_reads_everything_live_and_keeps_it(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, at=NOW - 3 * HOUR))
    reads = Reads(rows=(TO_LAND,))
    ran = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--fresh", "--json")
    assert reads.asked[0].host is None and len(reads.triaged) == 1
    assert (ran.answer["oldest_fact_at"], ran.answer["unread"]) == (NOW.isoformat(), [])
    kept = load_report(state)
    assert kept is not None and kept.at == NOW and kept.rows == (TO_LAND,)


@pytest.mark.parametrize("ticked", [False, True])
def test_s009_30_with_no_record_to_answer_from_status_reads_live(tmp_path: Path, ticked: bool) -> None:
    """No gate of the repo keeps a record on this host, or its gate has kept no read of the issues yet"""
    root = checkout(tmp_path / "repo", GATED)
    if ticked:
        gate_here(root)
    reads = Reads()
    ran = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--json")
    assert reads.asked[0].host is None and len(reads.triaged) == 1
    assert (ran.answer["oldest_fact_at"], ran.answer["complete"]) == (NOW.isoformat(), True)
    assert (root / ".git" / "shipmill" / REPORT).exists() is ticked  # kept only where a gate runs


def test_3843_the_open_items_are_listed_once_when_the_cache_keeps_no_list(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    save_report(gate_here(root), replace(REPORT_READ, at=NOW - HOUR))
    asked: list[str] = []

    def listing(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        asked.append(repo)
        return Listing({i.number: i for i in EVERY if i.number != 4})

    for _ in range(2):
        given, _reads = no_live(tmp_path, listing=listing)
        ran = shipmill(given, "--repo", str(root), "status", "--json")
        assert ran.answer["oldest_fact_at"] == (NOW - HOUR).isoformat()
        assert not any("listed" in notice for notice in notices(ran))
        assert "triage" not in ran.answer["next"]["by_kind"]  # #4 closed since
    assert asked == [REPO]


def test_3843_without_a_full_read_the_release_is_not_called_ok(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", whole('mode = "release"\n[agents]\nprompt = "/t"\n'))
    reading = {"number": 4, "state": "NEW", "title": "t", "note": "", "links": [], "due": None, "updated": None}
    kept = {"flags": [], "triage": {"4": reading}, "read": NOW.isoformat()}
    (gate_here(root) / SNAPSHOT).write_text(json.dumps(kept), encoding="utf-8")
    given, _ = no_live(tmp_path)
    answer = shipmill(given, "--repo", str(root), "status", "--json").answer
    assert (answer["releases"], answer["complete"]) == ("unread", False)
    assert [gap["part"] for gap in answer["unread"]] == ["goals_report", "watch_rest", "open_items"]


def test_3843_a_live_read_that_cant_be_kept_still_answers(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    (gate_here(root) / REPORT).mkdir()
    ran = shipmill(host(tmp_path, Reads(rows=(TO_LAND,))), "--repo", str(root), "status", "--fresh", "--json")
    assert ran.answer["verdict"] == "WAITS_ON_YOU" and "this read isn't kept for the next run" in notices(ran)[0]


def test_3843_the_gates_backoff_is_read_from_its_files_on_each_run(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, rows=(made("GATE_PAUSED", "limit", "until long ago"),)))
    pauses = tmp_path / "home" / ".local" / "state" / "shipmill" / "host"
    pauses.mkdir(parents=True)
    pause = {"cause": "disk", "session": "s1", "at": NOW.isoformat()}
    (pauses / "disk.json").write_text(json.dumps(pause), encoding="utf-8")
    given, _ = no_live(tmp_path, home=tmp_path / "home")
    found = notices(shipmill(given, "--repo", str(root), "status", "--json"))
    (paused,) = [n for n in found if n.startswith("the gate starts no session for now")]
    assert paused.startswith("the gate starts no session for now: disk ")


def test_3843_a_record_left_by_a_gate_that_is_gone_is_not_answered_from(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    tick = TickRecord(NOW, "QUIET", "nothing", None, None)
    gone = Gate(None, False, True, None, None, None, None, None, tick=tick)
    files = JobFiles(root, None, 501)
    job = Job(dt.timedelta(minutes=15), True, False, "0", NOW, "QUIET", False, files)
    assert not status.gate_here(gone, state)
    assert status.gate_here(replace(gone, job=job), state)
    assert not status.gate_here(replace(gone, job=replace(job, loaded=False)), state)  # it ticks no more
    assert status.gate_here(replace(gone, job_error="launchctl failed"), state)
    assert status.gate_here(replace(gone, launchd=False), state)
    assert not status.gate_here(replace(gone, launchd=False, tick=None), state)


# -- the facts put together -------------------------------------------------------------------------------


def listed(number: int, kind: Kind = Kind.ISSUE, *labels: str) -> Listed:
    return Listed(number, kind, f"title {number}", NOW, Labels.of(labels))


def opened(at: dt.datetime, *items: Listed, pulls: dict[int, tuple[dt.datetime, PullFacts]] | None = None) -> Open:
    return Open(at, Listing({i.number: i for i in items}), pulls or {})


def states(shown: Shown) -> list[str]:
    return [r.state for r in shown.rows]


def row(shown: Shown, state: str) -> WatchRow:
    (found,) = (r for r in shown.rows if r.state == state)
    return found


EVERY = tuple(
    [listed(n) for n in (4, 5, 6, 7)]
    + [listed(20, Kind.ISSUE, "shipmill-hold")]
    + [listed(n, Kind.PULL) for n in (8, 9, 10, 11, 12, 13, 14)]
)


def test_3843_with_nothing_newer_the_rows_are_the_full_reads() -> None:
    older = NOW - HOUR
    kept = Kept(
        REPORT_READ, KeptWalk(older, (1, 2, 3), ()), Swept(older, (), None), IssueReadings(older, ()), opened(older)
    )
    shown = together(REPO, kept)
    assert (shown.rows, shown.issues, shown.pulls, shown.people) == (FULL, ISSUES, PULLS, REPORT_READ.people)
    assert [p.name for p in shown.parts] == ["goals, plans, stalled chains and the rest"]


def test_3843_an_item_closed_since_leaves_every_row_that_names_it() -> None:
    left = [i for i in EVERY if i.number not in (5, 7, 8, 10, 14, 20)]
    shown = together(REPO, Kept(REPORT_READ, open=opened(NOW + HOUR, *left)))
    assert "PLAN_OPEN" not in states(shown) and "HOLD" not in states(shown)
    assert (row(shown, "PRS_OPEN").named, row(shown, "PRS_OPEN").detail) == ((9,), "#9")
    assert row(shown, "UNTRUSTED").named == (6,)
    assert row(shown, "NEEDS_DECISION").named == (13,)
    parked = row(shown, "PRS_PARKED")
    assert (parked.people, parked.to_merge, parked.waits) == ((), (11,), ((12, ("acme/web#4",)),))
    assert parked.detail == "TO_MERGE #11; WAITS_ON #12 (acme/web#4)"
    assert [i.number for i in shown.issues] == [4, 3]  # a closed one to check is on no open list
    assert [p.number for p in shown.pulls] == [13, 12, 11, 9]


def test_3843_the_list_gives_new_holds_new_pull_requests_and_the_issues_no_read_has_placed() -> None:
    facts = PullFacts(SHA, "main", True, MergeState.DIRTY)
    new = [listed(30), listed(31, Kind.ISSUE, "shipmill-hold"), listed(32, Kind.PULL), listed(33, Kind.PULL)]
    shown = together(REPO, Kept(REPORT_READ, open=opened(NOW + HOUR, *EVERY, *new, pulls={32: (NOW, facts)})))
    assert [r.subject for r in shown.rows if r.state == "HOLD"] == ["#31", "#20"]
    assert "gh issue close 31 -R acme/web" in str(next(r for r in shown.rows if r.subject == "#31").fix)
    by_number = {p.number: p for p in shown.pulls}
    assert (by_number[32].draft, by_number[32].merge, by_number[32].base) == (True, MergeState.DIRTY, "main")
    assert by_number[33].merge is MergeState.UNKNOWN
    assert by_number[9].draft and by_number[9].merge is MergeState.BEHIND  # as the full read gave it
    assert set(shown.unplaced) >= {30, 32} and not {4, 5, 31} & set(shown.unplaced)  # #31 has its HOLD row
    assert "#30" in shown.value(NOW + 2 * HOUR, "shipmill")


def test_3843_a_newer_walk_replaces_its_tiers_and_no_other() -> None:
    incident = made("INCIDENT_OPEN", "#40", "down", "fix it")
    landing = made("PRS_OPEN", REPO, "#9", None, ((9, SHA),), named=(9,))
    asks = made("NEEDS_DECISION", REPO, "#11", "answer it", named=(11,))
    shown = together(REPO, Kept(REPORT_READ, KeptWalk(NOW + HOUR, (1, 2, 3), (incident, landing, asks))))
    assert "BOT_FAILED" not in states(shown)  # tier 2 found nothing
    assert row(shown, "INCIDENT_OPEN") == incident and row(shown, "PRS_OPEN").named == (9,)
    assert "PRS_PARKED" not in states(shown)
    assert row(shown, "NEEDS_DECISION").named == (5, 11)  # the issue's stays, #13's is answered
    assert {"GOALS", "PLANS", "CHAIN_STALLED", "UNTRUSTED"} <= set(states(shown))


def test_3843_a_newer_sweep_replaces_its_states_and_leaves_the_goals_plans() -> None:
    due = made("SPEC_DUE", REPO, "#4", "write it")
    swept = Swept(NOW + HOUR, (due, made("PLANS", REPO, "PLAN_DONE #7", "/x")), None)
    shown = together(REPO, Kept(REPORT_READ, swept=swept))
    assert row(shown, "SPEC_DUE") == due
    assert row(shown, "PLANS").detail == "PLAN_DUE G-1; PLAN_DONE #7"  # no sweep reads a goal's (D-165)
    full = replace(REPORT_READ, rows=(replace(PLANS, detail="PLAN_ANSWERED #7"),))
    quiet = together(REPO, Kept(full, swept=replace(swept, rows=())))
    assert "PLANS" not in states(quiet)
    bare = together(REPO, Kept(readings=IssueReadings(NOW, ISSUES), swept=swept))
    assert row(bare, "PLANS").detail == "PLAN_DONE #7"


def test_3843_newer_triage_readings_place_the_issues_and_keep_the_closed_ones() -> None:
    readings = IssueReadings(NOW + HOUR, (issue(4, "NEEDS_DECISION"), issue(5, "NEW")))
    shown = together(REPO, Kept(REPORT_READ, readings=readings))
    assert [(i.number, i.state) for i in shown.issues] == [(4, "NEEDS_DECISION"), (5, "NEW"), (3, "VERIFY_CLOSED")]
    assert row(shown, "NEEDS_DECISION").named == (4, 13)  # #13 is a pull request's, which triage doesn't place
    assert "NEW #5" in " ".join(r.detail for r in shown.rows if r.spec == "")
    assert UNSPLIT in shown.rows  # a spec nobody split is no issue's row, so the readings leave it (#3818's `spec`)


def test_3843_an_outsiders_issue_stays_as_the_full_read_placed_it() -> None:
    """D-16: a headless gate reads it UNTRUSTED, which says nothing of what it waits on"""
    readings = IssueReadings(NOW + HOUR, (issue(4, "UNTRUSTED"), issue(5, "UNTRUSTED"), issue(30, "UNTRUSTED")))
    kept = Kept(REPORT_READ, readings=readings, open=opened(NOW + HOUR, *EVERY, listed(30)))
    shown = together(REPO, kept)
    assert [(i.number, i.state) for i in shown.issues][:2] == [(4, "NEW"), (5, "NEEDS_DECISION")]
    assert row(shown, "NEEDS_DECISION").named == (5, 13) and "NEW #4" in " ".join(
        r.detail for r in shown.rows if r.spec == ""
    )
    assert 30 in shown.unplaced  # no read says where it stands


def test_3843_a_forks_pull_request_stays_where_the_walk_leaves_it_out() -> None:
    """D-16: the gate's walk names no outsider's pull request"""
    forks = tuple(replace(p, fork=p.number in (9, 10, 13)) for p in PULLS)
    walk = KeptWalk(NOW + HOUR, (3, 4), (replace(TO_LAND, detail="#8", named=(8,), heads=((8, SHA),)),))
    shown = together(REPO, Kept(replace(REPORT_READ, pulls=forks), walk))
    assert (row(shown, "PRS_OPEN").named, row(shown, "PRS_OPEN").heads) == ((8, 9), ((8, SHA), (9, SHA)))
    assert (row(shown, "PRS_PARKED").people, row(shown, "PRS_PARKED").to_merge) == (((10, ("@amy",)),), ())
    assert 13 in row(shown, "NEEDS_DECISION").named


def test_3843_a_newer_walk_of_the_questions_wins_over_older_readings() -> None:
    old = IssueReadings(NOW + HOUR, (issue(4, "NEW"), issue(5, "NEEDS_DECISION"), issue(6, "NEEDS_DECISION")))
    rows = (
        made("ISSUES", REPO, "DECIDED #5", "/x"),
        made("NEEDS_DECISION", REPO, "#4 #31", "answer", named=(4, 31)),
    )
    walk = KeptWalk(NOW + 2 * HOUR, (1, 2, 3, 4), rows)
    items = opened(NOW + 2 * HOUR, *EVERY, listed(31))
    shown = together(REPO, Kept(REPORT_READ, walk, readings=old, open=items))
    now = {i.number: i.state for i in shown.issues}
    assert (now[4], now[5], now[31]) == ("NEEDS_DECISION", "DECIDED", "NEEDS_DECISION")
    assert 6 not in now and 6 in shown.unplaced  # its question is over, and no read says what came of it
    assert row(shown, "NEEDS_DECISION").named == (4, 31)


def test_3843_an_older_tag_missing_from_pypi_stays_and_the_one_the_walk_checked_goes() -> None:
    missing = tuple(made("NOT_PUBLISHED", tag, "missing", "rerun it") for tag in ("v1.1.0", "v1.0.0"))
    kept = Kept(replace(REPORT_READ, rows=missing), KeptWalk(NOW + HOUR, (2,), ()))
    assert [r.subject for r in together(REPO, kept, "v1.1.0").rows if r.state == "NOT_PUBLISHED"] == ["v1.0.0"]


def test_3843_a_closed_item_leaves_the_rows_about_it_and_the_lists_that_name_it() -> None:
    about = ("CLASS_CONFLICT", "LAND_DUE", "LAND_QUEUED", "FIXED_DATE_NO_DATE")
    rows = [made(s, "#30", "x", None if s == "LAND_QUEUED" else "fix it") for s in about]
    rows += [made("AGENT_DRAFT", REPO, "#8 #30", "land it", named=(8, 30))]
    rows += [made("SPEC_DUE", REPO, "ACCEPTED #4 #30", "write it", named=(4, 30))]
    shown = together(REPO, Kept(replace(REPORT_READ, rows=tuple(rows)), open=opened(NOW + HOUR, *EVERY)))
    assert not set(about) & set(states(shown))
    assert (row(shown, "AGENT_DRAFT").detail, row(shown, "SPEC_DUE").detail) == ("#8", "ACCEPTED #4")


def test_3843_what_was_true_for_minutes_is_not_shown_from_a_kept_read() -> None:
    momentary = (made("RUNS_ACTIVE", "ci.yml", "in_progress"), made("GATE_PAUSED", "limit", "until 10:00"))
    shown = together(REPO, Kept(replace(REPORT_READ, rows=(*momentary, TO_LAND))))
    assert states(shown) == ["PRS_OPEN"]


def test_3843_a_veto_the_readings_find_has_its_row() -> None:
    closed = made("VETOED", REPO, "#40", "take it up", named=(40,))  # a closed pull request's
    full = replace(REPORT_READ, rows=(closed,))
    readings = IssueReadings(NOW + HOUR, (issue(4, "VETOED"),))
    shown = together(REPO, Kept(full, readings=readings, open=opened(NOW + HOUR, *EVERY)))
    assert row(shown, "VETOED").named == (4, 40) and row(shown, "VETOED").action


def test_3843_an_older_cached_merge_state_does_not_replace_the_full_reads() -> None:
    def merge(read: dt.datetime, state: MergeState) -> MergeState:
        facts = {9: (read, PullFacts(SHA, "main", False, state))}
        shown = together(REPO, Kept(REPORT_READ, open=opened(NOW + HOUR, *EVERY, pulls=facts)))
        return next(p.merge for p in shown.pulls if p.number == 9)

    assert merge(NOW - HOUR, MergeState.DIRTY) is MergeState.BEHIND
    assert merge(NOW + HOUR, MergeState.UNKNOWN) is MergeState.BEHIND
    assert merge(NOW + HOUR, MergeState.DIRTY) is MergeState.DIRTY


def test_3843_facts_without_a_full_read_say_so() -> None:
    shown = together(REPO, Kept(readings=IssueReadings(NOW, ISSUES), open=opened(NOW + HOUR, *EVERY)))
    assert shown.partial
    assert shown.age(NOW + HOUR) == "part of the facts, 0 min to 1 h old"
    assert "goals, plans, stalled chains and the rest never read here" in shown.value(NOW + HOUR, "shipmill")
    with pytest.raises(ValueError, match="keeps no read"):
        together(REPO, Kept())


# -- the files ---------------------------------------------------------------------------------------------


def fields(r: WatchRow) -> tuple[object, ...]:
    return r, r.named, r.people, r.to_merge, r.waits, r.run, r.spec, r.finding


def test_3843_a_report_reads_back_as_it_was_kept(tmp_path: Path) -> None:
    save_report(tmp_path, REPORT_READ)
    found = load_report(tmp_path)
    assert found is not None
    assert [fields(r) for r in found.rows] == [fields(r) for r in FULL]
    assert (found.at, found.issues, found.pulls, found.people) == (NOW, ISSUES, PULLS, REPORT_READ.people)


@pytest.mark.parametrize("text", ["", "[]", "{}", '{"at": "x"}', '{"at": 1, "rows": 2, "issues": 3, "pulls": 4}'])
def test_3843_a_file_of_another_form_keeps_nothing(tmp_path: Path, text: str) -> None:
    (tmp_path / REPORT).write_text(text, encoding="utf-8")
    (tmp_path / WALKED).write_text(text, encoding="utf-8")
    assert load_report(tmp_path) is None and load_walk(tmp_path) is None


def test_3843_a_walk_keeps_its_rows_with_what_they_say(tmp_path: Path) -> None:
    save_walk(tmp_path, NOW, (3, 1), (TO_LAND, PARKED))
    walk = load_walk(tmp_path)
    assert walk is not None and (walk.at, walk.tiers) == (NOW, (1, 3))
    assert [(r.named, r.people, r.to_merge) for r in walk.rows] == [((8, 9), (), ()), ((), ((10, ("@amy",)),), (11,))]


def test_3843_the_state_folder_gives_every_part_without_a_github_read(tmp_path: Path) -> None:
    save_report(tmp_path, REPORT_READ)
    due = made("SPEC_DUE", REPO, "ACCEPTED #21 #22", "/x", named=(21, 22))
    waiting = made("PLAN_OPEN", REPO, "#7 #9", "answer it", named=(7, 9))
    save_swept(tmp_path / SWEEP, Swept(NOW, (PLANS, due, waiting), None))
    reading = {"number": 4, "state": "NEW", "title": "t", "note": "", "links": [], "due": None, "updated": None}
    kept = {"flags": ["--role", "maintainer=amy"], "triage": {"4": reading}, "read": NOW.isoformat()}
    (tmp_path / SNAPSHOT).write_text(json.dumps(kept), encoding="utf-8")
    cache = Cache(tmp_path, NoReads(), clock=lambda: NOW, listed_mounts="")
    assert cache.keep(REPO, Listing({4: listed(4), 8: listed(8, Kind.PULL)}), NOW, None)
    cache.close()
    found = load_kept(tmp_path, REPO, lambda: "")
    assert found.report is not None and found.swept is not None and found.walk is None
    # sweep.json keeps no field of a row, and `status` lists a row's items from `named` (#3818)
    assert [r.named for r in found.swept.rows] == [(), (21, 22), (7, 9)]
    assert found.readings is not None and [i.number for i in found.readings.issues] == [4]
    assert found.open is not None and (found.open.at, found.open.requests) == (NOW, frozenset({8}))
    assert load_kept(tmp_path / "none", REPO, lambda: "") == Kept()


# -- a newer read over the full one ------------------------------------------------------------------------


def test_3843_a_newer_sweep_says_which_plans_wait() -> None:
    answered = Swept(NOW + HOUR, (made("PLANS", REPO, "PLAN_ANSWERED #7", "/x"),), None)
    assert "PLAN_OPEN" not in states(together(REPO, Kept(REPORT_READ, swept=answered)))
    since = replace(answered, rows=(replace(PLAN, detail="#30", named=(30,)),))
    assert row(together(REPO, Kept(REPORT_READ, swept=since)), "PLAN_OPEN").named == (30,)


def test_3843_an_issue_reopened_since_is_placed_once() -> None:
    readings = IssueReadings(NOW + HOUR, (issue(4, "NEW"), issue(3, "NEW")))
    assert [(i.number, i.state) for i in together(REPO, Kept(REPORT_READ, readings=readings)).issues] == [
        (4, "NEW"),
        (3, "NEW"),
    ]
    shown = together(REPO, Kept(REPORT_READ, open=opened(NOW + HOUR, *EVERY, listed(3))))
    assert 3 not in [i.number for i in shown.issues] and 3 in shown.unplaced


def test_3843_a_queued_pull_request_the_walk_places_has_left_the_queue() -> None:
    queued = [made("LAND_QUEUED", f"#{n}", "the window is closed") for n in (8, 9)]
    due = made("LAND_DUE", "#8", "the window is open", "/x")
    full = replace(REPORT_READ, rows=(*FULL, *queued))
    shown = together(REPO, Kept(full, KeptWalk(NOW + HOUR, (3,), (due,))))
    assert sorted((r.state, r.subject) for r in shown.rows if r.state.startswith("LAND_")) == [
        ("LAND_DUE", "#8"),
        ("LAND_QUEUED", "#9"),
    ]


def test_3843_a_newer_walk_of_tier_6_says_which_specs_nobody_split() -> None:
    other = replace(UNSPLIT, subject="docs/specs/008-y.md", detail="SPEC_UNSPLIT S-008 y", spec="S-008")
    shown = together(REPO, Kept(REPORT_READ, KeptWalk(NOW + HOUR, (6,), (other,))))
    assert [r.spec for r in shown.rows if r.spec] == ["S-008"]


def test_3843_a_closed_issues_open_question_stays() -> None:
    asked = issue(5, "NEEDS_DECISION", closed=True)
    full = replace(REPORT_READ, issues=(asked,))
    left = [i for i in EVERY if i.number != 5]
    shown = together(REPO, Kept(full, open=opened(NOW + HOUR, *left)))
    assert row(shown, "NEEDS_DECISION").named == (5, 13) and shown.issues == (asked,)


@pytest.mark.parametrize("key", [{"holder": "robot"}, {"parked": "soon"}, {"parent": "7"}, {"start": {"x": 1}}])
def test_3843_a_report_with_a_value_this_release_doesnt_know_keeps_nothing(
    tmp_path: Path, key: dict[str, object]
) -> None:
    save_report(tmp_path, REPORT_READ)
    data = json.loads((tmp_path / REPORT).read_text(encoding="utf-8"))
    data["issues"][0] |= key
    (tmp_path / REPORT).write_text(json.dumps(data), encoding="utf-8")
    assert load_report(tmp_path) is None


def test_3843_a_list_read_answers_though_the_item_cache_cant_be_read(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    save_report(state, replace(REPORT_READ, at=NOW - HOUR))
    (state / DATABASE).write_bytes(b"no database" * 200)

    def listing(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        return Listing({i.number: i for i in EVERY if i.number != 4})

    given, _ = no_live(tmp_path, listing=listing)
    ran = shipmill(given, "--repo", str(root), "status", "--json")
    assert ran.answer["ok"] is True and "triage" not in ran.answer["next"]["by_kind"]  # #4 closed since


def test_s009_29_the_verdict_matches_the_live_read_over_facts_merged_from_newer_parts(tmp_path: Path) -> None:
    """The full read is an hour old, and a walk, a sweep, readings and a list since then say what a live read
    made now says: the red release is green, a plan is answered, another waits, a question moved"""
    root = checkout(tmp_path / "repo", GATED)
    state = gate_here(root)
    plan = replace(PLAN, detail="#30", named=(30,))
    issues = (issue(4, "NEEDS_DECISION"), issue(5, "NEW"))
    asks = made("NEEDS_DECISION", REPO, "#4", "answer it", named=(4,))
    save_report(state, replace(REPORT_READ, at=NOW - HOUR, rows=(FAILED, ASKED, PLAN, GOALS), pulls=()))
    save_swept(state / SWEEP, Swept(NOW, (plan,), None))
    triage = {str(i.number): {"links": [], "due": None, "updated": None, **line(i)} for i in issues}
    save_walk(state, NOW, (1, 2, 3, 4), (asks,))
    save_snapshot(state / SNAPSHOT, NOW, [], (), (1, 2, 3, 4), (asks,), (plan,))
    kept = json.loads((state / SNAPSHOT).read_text(encoding="utf-8"))
    (state / SNAPSHOT).write_text(json.dumps(kept | {"triage": triage, "read": NOW.isoformat()}), encoding="utf-8")

    def listing(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
        return Listing({n: listed(n) for n in (4, 5, 30)})

    given, _ = no_live(tmp_path, listing=listing)
    asked = ("--repo", str(root), "status", "--json", "--limit", "all")
    merged = shipmill(given, *asked)
    new = made("ISSUES", REPO, "NEW #5", "/shipmill:github-issue-triage acme/web")
    live = Reads(rows=(asks, plan, GOALS, new), issues=(*issues, ISSUES[2]))  # the closed one to check too
    fresh = shipmill(host(tmp_path, live, **OFF_HOST), *asked, "--fresh")
    for key in ("verdict", "action", "releases"):
        assert merged.answer[key] == fresh.answer[key], key
    assert merged.answer["machinery"]["problems"] == fresh.answer["machinery"]["problems"] == []
    # the titles are the list's in one and triage's in the other
    assert placed(merged) == placed(fresh) and len(placed(merged)) == 4


def line(row: TriageRow) -> dict[str, object]:
    return {"number": row.number, "state": row.state, "title": row.title, "note": row.note}


def placed(ran: Ran) -> dict[str, tuple[str, str]]:
    """Each open item's group and what it asks for or waits on"""
    words = {"waits_on_you": "action", "waits_on_others": "on", "next": "kind"}
    items = [(group, item) for group in words for item in ran.answer[group]["items"]]
    return {item["ref"]: (group, item[words[group]]) for group, item in items if item["ref"] is not None}
