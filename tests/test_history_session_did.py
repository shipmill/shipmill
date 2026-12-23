"""Spec 138, part 1 and 2: what each session did in the gate's record. The headless prompt asks
for a first line saying it, sessions.jsonl keeps it as summary with the numbers the session's
`shipmill gh` writes touched, and `shipmill history` prints both, one line per session a LAUNCH
tick started"""

import datetime as dt
import json
from pathlib import Path

import pytest

from shipmill import history
from shipmill.commands import history as command
from shipmill.errors import ReleaseError
from shipmill.gate import gh_writes, headless_paragraph, history_step, session_touched

from .host_commands import main
from .test_gate import FakeClaude
from .test_gate_prune import GATE, REPO, repo, tick
from .test_history import LATER, NOW, ends, gate_state, launch_line, own_state, quiet, show, write_log
from .test_worktrees import Checkout

__all__ = ["repo"]  # the fixture, imported for the tests below

OK = {"type": "result", "subtype": "success", "is_error": False}
TEXT_KEYS = ("session", "item", "launched", "ended", "seconds", "subtype", "cost_usd")


def use(call: str, command: str) -> dict[str, object]:
    block = {"type": "tool_use", "id": call, "name": "Bash", "input": {"command": command}}
    return {"type": "assistant", "message": {"content": [block]}}


def answer(call: str, text: object = "", error: bool = False) -> dict[str, object]:
    """A tool_result answering call, its content text or a list of text items"""
    block = {"type": "tool_result", "tool_use_id": call, "content": text, "is_error": error}
    return {"type": "user", "message": {"content": [block]}}


def touched(tmp_path: Path, *events: dict[str, object]) -> tuple[int, ...]:
    log = write_log(tmp_path, "abc", {"type": "system", "subtype": "init"}, *events, OK)
    return session_touched(log, "abc", REPO)


# -- S-138-1: the prompt asks for the line -------------------------------------------------------


def test_s138_1_the_headless_paragraph_asks_for_a_first_line_naming_each_item_and_ends_with_s062_11() -> None:
    paragraph = headless_paragraph("amy")
    asked = (
        " Start your final message with one line saying what you did, naming each item by #N (for example"
        " `Landed #2522; fixed and pushed #2540, #2541; asked nothing`)."
    )
    last = (
        " Before you end, every request to @amy in your final message is an issue or a needs-decision question"
        " on GitHub."
    )
    assert paragraph.endswith(asked + last)
    product = headless_paragraph("amy", "uvx shipmill==1.0.0 gh --product")
    assert product.endswith(asked + last) and "--product" in product


# -- S-138-2: summary -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "summary"),
    [
        ("Landed #2522; fixed #2540\n\nDetails follow", "Landed #2522; fixed #2540"),
        ("\n  \n## Landed   #12\tand #13\n", "Landed #12 and #13"),
        ("> quoted #4", "quoted #4"),
        ("- listed #5", "listed #5"),
        ("* starred #6", "starred #6"),
        ("-- not a marker", "-- not a marker"),
        ("- - one marker only", "- one marker only"),
        ("bell\x07 and\x9b csi", "bell and csi"),
        ("Landed \x1b #12 \x00 and #13", "Landed #12 and #13"),  # a control char between spaces leaves one
        ("", None),
        ("\n \t\n", None),
        ("x" * 200, "x" * 200),
        ("y" * 201, "y" * 199 + "…"),
    ],
)
def test_s138_2_summary_is_the_first_line_cleaned_and_cut(text: str, summary: str | None) -> None:
    assert history.summary_of(text) == summary


def test_s138_2_a_sessions_line_carries_its_last_results_first_line(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW - dt.timedelta(minutes=30)))
    first = OK | {"result": "an earlier turn"}
    write_log(tmp_path, "abc", first, {"type": "user"}, OK | {"result": "# Landed #12\nthen more"}, written=NOW)
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None, repo=REPO) is None
    [end] = ends(tmp_path)
    assert end["summary"] == "Landed #12"


@pytest.mark.parametrize("events", [[{"type": "system", "subtype": "init"}], [OK], [OK | {"result": " \n"}]])
def test_s138_2_no_result_or_an_empty_text_is_a_null_summary(tmp_path: Path, events: list[dict[str, object]]) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW - dt.timedelta(minutes=30)))
    write_log(tmp_path, "abc", *events, written=NOW)
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None, repo=REPO) is None
    [end] = ends(tmp_path)
    assert end["summary"] is None


@pytest.mark.parametrize("said", [["Landed #12"], 7, None])
def test_s138_2_a_result_that_is_not_a_string_is_the_ticks_history_error(tmp_path: Path, said: object) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW - dt.timedelta(hours=1)))
    write_log(tmp_path, "abc", OK | {"result": said})
    record, decision = quiet()
    error = history_step(tmp_path, record, LATER, decision, None, repo=REPO)
    assert error is not None and "a result's result must be a string" in error
    assert ends(tmp_path) == []


# -- S-138-3: touched ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "numbers"),
    [
        ("shipmill gh issue comment 12 --body-file tmp/c.md", [12]),
        ("uvx shipmill==0.293.1 gh pr merge 7 --squash", [7]),
        ("uvx --from shipmill==0.293.1 shipmill gh pr review --approve 8", [8]),
        ("uvx shipmill==0.293.1 gh pr edit 9 -R romamo/demo --add-label x", [9]),
        ("uvx shipmill==0.293.1 gh pr ready 9 --repo=github.com/Romamo/Demo", [9]),
        (f"shipmill gh issue close https://github.com/{REPO}/issues/31", [31]),
        ("shipmill gh issue edit 3 && uvx shipmill==1.0 gh issue reopen 4; shipmill gh pr close 5", [3, 4, 5]),
        ('shipmill gh issue comment 12 --body "fixed; shipmill gh issue close 99"', [12]),
        ("shipmill gh issue comment 12 --body-file - <<'EOF'\nshipmill gh issue close 99\nEOF", [12]),
        ("shipmill gh issue view 12", []),  # a read verb
        ("shipmill gh pr checks 12", []),
        ("shipmill gh issue comment 12 -R other/repo", []),  # another repo
        ("shipmill gh pr merge 12 --repo other/repo", []),
        ("shipmill gh issue close https://github.com/other/repo/issues/31", []),
        ("gh issue comment 12", []),  # plain gh is no shipmill gh write
        ("shipmill gh api repos/romamo/demo/issues/12/comments -f body=x", []),
        ("shipmill gh pr merge my-branch", []),  # names no number
    ],
)
def test_s138_3_the_writes_a_command_runs_on_the_gates_repo(command: str, numbers: list[int]) -> None:
    assert [w.number for w in gh_writes(command, REPO)] == numbers


def test_s138_3_touched_is_the_successful_writes_numbers_and_the_created_urls_ascending(tmp_path: Path) -> None:
    found = touched(
        tmp_path,
        use("a", "uvx shipmill==0.293.1 gh pr comment 40 --status --body-file tmp/s.md"),
        answer("a", "https://github.com/romamo/demo/pull/40#issuecomment-1"),
        use("b", "shipmill gh issue comment 12 --body-file tmp/c.md"),
        answer("b"),
        use("c", "uvx shipmill==0.293.1 gh issue create --title t --body-file tmp/i.md"),
        answer("c", f"https://github.com/{REPO}/issues/77\n"),
        use("d", "uvx shipmill==0.293.1 gh pr create --title t --body-file tmp/p.md"),
        answer("d", [{"type": "text", "text": f"https://github.com/{REPO}/pull/78"}]),
        use("e", "shipmill gh issue comment 12 --body-file tmp/again.md"),
        answer("e"),
    )
    assert found == (12, 40, 77, 78)


def test_s138_3_a_failed_call_a_read_and_another_repo_add_none(tmp_path: Path) -> None:
    found = touched(
        tmp_path,
        use("a", "shipmill gh pr merge 5 --squash"),
        answer("a", "merge failed", error=True),
        use("b", "shipmill gh issue view 6"),
        answer("b", "title: x"),
        use("c", "shipmill gh issue comment 7 -R other/repo --body x"),
        answer("c"),
        use("d", "shipmill gh issue create -R other/repo --title t"),
        answer("d", "https://github.com/other/repo/issues/8"),
        use("e", "shipmill gh pr create --title t"),
        answer("e", "https://github.com/other/repo/pull/9"),  # prints no URL of the gate's repo
        use("f", "shipmill gh issue close 10"),  # never answered: the session stopped during it
    )
    assert found == ()


def test_s138_3_touched_is_empty_with_no_write_and_null_with_no_log(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, launch_line("abc", NOW - dt.timedelta(minutes=30)))
    history.append(tmp_path / history.TICKS, launch_line("gone", NOW - dt.timedelta(minutes=20)))
    write_log(tmp_path, "abc", use("a", "git status"), answer("a", "clean"), OK, written=NOW)
    record, decision = quiet()
    assert history_step(tmp_path, record, LATER, decision, None, repo=REPO) is None
    assert {e["session"]: e["touched"] for e in ends(tmp_path)} == {"abc": [], "gone": None}


def test_s138_3_a_malformed_tool_result_fails_naming_the_log(tmp_path: Path) -> None:
    bad: dict[str, object] = {
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "a", "is_error": "no"}]},
    }
    with pytest.raises(ReleaseError, match="is malformed"):
        touched(tmp_path, use("a", "shipmill gh issue close 3"), bad)


def test_s138_3_a_gate_tick_records_its_repos_touched_numbers(repo: Checkout) -> None:
    """The gate passes its own repo to the end step"""
    state = gate_state(repo)
    now = dt.datetime.now(dt.UTC)
    history.append(state / history.TICKS, launch_line("abc", now - dt.timedelta(minutes=30)))
    write_log(
        state,
        "abc",
        use("a", "uvx shipmill==0.293.1 gh issue comment 12 --body-file tmp/c.md"),
        answer("a"),
        OK | {"result": "Commented on #12"},
        written=now - dt.timedelta(minutes=1),
    )
    decision, *_ = tick(repo, FakeClaude(), findings=())
    assert decision.history_error is None
    [end] = ends(state)
    assert (end["summary"], end["touched"]) == ("Commented on #12", [12])


# -- S-138-4: lines written before ------------------------------------------------------------------


def session_line(**more: object) -> dict[str, object]:
    end = history.SessionEnd("abc", "ISSUES NEW #5", NOW, LATER, 40, "success", 1.0, "ok", False)
    return {k: v for k, v in end.record().items() if k in TEXT_KEYS or k in ("end", "is_error")} | more


def test_s138_4_a_line_without_summary_and_touched_reads_as_both_null(tmp_path: Path) -> None:
    path = tmp_path / history.SESSIONS_JOURNAL
    history.append(path, session_line())
    found = history.load_sessions(path)["abc"]
    assert (found.summary, found.touched) == (None, None)
    history.append(path, session_line(session="new", summary="Landed #5", touched=[5, 9]))
    new = history.load_sessions(path)["new"]
    assert (new.summary, new.touched) == ("Landed #5", (5, 9))


@pytest.mark.parametrize(
    "more",
    [
        {"summary": "Landed #5"},
        {"touched": [5]},
        {"summary": 5, "touched": []},
        {"summary": None, "touched": "5"},
        {"summary": None, "touched": [9, 5]},
        {"summary": None, "touched": [5, 5]},
        {"summary": None, "touched": [True]},
    ],
)
def test_s138_4_a_line_with_only_one_of_them_or_a_wrong_type_fails_naming_it(
    tmp_path: Path, more: dict[str, object]
) -> None:
    path = tmp_path / history.SESSIONS_JOURNAL
    history.append(path, session_line())
    history.append(path, session_line(session="new", **more))
    with pytest.raises(ReleaseError, match="line 2 is malformed"):
        history.load_sessions(path)


# -- S-138-5, S-138-6: shipmill history -------------------------------------------------------------


def end_line(state: Path, session: str, item: str, summary: str | None, numbers: tuple[int, ...] | None) -> None:
    after = NOW + dt.timedelta(minutes=22)
    end = history.SessionEnd(session, item, NOW, after, 1320, "success", 15.7, "ok", False, summary, numbers)
    history.append(state / history.SESSIONS_JOURNAL, end.record())


def test_s138_5_history_ends_a_session_with_its_summary_and_the_numbers_it_wasnt_handed(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    findings = [{"kind": "PRS_OPEN", "numbers": [2507, 2517, 2522]}]
    history.append(state / history.TICKS, launch_line("abc", NOW, f"PRS_OPEN {REPO}") | {"findings": findings})
    end_line(state, "abc", f"PRS_OPEN {REPO}", "Landed #2522; fixed #2540", (2522, 2526, 2540))
    assert show(repo, "--since", NOW.isoformat()) == 0
    [printed] = capsys.readouterr().out.splitlines()
    assert printed.endswith(
        f"LAUNCH PRS_OPEN {REPO} #2507 #2517 #2522: session abc, ended {history.utc(NOW + dt.timedelta(minutes=22))}"
        " after 22 min, ok, $15.70: Landed #2522; fixed #2540; also #2526 #2540"
    )


def test_s138_5_a_session_with_no_summary_and_nothing_more_touched_reads_as_before(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    history.append(state / history.TICKS, launch_line("abc", NOW, "LAND_DUE #12"))
    end_line(state, "abc", "LAND_DUE #12", None, (12,))
    assert show(repo, "--since", NOW.isoformat()) == 0
    [printed] = capsys.readouterr().out.splitlines()
    assert printed.endswith("after 22 min, ok, $15.70")


def test_s138_6_a_launch_of_several_sessions_prints_a_line_each_and_json_gives_session_ends(
    repo: Checkout, capsys: pytest.CaptureFixture[str]
) -> None:
    state = gate_state(repo)
    started = [
        {"session": "abc", "item": "ISSUES NEW #5"},
        {"session": "def", "item": "PRS_OPEN #6"},
        {"session": "ghi", "item": "ISSUES DECIDED #7"},
    ]
    findings = [{"kind": "ISSUES NEW", "numbers": [5, 8]}]
    line = launch_line("abc", NOW, "ISSUES NEW #5") | {"launches": started, "findings": findings}
    history.append(state / history.TICKS, line)
    end_line(state, "abc", "ISSUES NEW #5", "Triaged #5 and #8", (5, 8))
    end_line(state, "def", "PRS_OPEN #6", "Landed #6", (6, 11))
    gate = ["--repo", str(repo.root / GATE), "history", "--since", NOW.isoformat()]
    assert main(gate, environ=own_state(repo.root)) == 0
    first, second, third = capsys.readouterr().out.splitlines()
    span = f"{history.utc(NOW)}-{history.utc(NOW)}"
    said = f"ended {history.utc(NOW + dt.timedelta(minutes=22))} after 22 min, ok, $15.70"
    assert first == f"{span} LAUNCH ISSUES NEW #5 #8: session abc, {said}: Triaged #5 and #8"
    indent = " " * len(f"{span} LAUNCH ")
    assert second == f"{indent}PRS_OPEN #6: session def, {said}: Landed #6; also #11"
    assert third == f"{indent}ISSUES DECIDED #7: session ghi, still running or not read yet"

    assert main([*gate, "--json"], environ=own_state(repo.root)) == 0
    [tick_] = json.loads(capsys.readouterr().out)["ticks"]
    assert [e and e["session"] for e in tick_["session_ends"]] == ["abc", "def", None]
    assert tick_["session_end"] == tick_["session_ends"][0]


def test_s138_6_a_tick_that_launched_nothing_has_no_session_ends(tmp_path: Path) -> None:
    history.append(tmp_path / history.TICKS, quiet(NOW)[0].record() | {"ended": LATER.isoformat(), "session": None})
    [entry] = command.entries(tmp_path, NOW)
    assert entry.record()["session_ends"] == () and len(entry.lines()) == 1
