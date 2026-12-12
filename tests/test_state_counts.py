"""Spec 129: `shipmill states`, how often each triage state is handed and read, from the records
each gate keeps in its state directory on this host"""

import datetime as dt
import json
import plistlib
import subprocess
from collections.abc import Sequence
from pathlib import Path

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
    assert shown[: len(names)] == names and len(names) == 36  # triage_state.py's own table, its order
    assert set(shown) >= {k.removeprefix("ISSUES ") for k in TIERS[6]}
    assert len(shown) == len(set(shown))
    [unsplit] = [row for row in table[1:] if row.startswith("SPEC_UNSPLIT ")]
    assert unsplit.split()[1:] == ["0", "0", "0", "0", "0", "-"]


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
