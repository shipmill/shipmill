"""Spec 067: triage_state.py holds a spec's build issues through its approval's veto window"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.items import item_rules
from shipmill.domain.marks import question_family
from shipmill.forge import item_facts, repo_reads

from . import items, questions, threads, triage_rules, verdicts

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
SPEC = "docs/specs/067-accepted-spec-notify.md"
BUILD = items.build(SPEC, "the acceptance criteria below.\n\n- S-067-9: ...")  # as specs split files it
APP = "shipmill-app[bot]"
UTC = dt.timezone.utc  # noqa: UP017 (the script's own spelling, Python 3.10)
# The decided comment posted at 09:00 with a 24-hour window, the pull request merged at 12:00
UNTIL = dt.datetime(2026, 11, 16, 9, tzinfo=UTC)
DECIDED = questions.decided("accepted-spec", UNTIL, "approve", to="amy")
POSTED, MERGED = "2026-11-15T09:00:00Z", "2026-11-15T12:00:00Z"


def at(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def note(body: str, when: str, who: str = "amy", association: str = "OWNER", bot: bool = False) -> dict[str, Any]:
    author = {"__typename": "Bot", "login": who.removesuffix("[bot]")} if bot else {"__typename": "User", "login": who}
    return {"body": body, "createdAt": when, "author": author, "authorAssociation": association}


def app(body: str, when: str = POSTED) -> dict[str, Any]:
    """The App's comment: GraphQL gives a Bot's login without "[bot]", and shipmill gh adds the agent marker"""
    return note(body + "\n\n<!-- shipmill:agent -->", when, APP, "NONE", bot=True)


def pull(
    number: int = 50,
    comments: list[dict[str, Any]] | None = None,
    files: tuple[str, ...] = (SPEC,),
    merged: str = MERGED,
    updated: str = MERGED,
    more_files: str | None = None,
) -> dict[str, Any]:
    """The spec pull request, each person's comment read as a session reads it (threads.typed)"""
    node = {
        "number": number,
        "mergedAt": merged,
        "updatedAt": updated,
        "files": {
            "pageInfo": {"hasNextPage": more_files is not None, "endCursor": more_files},
            "nodes": [{"path": p} for p in files],
        },
        "comments": {"nodes": [app(DECIDED)] if comments is None else comments},
    }
    return threads.read_typed(node, APP, repo="o/r")


def build_issue(number: int = 7, body: str = BUILD, triaged: bool = True) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"issue {number}",
        "body": body,
        "labels": {"nodes": []},
        "comments": {"nodes": [app(verdicts.verdict("implement"), MERGED)] if triaged else []},
        "timelineItems": {"nodes": []},
    }


class FakeGitHub:
    """Serves the decided pull requests' pages, keyed by (query name, number, cursor)"""

    def __init__(self, pages: dict[tuple[str, int | None, str | None], dict[str, Any]]) -> None:
        names = ("DECIDED_PRS_PAGE", "PR_FILES_PAGE", "PR_COMMENTS_PAGE")
        self.names = {getattr(repo_reads, n): n for n in names}
        self.pages = pages
        self.calls: list[tuple[str, int | None, str | None]] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        number, cursor = variables.get("number"), variables.get("cursor")
        assert number is None or isinstance(number, int)
        assert cursor is None or isinstance(cursor, str)
        key = (self.names[query], number, cursor)
        self.calls.append(key)
        return {"data": {"repository": self.pages[key]}}


def decided(*pulls: dict[str, Any], cursor: str | None = None) -> dict[str, Any]:
    return {"decided": {"pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": list(pulls)}}


def notes(
    repo: str,
    issues: list[dict[str, Any]],
    bot_login: str,
    now: dt.datetime,
    run: Any,
    maintainers: frozenset[str] = frozenset(),
) -> dict[int, str]:
    """Each open build issue's BLOCKED note while a veto window holds it"""
    return item_rules.window_notes(triage_rules.veto_holds(repo, issues, bot_login, now, run, maintainers))


def windows(now: str, *pulls: dict[str, Any], issues: list[dict[str, Any]] | None = None) -> Any:
    gh = FakeGitHub({("DECIDED_PRS_PAGE", None, None): decided(*pulls)})
    return notes("o/r", issues or [build_issue()], APP, at(now), gh)


def classify(item: dict[str, Any], window: str | None) -> tuple[str, str]:
    found: tuple[str, str] = triage_rules.classify_open(
        item, "Triage:", "postponed", {}, None, ("o", "r"), APP, window=window
    )
    return found


def test_s067_9_a_build_issue_waits_out_the_window_then_reads_as_without_it() -> None:
    item = build_issue()
    held = windows("2026-11-16T11:59:00Z", pull())
    assert held == {7: "veto window of #50 until 2026-11-16T12:00:00Z"}
    assert classify(item, held.get(7)) == ("BLOCKED", "veto window of #50 until 2026-11-16T12:00:00Z")
    passed = windows("2026-11-16T12:00:00Z", pull())
    assert passed == {}
    assert classify(item, passed.get(7)) == classify(item, None) == ("NEEDS_PR", "")


def test_s067_9_the_window_runs_from_the_merge_never_ending_before_until() -> None:
    # Merged at 12:00 after the 09:00 comment: veto_hours (24) from the merge, past until= 09:00
    assert windows("2026-11-16T10:00:00Z", pull())[7].endswith("until 2026-11-16T12:00:00Z")
    # Merged before the comment was posted: the window still runs to until=, the notice's own end
    early = pull(merged="2026-11-15T08:00:00Z")
    assert windows("2026-11-16T08:30:00Z", early) == {7: "veto window of #50 until 2026-11-16T09:00:00Z"}


def test_s067_9_an_untriaged_build_issue_waits_too() -> None:
    item = build_issue(triaged=False)
    held = windows("2026-11-15T13:00:00Z", pull(), issues=[item])
    assert classify(item, held.get(7))[0] == "BLOCKED"
    assert classify(item, None)[0] == "NEW"


def test_s067_9_the_note_keeps_the_other_holds() -> None:
    item = build_issue()
    # spec 160: shipmill's own build issue waits by the blocked-by relation, never a Depends on line
    item["blockedBy"] = {
        "nodes": [{"number": 3, "state": "OPEN", "stateReason": None, "repository": {"nameWithOwner": "o/r"}}]
    }
    state, said = triage_rules.classify_open(
        item,
        "Triage:",
        "postponed",
        {},
        None,
        ("o", "r"),
        APP,
        window="veto window of #50 until x",
    )
    assert (state, said) == ("BLOCKED", "veto window of #50 until x | o/r#3:open(native)")


@pytest.mark.parametrize(
    "comments",
    [
        pytest.param([], id="approved by a merge with no decided comment"),
        pytest.param(
            [app(questions.decided("interpretation", UNTIL, "x", to="amy"))],
            id="a decided comment of another zone",
        ),
        pytest.param([note(DECIDED, POSTED, "mallory", "NONE")], id="an outsider's decided comment"),
        pytest.param([note(DECIDED, POSTED, "mallory", "CONTRIBUTOR")], id="a contributor's decided comment"),
    ],
)
def test_s067_9_only_a_trusted_accepted_spec_decided_comment_holds(comments: list[dict[str, Any]]) -> None:
    assert windows("2026-11-15T13:00:00Z", pull(comments=comments)) == {}


def test_s067_9_a_maintainers_decided_comment_holds_too() -> None:
    assert 7 in windows("2026-11-15T13:00:00Z", pull(comments=[note(DECIDED, POSTED, "amy", "MEMBER")]))


def test_s067_9_only_the_build_issues_of_that_spec_wait() -> None:
    other = build_issue(8, BUILD.replace("067-accepted-spec-notify", "068-other"))
    mentions = build_issue(9, f"Follows {SPEC}, see its Behaviour.\n")  # names the spec, isn't its build issue
    later = build_issue(10, "Context first.\n\n" + BUILD)  # the build line no longer first
    held = windows("2026-11-15T13:00:00Z", pull(), issues=[build_issue(), other, mentions, later])
    assert set(held) == {7}


def test_s067_9_no_build_issue_reads_no_pull_requests() -> None:
    gh = FakeGitHub({})
    assert notes("o/r", [build_issue(body=f"Follows {SPEC}\n")], APP, at(MERGED), gh) == {}
    assert gh.calls == []


def test_s067_9_a_typed_veto_no_reading_covers_holds_past_the_window_as_unread() -> None:
    # spec 160 section 1: a trusted person's typed veto no session has read yet may be a veto, so
    # the window doesn't release; a reading of it says whether it is one
    typed = {**note("Veto: keep it in scope", "2026-11-15T15:00:00Z"), "databaseId": 77}
    unread = "veto window of #50 holds @amy's unread comment, until it is read"
    assert windows("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), typed])) == {7: unread}
    stamp = "2026-11-15T15:00:00Z"
    vetoing = {**app(threads.reading(77, stamp, repo="o/r", veto=True), "2026-11-15T16:00:00Z"), "databaseId": 78}
    assert windows("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), typed, vetoing])) == {7: "#50 vetoed by @amy"}
    plain = {**app(threads.reading(77, stamp, repo="o/r", done=True), "2026-11-15T16:00:00Z"), "databaseId": 78}
    assert windows("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), typed, plain])) == {}
    # inside the window the unread comment names itself, the window's end kept or later
    held = windows("2026-11-15T16:30:00Z", pull(comments=[app(DECIDED), typed]))
    assert held == {7: unread}


def test_s067_9_an_unanswered_veto_holds_past_the_window() -> None:
    veto = note("Veto: keep it in scope", "2026-11-15T15:00:00Z")
    vetoed = pull(comments=[app(DECIDED), veto])
    assert windows("2026-11-20T00:00:00Z", vetoed) == {7: "#50 vetoed by @amy"}
    # Taken up: the session closes the build issues; one still open reads its window again
    handled = pull(comments=[app(DECIDED), veto, app(threads.veto_handled("accepted-spec", "Reverted"))])
    assert windows("2026-11-20T00:00:00Z", handled) == {}
    assert 7 in windows("2026-11-15T16:00:00Z", handled)


def test_1482_a_maintainers_relayed_veto_holds_past_the_window() -> None:
    veto = question_family.relay_pair("o/r", by="amy", own=True, veto=True)
    relayed = app(f"{veto}\n\nRelayed by Claude Code.\nInstead: keep it in scope", "2026-11-15T15:00:00Z")
    gh = FakeGitHub({("DECIDED_PRS_PAGE", None, None): decided(pull(comments=[app(DECIDED), relayed]))})
    held = notes("o/r", [build_issue()], APP, at("2026-11-20T00:00:00Z"), gh, maintainers=frozenset({"amy"}))
    assert held == {7: "#50 vetoed by @amy"}
    # without the maintainer given (no --role flags), the relay is no veto
    assert windows("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), relayed])) == {}


@pytest.mark.parametrize(
    "veto",
    [
        pytest.param(note("veto", "2026-11-15T15:00:00Z", "mallory", "NONE"), id="an outsider's"),
        pytest.param(note("I would not veto this", "2026-11-15T15:00:00Z"), id="veto mid-comment"),
    ],
)
def test_s067_9_a_veto_that_never_counts_releases_with_the_window(veto: dict[str, Any]) -> None:
    assert windows("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), veto])) == {}


def test_s171_47_a_veto_quoting_the_agent_marker_holds_the_window_until_it_is_read() -> None:
    # where the App is set, a person's text is theirs whatever marker it quotes
    quoted = note("veto\n\n<!-- shipmill:agent -->", "2026-11-15T15:00:00Z")
    held = windows("2026-11-20T00:00:00Z", pull(comments=[app(DECIDED), quoted]))
    assert held == {7: "veto window of #50 holds @amy's unread comment, until it is read"}


def test_s067_9_a_decided_pair_past_the_first_line_is_quoted_and_holds_nothing() -> None:
    # spec 160: only the pair that opens shipmill's own text says what it is
    assert windows("2026-11-15T13:00:00Z", pull(comments=[app("Quoting it:\n" + DECIDED)])) == {}
    fenced = app("It reads:\n```\n" + DECIDED + "\n```")
    assert windows("2026-11-15T13:00:00Z", pull(comments=[fenced])) == {}


OUT_OF_WINDOW = [
    dt.datetime(2026, 11, 15, 8, tzinfo=UTC),  # before the comment
    dt.datetime(2026, 11, 15, 9, tzinfo=UTC),  # at it
    dt.datetime(2026, 11, 22, 9, 0, 1, tzinfo=UTC),  # past 168 hours after it
]


def bad_window(until: dt.datetime, *more: dict[str, Any]) -> dict[str, Any]:
    return pull(comments=[app(questions.decided("accepted-spec", until, "approve", to="amy")), *more])


@pytest.mark.parametrize("until", OUT_OF_WINDOW)
def test_s067_9_an_until_out_of_the_window_holds_that_specs_build_issues(until: dt.datetime) -> None:
    held = {
        7: f"veto window of #50 can't be read: its decided comment's until={until:%Y-%m-%dT%H:%M:%SZ} "
        "is not within 168 hours after the comment"
    }
    other = "docs/specs/068-other.md"
    issues = [build_issue(), build_issue(8, BUILD.replace(SPEC, other)), build_issue(9, "No build issue")]
    # past the until it names and past the longest window too, it never releases its own build issue
    for now in ("2026-11-15T13:00:00Z", "2026-11-23T10:00:00Z", "2026-11-28T00:00:00Z"):
        assert windows(now, bad_window(until), issues=issues) == held
        assert windows(now, bad_window(until), pull(51, files=(other,), merged=now), issues=issues).keys() == {7, 8}
    assert classify(build_issue(), held[7]) == ("BLOCKED", held[7])


def test_s067_9_an_unreadable_window_never_starts_its_build_issue() -> None:
    """The start predicate reads the hold's end, not the note: it is an hour ahead at each read"""
    gh = FakeGitHub({("DECIDED_PRS_PAGE", None, None): decided(bad_window(OUT_OF_WINDOW[0]))})
    [hold] = triage_rules.veto_holds("o/r", [build_issue()], APP, at("2026-11-28T00:00:00Z"), gh)[7]
    assert hold[:3] == (50, "2026-11-28T01:00:00Z", None)


def test_s067_9_a_veto_or_a_corrected_comment_settles_an_unreadable_window() -> None:
    veto = note("Veto: keep it in scope", "2026-11-15T15:00:00Z")
    assert windows("2026-11-20T00:00:00Z", bad_window(OUT_OF_WINDOW[0], veto)) == {7: "#50 vetoed by @amy"}
    right = bad_window(OUT_OF_WINDOW[0], app(DECIDED, "2026-11-15T10:00:00Z"))  # the newest counts
    assert windows("2026-11-15T13:00:00Z", right) == {7: "veto window of #50 until 2026-11-16T11:00:00Z"}
    assert windows("2026-11-20T00:00:00Z", right) == {}


@pytest.mark.parametrize("until", ["2026-11-16T09:00:00+02:00", "tomorrow", "2026-11-16T09:00Z"])
def test_s067_9_an_until_the_grammar_refuses_is_no_decided_comment(until: str) -> None:
    # spec 160: an until that is no YYYY-MM-DDTHH:MM:SSZ time, the minute-only spelling too, makes the
    # marker malformed, so it holds nothing (it was an exit 2, or read as the release read it)
    visible = "Decided in zone accepted-spec, open to a veto until 2026-11-16 09:00."
    body = f"{visible}\n<!-- shipmill:decided zone=accepted-spec until={until} -->\n@amy x"
    assert windows("2026-11-15T13:00:00Z", pull(comments=[app(body)])) == {}


def test_s067_9_paging_reads_every_comment_and_file_and_stops_past_14_days() -> None:
    # an outsider's chatter, owed no reading (spec 160 section 1): a trusted person's, paged
    # without the readings comment, would hold the window as unread
    chatter = [note(f"+1 ({i})", "2026-11-15T10:00:00Z", "mallory", "NONE") for i in range(item_facts.COMMENTS_CAP)]
    busy = pull(51, comments=chatter, files=("src/a.py",), more_files="f1")
    stale = pull(40, updated="2026-10-01T00:00:00Z")  # past the 14 days: never paged into
    page = {"pageInfo": {"hasPreviousPage": True, "startCursor": "c1"}, "nodes": chatter[-2:]}
    gh = FakeGitHub(
        {
            ("DECIDED_PRS_PAGE", None, None): decided(busy, cursor="p1"),
            ("DECIDED_PRS_PAGE", None, "p1"): decided(stale, cursor="p2"),
            ("PR_COMMENTS_PAGE", 51, None): {"pullRequest": {"comments": page}},
            ("PR_COMMENTS_PAGE", 51, "c1"): {
                "pullRequest": {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": [app(DECIDED)]}}
            },
            ("PR_FILES_PAGE", 51, "f1"): {
                "pullRequest": {"files": {"pageInfo": {"hasNextPage": False}, "nodes": [{"path": SPEC}]}}
            },
        },
    )
    held = notes("o/r", [build_issue()], APP, at("2026-11-15T13:00:00Z"), gh)
    assert held == {7: "veto window of #51 until 2026-11-16T12:00:00Z"}
    assert gh.calls == [
        ("DECIDED_PRS_PAGE", None, None),
        ("DECIDED_PRS_PAGE", None, "p1"),
        ("PR_COMMENTS_PAGE", 51, None),
        ("PR_COMMENTS_PAGE", 51, "c1"),
        ("PR_FILES_PAGE", 51, "f1"),
    ]


def test_s067_9_a_pull_request_without_the_decided_comment_pages_no_files() -> None:
    gh = FakeGitHub({("DECIDED_PRS_PAGE", None, None): decided(pull(comments=[], more_files="f1"))})
    assert notes("o/r", [build_issue()], APP, at(MERGED), gh) == {}
    assert gh.calls == [("DECIDED_PRS_PAGE", None, None)]


def test_s067_9_the_query_reads_merged_pull_requests_labelled_decided() -> None:
    query = repo_reads.DECIDED_PRS_PAGE
    assert 'pullRequests(states: MERGED, labels: ["decided"]' in query
    assert "orderBy: {field: UPDATED_AT, direction: DESC}" in query
