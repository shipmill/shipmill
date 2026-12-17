"""Spec 129: `shipmill states`, how often each triage state is handed and read, from the records
each gate keeps in its state directory on this host"""

import datetime as dt
import json
import os
import plistlib
import re
import subprocess
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import history, state_counts, triage_states
from shipmill.cli import main
from shipmill.deprecations_report import RepoName
from shipmill.errors import ReleaseError
from shipmill.gate import state_dir
from shipmill.gitrepo import Git
from shipmill.launchd import label
from shipmill.snapshot import SNAPSHOT
from shipmill.walk import TIERS

NOW = dt.datetime(2026, 12, 12, 9, 15, tzinfo=dt.UTC)
SINCE = NOW - dt.timedelta(days=30)
REPO = RepoName("romamo/demo")
OTHER = "romamo/elsewhere"


def at(minutes_ago: int) -> dt.datetime:
    return NOW - dt.timedelta(minutes=minutes_ago)


def line(
    when: dt.datetime,
    action: str,
    session: str | None = None,
    item: str | None = None,
    numbers: tuple[int, ...] = (),
    **more: object,
) -> dict[str, object]:
    """A ticks.jsonl line as history_step writes it"""
    findings = [{"kind": item.split(" #")[0] if item else "ISSUES", "numbers": list(numbers)}] if numbers else []
    record: dict[str, object] = {
        "at": when.isoformat(),
        "ended": (when + dt.timedelta(seconds=30)).isoformat(),
        "action": action,
        "reason": "work",
        "session": session,
        "item": item,
        "tier": 6,
        "findings": findings,
    }
    return record | more


def ended(session: str, item: str | None, launched: dt.datetime) -> dict[str, object]:
    """A sessions.jsonl line"""
    return {
        "session": session,
        "item": item,
        "launched": launched.isoformat(),
        "ended": (launched + dt.timedelta(minutes=20)).isoformat(),
        "seconds": 1200,
        "subtype": "success",
        "cost_usd": 1.5,
    }


def gate(state: Path, ticks: Sequence[dict[str, object]], sessions: Sequence[dict[str, object]] = ()) -> Path:
    state.mkdir(parents=True, exist_ok=True)
    for record in ticks:
        history.append(state / history.TICKS, record)
    for record in sessions:
        history.append(state / history.SESSIONS_JOURNAL, record)
    return state


def counted(state: Path) -> dict[str, state_counts.Tally]:
    return dict(state_counts.count(REPO, state, SINCE, NOW).rows)


def snapshot(state: Path, read: dt.datetime, *states: str) -> None:
    readings = {str(n): {"state": s, "title": f"secret {n}", "note": "a note"} for n, s in enumerate(states, 1)}
    data = {"at": read.isoformat(), "flags": [], "triage": readings, "read": read.isoformat()}
    (state / SNAPSHOT).write_text(json.dumps(data), encoding="utf-8")


# -- S-129-2, S-129-3, S-129-4: hands -------------------------------------------------------------


def test_s129_2_a_launch_line_hands_its_session_and_each_launch_its_own_session_alone_with_subjects(
    tmp_path: Path,
) -> None:
    state = gate(
        tmp_path,
        [
            line(
                at(60),
                "LAUNCH",
                "s1",
                "ISSUES NEW romamo/demo",
                (12, 14),
                launches=[
                    {"session": "s1", "item": "ISSUES NEW romamo/demo"},
                    {"session": "s2", "item": "ISSUES REVISIT romamo/demo"},
                    {"session": "s3", "item": "PRS_OPEN #40"},  # tier 3: no triage state
                ],
            ),
            line(at(30), "LAUNCH", "s4", "ISSUES NEW romamo/demo", (15,)),
            line(at(20), "LAUNCH", "s5", "BOT_FAILED #7"),  # tier 2's watch row: no triage state
        ],
    )
    rows = counted(state)
    assert rows["NEW"] == state_counts.Tally(hands=2, bare=0, subjects=3)
    assert rows["REVISIT"] == state_counts.Tally(hands=1, bare=1, subjects=0)
    assert "PRS_OPEN" not in rows and "BOT_FAILED" not in rows


def test_s129_2_a_watch_row_that_hands_a_triage_state_counts_in_that_states_row(tmp_path: Path) -> None:
    """triage_state.py's table names the watch row that hands VETOED and AGENT_DRAFT, so their
    hands count as DECIDED's `ISSUES DECIDED` hands do, never as 0 hands of a state in use"""
    table = triage_states.states()
    assert table["VETOED"].row == "VETOED" and table["AGENT_DRAFT"].row == "AGENT_DRAFT"
    state = gate(
        tmp_path,
        [
            line(at(30), "LAUNCH", "s1", "VETOED #7", (7,)),
            line(at(20), "LAUNCH", "s2", "AGENT_DRAFT #40", (40,)),
        ],
    )
    rows = counted(state)
    assert rows["VETOED"] == state_counts.Tally(hands=1, subjects=1)
    assert rows["AGENT_DRAFT"] == state_counts.Tally(hands=1, subjects=1)


def test_s129_2_a_kind_that_fell_to_tier_6_unplaced_gets_its_own_row(tmp_path: Path) -> None:
    state = gate(tmp_path, [line(at(10), "LAUNCH", "s1", "SOMETHING_NEW #3", (3,))])
    report = state_counts.report(state_counts.Window.parse("30d"), NOW, [(REPO, state)])
    names = report.names()
    assert names[-1] == "SOMETHING_NEW" and names[: len(state_counts.triage_rows())] == state_counts.triage_rows()
    assert counted(state)["SOMETHING_NEW"] == state_counts.Tally(hands=1, subjects=1)


def test_s129_2_a_hand_of_a_state_no_tier_names_shares_the_row_its_reads_have(tmp_path: Path) -> None:
    """A state merged away inside the window: its hands and its reads count in one row by its name"""
    state = gate(
        tmp_path, [line(at(10), "LAUNCH", "s1", "ISSUES RETIRED_STATE romamo/demo", states={"RETIRED_STATE": 2})]
    )
    names = state_counts.report(state_counts.Window.parse("30d"), NOW, [(REPO, state)]).names()
    assert names.count("RETIRED_STATE") == 1 and "ISSUES RETIRED_STATE" not in names
    assert counted(state)["RETIRED_STATE"] == state_counts.Tally(hands=1, bare=1, reads=1, peak=2)


def test_s129_3_lines_other_than_launch_add_no_hand_though_their_findings_name_an_item(tmp_path: Path) -> None:
    state = gate(
        tmp_path,
        [
            line(at(50), "UNCHANGED", None, None, (12,)),
            line(at(40), "QUIET", None, None, (13,)),
            line(at(30), "RUNNING", "s1", "ISSUES NEW romamo/demo", (14,)),
            line(at(20), "SESSION_DEAD", "s2", "ISSUES NEW romamo/demo", (15,)),
        ],
    )
    assert all(t.hands == 0 and t.subjects == 0 for t in counted(state).values())


def test_s129_4_a_session_no_launch_line_started_is_one_hand_without_subjects_and_a_started_one_counts_once(
    tmp_path: Path,
) -> None:
    state = gate(
        tmp_path,
        [line(at(60), "LAUNCH", "s1", "ISSUES NEW romamo/demo", (12,))],
        [
            ended("s1", "ISSUES NEW romamo/demo", at(59)),
            ended("s0", "ISSUES UNBLOCKED romamo/demo", at(120)),  # its LAUNCH line predates #2340's launches
            ended("old", "ISSUES UNBLOCKED romamo/demo", SINCE - dt.timedelta(hours=1)),  # before the window
        ],
    )
    rows = counted(state)
    assert rows["NEW"] == state_counts.Tally(hands=1, subjects=1)
    assert rows["UNBLOCKED"] == state_counts.Tally(hands=1, bare=1)


# -- S-129-5: reads ---------------------------------------------------------------------------------


def test_s129_5_reads_count_the_lines_whose_states_have_it_with_the_largest_count(tmp_path: Path) -> None:
    state = gate(
        tmp_path,
        [
            line(at(50), "QUIET", states={"NEW": 3, "BLOCKED": 12}),
            line(at(40), "QUIET"),
            line(at(30), "QUIET", states={"NEW": 5}),
        ],
    )
    snapshot(state, at(5), "NEW", "NEW", "TRIAGED")  # a states line in the window: no sample
    rows = counted(state)
    assert rows["NEW"] == state_counts.Tally(reads=2, peak=5)
    assert rows["BLOCKED"] == state_counts.Tally(reads=1, peak=12)
    assert "TRIAGED" not in rows
    assert state_counts.count(REPO, state, SINCE, NOW).sample is None


def test_s129_5_without_a_states_line_the_snapshot_is_one_sample_marked_in_the_table(tmp_path: Path) -> None:
    state = gate(tmp_path, [line(at(50), "QUIET"), line(SINCE - dt.timedelta(hours=2), "QUIET", states={"NEW": 9})])
    snapshot(state, at(5), "NEW", "NEW", "TRIAGED")
    found = state_counts.count(REPO, state, SINCE, NOW)
    assert found.sample == at(5)
    assert found.rows["NEW"] == state_counts.Tally(reads=1, peak=2)
    assert found.rows["TRIAGED"] == state_counts.Tally(reads=1, peak=1)
    text = state_counts.report(state_counts.Window.parse("30d"), NOW, [(REPO, state)]).text()
    [new] = [row for row in text.splitlines() if row.startswith("NEW ")]
    assert new.endswith(f"{REPO} (one sample at 2026-12-12 09:10 UTC)")
    assert "secret" not in text and "a note" not in text


# -- S-129-6: the window ----------------------------------------------------------------------------


def test_s129_6_a_window_above_30_days_exits_2_naming_the_retention_and_the_default_is_30_days(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for text in ("31d", "721h", "99999999999d", "1" * 5000 + "d"):  # too long for a timedelta, then for int()
        with pytest.raises(ReleaseError, match=r"retention: ticks.jsonl and sessions.jsonl keep 30 days \(D-122\)"):
            state_counts.Window.parse(text)
    for text in ("today", "1٠d"):  # the last a non-ASCII digit, never read as 10 days
        with pytest.raises(ReleaseError, match="<N>d or <N>h"):
            state_counts.Window.parse(text)
    assert state_counts.Window.parse("720h").span == history.RETENTION
    assert state_counts.Window.parse("1h").span == dt.timedelta(hours=1)
    home = with_job(tmp_path, checkout(tmp_path))
    with pytest.raises(ReleaseError, match="retention"):
        main(["states", "--since", "31d"], home=home, now=NOW)
    assert capsys.readouterr().out == ""
    assert main(["states"], home=home, now=NOW) == 0
    assert capsys.readouterr().out.startswith("states over 30d, 2026-11-12 09:15 UTC to 2026-12-12 09:15 UTC\n")


def test_s129_6_the_report_names_each_repos_first_and_last_counted_record(tmp_path: Path) -> None:
    state = gate(
        tmp_path / "a",
        [
            line(SINCE - dt.timedelta(hours=1), "QUIET"),
            line(at(600), "QUIET"),
            line(at(100), "LAUNCH", "s1", "ISSUES NEW o/r"),
        ],
        [ended("s9", "ISSUES NEW o/r", at(30))],
    )
    empty = gate(tmp_path / "b", [])
    other = RepoName("romamo/quiet")
    text = state_counts.report(state_counts.Window.parse("30d"), NOW, [(REPO, state), (other, empty)]).text()
    assert f"{REPO}: records 2026-12-11 23:15 UTC to 2026-12-12 08:45 UTC\n" in text
    assert f"{other}: no record in the window\n" in text


# -- S-129-7: a repo with no records here ----------------------------------------------------------


def checkout(tmp_path: Path) -> Path:
    """A git checkout whose gate state directory holds a journal"""
    top = tmp_path / "checkout"
    top.mkdir()
    subprocess.run(["git", "init", "-q", str(top)], check=True)
    state = state_dir(Git(top))
    gate(state, [line(at(60), "LAUNCH", "s1", "ISSUES NEW romamo/demo", (12,), states={"NEW": 4})])
    return top


def with_job(tmp_path: Path, top: Path, repo: str = str(REPO)) -> Path:
    home = tmp_path / "home"
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    job = {"Label": label(repo), "ProgramArguments": ["uvx", "shipmill", "gate", repo], "WorkingDirectory": str(top)}
    (agents / f"{label(repo)}.plist").write_bytes(plistlib.dumps(job))
    return home


def test_s129_7_a_named_repo_without_a_gate_state_directory_here_is_listed_and_counted_nowhere(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    top = checkout(tmp_path)
    home = with_job(tmp_path, top)
    gone = "romamo/moved"
    with_job(tmp_path, tmp_path / "no-checkout", gone)  # its job's checkout is gone
    fleet = tmp_path / "fleet.toml"
    fleet.write_text(f'[[repos]]\nrepo = "{gone}"\n', encoding="utf-8")
    assert main(["states", "--repo", OTHER, "--fleet", str(fleet), "--host"], home=home, now=NOW) == 0
    out = capsys.readouterr().out
    assert f"no records on this host: {OTHER}, {gone}\n" in out
    assert f"{REPO}: records" in out and out.count(OTHER) == 1 and out.count(gone) == 1
    table = out.split("\n\n", 1)[1]
    assert OTHER not in table and gone not in table
    [new] = [row for row in table.splitlines() if row.startswith("NEW ")]
    assert new.split()[1:] == ["1", "0", "1", "1", "4", str(REPO)]
    assert str(tmp_path) not in out  # no path reaches the output


def test_s129_7_a_gate_job_whose_checkout_is_no_git_checkout_is_listed_and_counted_nowhere(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its gate has no state directory here, so it reads as one whose checkout is gone, never as
    a bare git error for the whole command"""
    plain = tmp_path / "plain"
    plain.mkdir()
    home = with_job(tmp_path, checkout(tmp_path))
    with_job(tmp_path, plain, OTHER)
    assert main(["states"], home=home, now=NOW) == 0
    out = capsys.readouterr().out
    assert f"no records on this host: {OTHER}\n" in out and f"{REPO}: records" in out


def test_s129_7_no_repo_to_read_exits_2(tmp_path: Path) -> None:
    with pytest.raises(ReleaseError, match="no repo to read"):
        main(["states"], home=tmp_path / "home", now=NOW)


# -- S-129-8: every row ------------------------------------------------------------------------------


def test_s129_8_the_table_has_a_row_for_every_triage_state_and_tier_6_kind_zero_ones_showing_0(
    tmp_path: Path,
) -> None:
    state = gate(tmp_path, [line(at(10), "LAUNCH", "s1", "ISSUES NEW romamo/demo", (1,))])
    text = state_counts.report(state_counts.Window.parse("30d"), NOW, [(REPO, state)]).text()
    table = text.split("\n\n", 1)[1].splitlines()
    assert table[0].split()[:2] == ["STATE", "HANDS"]
    shown = [row.split()[0] for row in table[1:]]
    names = list(triage_states.states())
    assert shown[: len(names)] == names and len(names) == 38  # triage_state.py's own table, its order
    assert set(shown) >= {k.removeprefix("ISSUES ") for k in TIERS[6]}
    assert len(shown) == len(set(shown))
    [unsplit] = [row for row in table[1:] if row.startswith("SPEC_UNSPLIT ")]
    assert unsplit.split()[1:] == ["0", "0", "0", "0", "0", "-"]


# -- S-129-9: --json holds counts alone ------------------------------------------------------------

SECRET = 4242  # an issue number, a session id's digits: in the journals, never in --json


def leaky(tmp_path: Path) -> Path:
    """A home whose gate's journals and snapshot hold issue numbers, titles, notes, session ids and
    item text, and a second repo with no records here"""
    top = checkout(tmp_path)
    state = state_dir(Git(top))
    gate(
        state,
        [
            line(
                at(40),
                "LAUNCH",
                f"sess-{SECRET}",
                f"ISSUES REVISIT romamo/demo #{SECRET} secret title",
                (SECRET, 7),
                launches=[
                    {"session": f"sess-{SECRET}", "item": f"ISSUES REVISIT romamo/demo #{SECRET}"},
                    {"session": "sess-other", "item": f"VETOED #{SECRET}"},
                ],
            ),
            line(at(30), "UNCHANGED", None, f"ISSUES NEW #{SECRET}", (SECRET,), states={"NEW": 2, "BLOCKED": 1}),
        ],
        [ended("sess-old", f"ISSUES UNBLOCKED romamo/demo #{SECRET}", at(300))],
    )
    snapshot(state, at(5), "NEW", "TRIAGED")
    return with_job(tmp_path, top)


def walk(value: object, at: str = "") -> Iterator[tuple[str, object]]:
    """Every key path and leaf value of a JSON document"""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from walk(inner, f"{at}.{key}")
    elif isinstance(value, list):
        for inner in value:
            yield from walk(inner, f"{at}[]")
    else:
        yield at, value


def test_s129_9_json_holds_only_repo_and_host_names_windows_and_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = leaky(tmp_path)
    assert main(["states", "--json", "--repo", OTHER, "--host"], home=home, now=NOW) == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    host = str(state_counts.Host.local())
    kinds = {"NEW", "REVISIT", "VETOED", "UNBLOCKED", "BLOCKED"}
    times = {"since", "until", "first", "last"}
    for path, value in walk(data):
        leaf = path.rsplit(".", 1)[-1]
        if path in (".sources[].host",):
            assert value == host
        elif path == ".sources[].window":
            assert value == "30d"
        elif path in (".sources[].repos[].repo", ".sources[].missing[]"):
            assert value in (str(REPO), OTHER)
        elif path.startswith(".sources[].repos[].kinds."):
            kind, key = path.removeprefix(".sources[].repos[].kinds.").split(".")
            assert kind in kinds and key in state_counts.TALLY_KEYS
            assert isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 10
        elif path.rsplit(".", 1)[0] == ".sources[]" and leaf in times:
            assert isinstance(value, str) and dt.datetime.fromisoformat(value).tzinfo is not None
        elif path.rsplit(".", 1)[0] == ".sources[].repos[]" and leaf in {*times, "sample"}:
            assert value is None or (isinstance(value, str) and dt.datetime.fromisoformat(value).tzinfo is not None)
        else:
            raise AssertionError(f"--json wrote {path} = {value!r}")
    assert str(SECRET) not in out and "sess" not in out and "secret" not in out and "a note" not in out
    assert str(tmp_path) not in out and "#" not in out and "/" not in out.replace(str(REPO), "").replace(OTHER, "")
    [source] = data["sources"]
    assert source["missing"] == [OTHER] and source["since"] == SINCE.isoformat() and source["until"] == NOW.isoformat()
    [repo] = source["repos"]
    assert repo["sample"] is None  # a states line in the window: no sample
    assert repo["kinds"]["REVISIT"] == {"hands": 1, "no_subjects": 0, "subjects": 2, "reads": 0, "peak": 0}
    assert repo["kinds"]["VETOED"] == {"hands": 1, "no_subjects": 1, "subjects": 0, "reads": 0, "peak": 0}
    assert repo["kinds"]["NEW"] == {"hands": 1, "no_subjects": 0, "subjects": 1, "reads": 2, "peak": 4}


def test_s129_9_json_refuses_a_row_named_by_no_kind(tmp_path: Path) -> None:
    """A row is named by its kind, and anything else might be an item's text, so it never prints"""
    state = gate(tmp_path, [line(at(10), "LAUNCH", "s1", f"#{SECRET} secret", (SECRET,))])
    found = state_counts.report(state_counts.Window.parse("30d"), NOW, [(REPO, state)], state_counts.Host("mac-a"))
    with pytest.raises(ReleaseError, match="no kind name"):
        found.json()


# -- S-129-10: --add sums another host's --json ----------------------------------------------------

ELSEWHERE = state_counts.Host("mac-b")


def other_host(tmp_path: Path) -> Path:
    """mac-b's --json output: the same repo, its gate moved there inside the window, and a repo
    counted only there"""
    moved = gate(
        tmp_path / "b" / "demo",
        [
            line(at(2000), "LAUNCH", "b1", "ISSUES NEW romamo/demo", (3, 4), states={"NEW": 9}),
            line(at(1900), "LAUNCH", "b2", "ISSUES REVISIT romamo/demo"),
        ],
    )
    only = gate(tmp_path / "b" / "only", [], [ended("b3", "ISSUES UNBLOCKED o/r", at(500))])
    snapshot(only, at(600), "NEW")
    there = state_counts.report(
        state_counts.Window.parse("30d"),
        NOW - dt.timedelta(hours=1),
        [(RepoName("ROMAMO/demo"), moved), (RepoName("romamo/only"), only), (RepoName("romamo/gone"), None)],
        ELSEWHERE,
    )
    path = tmp_path / "mac-b.json"
    path.write_text(there.json(), encoding="utf-8")
    return path


def test_s129_10_add_sums_another_hosts_json_into_the_table_naming_both_hosts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = with_job(tmp_path, checkout(tmp_path))  # here: NEW 1 hand, 1 subject, 1 read of 4
    added = other_host(tmp_path)
    here = state_counts.Host.local()
    assert main(["states", "--add", str(added)], home=home, now=NOW) == 0
    out = capsys.readouterr().out
    head, table = out.split("\n\n", 1)
    assert "\nadded from mac-b: states over 30d, 2026-11-12 08:15 UTC to 2026-12-12 08:15 UTC\n" in head
    assert f"\n{REPO} (on {here}, mac-b): records 2026-12-10 23:55 UTC to 2026-12-12 08:15 UTC\n" in head
    assert "\nromamo/only (on mac-b): records 2026-12-12 00:55 UTC to 2026-12-12 00:55 UTC; reads from" in head
    assert head.endswith("\nno records on mac-b: romamo/gone") and "this host" not in head
    rows = {row.split()[0]: row for row in table.splitlines()[1:]}
    assert rows["NEW"].split()[1:6] == ["2", "0", "3", "3", "9"]  # hands, bare, subjects, reads, peak summed
    sampled = "romamo/only (on mac-b) (one sample on mac-b at 2026-12-11 23:15 UTC)"
    assert rows["NEW"].endswith(f"{REPO} (on {here}, mac-b), {sampled}")
    assert rows["REVISIT"].split()[1:6] == ["1", "1", "0", "0", "0"]
    assert rows["UNBLOCKED"].split()[1:6] == ["1", "1", "0", "0", "0"]
    assert main(["states", "--json", "--add", str(added)], home=home, now=NOW) == 0  # each host apart
    both = tmp_path / "both.json"
    both.write_text(capsys.readouterr().out, encoding="utf-8")
    assert [str(s.host) for s in state_counts.load(both)] == [str(here), "mac-b"]


VALID = {
    "sources": [
        {
            "host": "mac-b",
            "window": "1d",
            "since": "2026-12-11T09:15:00+00:00",
            "until": "2026-12-12T09:15:00+00:00",
            "repos": [
                {
                    "repo": "romamo/demo",
                    "first": "2026-12-11T10:00:00+00:00",
                    "last": "2026-12-12T09:00:00+00:00",
                    "sample": None,
                    "kinds": {"NEW": {"hands": 2, "no_subjects": 1, "subjects": 3, "reads": 1, "peak": 4}},
                }
            ],
            "missing": ["romamo/gone"],
        }
    ]
}


def broken(change: Callable[[dict[str, Any]], object]) -> str:
    data = json.loads(json.dumps(VALID))
    change(data)
    return json.dumps(data)


def kind(data: dict[str, Any]) -> dict[str, Any]:
    tally: dict[str, Any] = data["sources"][0]["repos"][0]["kinds"]["NEW"]
    return tally


BROKEN: dict[str, str | bytes] = {
    "not JSON": "{not json",
    "not UTF-8": b'{"sources": "\xff"}',
    "nested past the parser's depth": '{"sources": ' + "[" * 100_000 + "]" * 100_000 + "}",
    "a list": "[]",
    "a key twice": '{"sources": [], "sources": []}',
    "another top key": broken(lambda d: d.update(more=1)),
    "no sources": broken(lambda d: d.update(sources=[])),
    "a source without its host": broken(lambda d: d["sources"][0].pop("host")),
    "a repo with a title": broken(lambda d: d["sources"][0]["repos"][0].update(title="secret")),
    "a tally with a session": broken(lambda d: kind(d).update(session="s1")),
    "a count as a string": broken(lambda d: kind(d).update(hands="2")),
    "a count as a bool": broken(lambda d: kind(d).update(reads=True)),
    "a count as a float": broken(lambda d: kind(d).update(peak=4.0)),
    "a negative count": broken(lambda d: kind(d).update(subjects=-1)),
    "more bare hands than hands": broken(lambda d: kind(d).update(no_subjects=3)),
    "a kind named by an issue": broken(lambda d: d["sources"][0]["repos"][0].update(kinds={"#12": kind(d)})),
    "a host that is a path": broken(lambda d: d["sources"][0].update(host="/Users/me")),
    "a window past retention": broken(lambda d: d["sources"][0].update(window="31d")),
    "a window its times disagree with": broken(lambda d: d["sources"][0].update(window="2d")),
    "a time without its offset": broken(lambda d: d["sources"][0].update(until="2026-12-12T09:15:00")),
    "a record outside the window": broken(
        lambda d: d["sources"][0]["repos"][0].update(first="2026-12-01T00:00:00+00:00")
    ),
    "a repo that is no owner/name": broken(lambda d: d["sources"][0]["repos"][0].update(repo="demo")),
    "a repo name ending in a newline": broken(lambda d: d["sources"][0]["repos"][0].update(repo="romamo/demo\n")),
    "a repo twice": broken(lambda d: d["sources"][0].update(missing=["romamo/demo"])),
    "a host twice": broken(lambda d: d["sources"].append(d["sources"][0])),
}


@pytest.mark.parametrize("text", BROKEN.values(), ids=BROKEN.keys())
def test_s129_10_an_add_file_that_isnt_json_output_exits_2_naming_it_and_prints_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str | bytes
) -> None:
    home = with_job(tmp_path, checkout(tmp_path))
    good = tmp_path / "good.json"
    good.write_text(json.dumps(VALID), encoding="utf-8")
    assert [s.host for s in state_counts.load(good)] == [ELSEWHERE]
    bad = tmp_path / "bad.json"
    bad.write_bytes(text if isinstance(text, bytes) else text.encode())
    for args in (["--add", str(bad)], ["--add", str(good), "--add", str(bad), "--json"]):
        with pytest.raises(
            ReleaseError, match=rf"--add {re.escape(str(bad))} is not the states command's --json output: "
        ):
            main(["states", *args], home=home, now=NOW)
        assert capsys.readouterr().out == ""


def test_s129_10_an_add_file_of_a_host_already_counted_or_missing_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    home = with_job(tmp_path, checkout(tmp_path))
    good = tmp_path / "good.json"
    good.write_text(json.dumps(VALID), encoding="utf-8")
    with pytest.raises(ReleaseError, match=rf"--add {good}: host mac-b is counted already"):
        main(["states", "--add", str(good), "--add", str(good)], home=home, now=NOW)
    with pytest.raises(ReleaseError, match=rf"--add {tmp_path / 'none.json'}: no such file"):
        main(["states", "--add", str(tmp_path / "none.json")], home=home, now=NOW)
    locked = tmp_path / "locked.json"
    locked.write_text(json.dumps(VALID), encoding="utf-8")
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):  # root reads it anyway
            pytest.skip("this user reads a file without read permission")
        with pytest.raises(ReleaseError, match=rf"--add {re.escape(str(locked))} can't be read"):
            main(["states", "--add", str(locked)], home=home, now=NOW)
    finally:
        locked.chmod(0o600)
    assert capsys.readouterr().out == ""


def test_s129_10_add_alone_sums_on_a_host_without_a_gate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "good.json"
    good.write_text(json.dumps(VALID), encoding="utf-8")
    assert main(["states", "--add", str(good)], home=tmp_path / "home", now=NOW) == 0
    out = capsys.readouterr().out
    assert "\nromamo/demo (on mac-b): records" in out and "\nno records on mac-b: romamo/gone\n" in out


def test_s129_11_json_and_add_write_no_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    home = with_job(tmp_path, checkout(tmp_path))
    added = other_host(tmp_path)
    before = tree(tmp_path)
    assert main(["states", "--json", "--add", str(added)], home=home, now=NOW) == 0
    assert main(["states", "--add", str(added)], home=home, now=NOW) == 0
    assert capsys.readouterr().out and tree(tmp_path) == before


# -- S-129-11: malformed lines, no write, no GitHub --------------------------------------------------


@pytest.mark.parametrize("journal", [history.TICKS, history.SESSIONS_JOURNAL])
def test_s129_11_a_malformed_journal_line_exits_2_naming_its_file_and_line_and_prints_no_table(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], journal: str
) -> None:
    top = checkout(tmp_path)
    home = with_job(tmp_path, top)
    path = state_dir(Git(top)) / journal
    if journal == history.SESSIONS_JOURNAL:
        history.append(path, ended("s1", "ISSUES NEW romamo/demo", at(50)))
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")
    expected = 2
    with pytest.raises(ReleaseError, match=rf"{journal} line {expected} is malformed"):
        main(["states"], home=home, now=NOW)
    assert capsys.readouterr().out == ""


class Refused:
    """Every GitHub seam main takes: any call fails the test"""

    def __call__(self, *args: object, **kwargs: object) -> object:
        raise AssertionError(f"states reached GitHub: {args}")

    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"states reached GitHub: {name}")


def tree(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(root.rglob("*")) if p.is_file()}


def test_s129_11_states_writes_no_file_and_makes_no_github_request(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    top = checkout(tmp_path)
    home = with_job(tmp_path, top)
    snapshot(state_dir(Git(top)), at(5), "NEW")
    before = tree(tmp_path)
    no = Refused()
    code = main(
        ["states", "--repo", OTHER, "--host"],
        home=home,
        now=NOW,
        api=no,  # type: ignore[arg-type]
        state=no,  # type: ignore[arg-type]
        github=no,  # type: ignore[arg-type]
        gh_runner=no,  # type: ignore[arg-type]
        gh_capture=no,  # type: ignore[arg-type]
        read_runner=no,  # type: ignore[arg-type]
        claims=no,  # type: ignore[arg-type]
        login=no,  # type: ignore[arg-type]
    )
    assert code == 0 and "NEW " in capsys.readouterr().out
    assert tree(tmp_path) == before
