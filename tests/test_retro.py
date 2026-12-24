"""The github-ship-watch retro's proposal dedupe, findings and proposal check, from fixtures; its
`gather` is `tests/test_retro_gather.py`'s"""

import argparse
import ast
import datetime as dt
import importlib.util
import json
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill.agent_marker import marked

from . import asks, reviews

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "github-ship-watch" / "scripts"
SCRIPT = SCRIPTS / "retro.py"
END = dt.datetime(2026, 10, 4, tzinfo=dt.timezone.utc)  # noqa: UP017 (runs under 3.10 too, as the script does)
SHA = "a" * 40


@pytest.fixture(scope="module")
def rt() -> ModuleType:
    sys.path.insert(0, str(SCRIPTS))  # retro imports metrics, as when run from its folder
    try:
        spec = importlib.util.spec_from_file_location("retro", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module  # dataclasses look their module up by name
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


def day(n: float) -> str:
    return (END - dt.timedelta(days=n)).isoformat().replace("+00:00", "Z")


def pull(number: int, merged: str | None, closed: str, *reviews: tuple[str, str]) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/o/r/pull/{number}",
        "mergedAt": merged,
        "closedAt": closed,
        "reviews": [{"author": {"login": login}, "state": state} for login, state in reviews],
    }


def test_proposals_matching_an_open_issue_are_duplicates(rt: ModuleType) -> None:
    issues = [{"number": 12, "title": "Add a check: CHANGELOG entries end with (#N)"}, {"number": 3, "title": "Other"}]
    titles = ["add a check  changelog entries end with #N.", "Teach the watch about stuck lanes"]
    verdicts = rt.dedupe(titles, issues)
    assert [(v.duplicate, v.existing) for v in verdicts] == [
        (12, "Add a check: CHANGELOG entries end with (#N)"),
        (None, ""),
    ]


def test_an_empty_proposal_title_is_refused(rt: ModuleType) -> None:
    with pytest.raises(SystemExit) as refused:
        rt.dedupe(["  ...  "], [])
    assert refused.value.code == 2


def test_two_proposals_with_one_title_are_refused(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as refused:
        rt.dedupe(["Add a lint", "add a LINT."], [])
    assert refused.value.code == 2
    assert "two proposals share a title" in capsys.readouterr().err


MET = "Direction: G-7 met for 4 weeks"
STALLED = "Direction: G-7 stalled for 3 weeks"


def issue_reads(
    open_issues: list[dict[str, Any]], closed: Mapping[str, list[dict[str, Any]]]
) -> tuple[list[list[str]], Callable[[list[str]], subprocess.CompletedProcess[str]]]:
    """A fake gh: `issue list --state open` gives open_issues, a closed search gives the
    closed issues keyed by its query; every command is recorded"""
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        assert cmd[:3] == ["gh", "issue", "list"], cmd
        state = cmd[cmd.index("--state") + 1]
        if state == "open":
            return subprocess.CompletedProcess(cmd, 0, json.dumps(open_issues), "")
        assert state == "closed", cmd
        return subprocess.CompletedProcess(cmd, 0, json.dumps(closed[cmd[cmd.index("--search") + 1]]), "")

    return ran, run


def dedupe_args(*titles: str, as_json: bool = False) -> argparse.Namespace:
    return argparse.Namespace(repo="o/r", title=list(titles), json=as_json)


def test_a_proposal_closed_as_not_planned_reads_declined(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    """#1765: a Direction proposal the maintainer declined is never opened again (D-10)"""
    closed = {
        "in:title direction g 7 met for 4 weeks": [
            {"number": 40, "title": "Direction: G-7 met for 4 weeks", "stateReason": "NOT_PLANNED"},
            {"number": 41, "title": "Direction: G-7 met for 4 weeks, again?", "stateReason": "NOT_PLANNED"},
        ],
        "in:title direction g 7 stalled for 3 weeks": [
            {"number": 30, "title": "direction: g-7 stalled for 3 weeks", "stateReason": "COMPLETED"},
        ],
    }
    ran, run = issue_reads([], closed)
    assert rt.dedupe_command(dedupe_args(MET, STALLED), run) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"DECLINED   {MET} (closed as not planned as #40)",
        f"NEW        {STALLED}",
    ]
    searched = [cmd for cmd in ran if "closed" in cmd]
    assert len(searched) == 2
    assert all("stateReason" in cmd[cmd.index("--json") + 1] for cmd in searched)


def test_a_declined_proposal_has_its_field_in_json(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    closed = {"in:title direction g 7 met for 4 weeks": [{"number": 40, "title": MET, "stateReason": "NOT_PLANNED"}]}
    _, run = issue_reads([], closed)
    assert rt.dedupe_command(dedupe_args(MET, as_json=True), run) == 1
    assert json.loads(capsys.readouterr().out) == {"title": MET, "duplicate": None, "existing": "", "declined": 40}


def test_an_open_match_reads_duplicate_without_a_closed_search(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    ran, run = issue_reads([{"number": 50, "title": MET}], {})
    assert rt.dedupe_command(dedupe_args(MET), run) == 1
    assert capsys.readouterr().out.splitlines() == [f"DUPLICATE  {MET} (open as #50: {MET})"]
    assert [cmd for cmd in ran if "closed" in cmd] == []


def test_every_title_new_exits_zero(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    _, run = issue_reads([], {"in:title direction g 7 met for 4 weeks": []})
    assert rt.dedupe_command(dedupe_args(MET), run) == 0
    assert capsys.readouterr().out.splitlines() == [f"NEW        {MET}"]


def test_a_closed_search_at_the_limit_is_refused(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    many = [{"number": n, "title": f"Direction {n}", "stateReason": "COMPLETED"} for n in range(rt.ISSUE_LIMIT)]
    _, run = issue_reads([], {"in:title direction g 7 met for 4 weeks": many})
    with pytest.raises(SystemExit) as refused:
        rt.dedupe_command(dedupe_args(MET), run)
    assert refused.value.code == 2
    assert "closed issues" in capsys.readouterr().err


def iso(moment: dt.datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def at(rt: ModuleType, checkout: Path) -> Any:
    """The checkout's own files as origin/HEAD's commit, SHA"""
    return rt.Snapshot(checkout, SHA, checkout)


def thread(
    number: int,
    *comments: dict[str, Any],
    cursor: str | None = None,
    reopened: tuple[str, ...] = (),
    title: str | None = None,
    body: str = "",
    merged_at: str | None = None,
) -> dict[str, Any]:
    """An issue or pull request node: an issue reads its reopenings, a pull its title, body,
    and merge time"""
    moments = [c["createdAt"] for c in comments] + list(reopened) + ([merged_at] if merged_at else [])
    page = {"hasPreviousPage": cursor is not None, "startCursor": cursor}
    return {
        "number": number,
        "updatedAt": max(moments, default=iso(END)),
        "comments": {"pageInfo": page, "nodes": list(comments)},
        "timelineItems": {"pageInfo": {"hasNextPage": False}, "nodes": [{"createdAt": r} for r in reopened]},
        "title": title or f"PR {number}",
        "body": body,
        "mergedAt": merged_at,
    }


# -- findings (spec 077) ----------------------------------------------------------------------

REPO = "o/r"
APP = "shipmill-app"
SHA_B = "b" * 40
SHA_C = "c" * 40
MARKED = "\n\n<!-- shipmill:agent -->"


def rest(body: str, association: str = "COLLABORATOR", login: str = "amy", kind: str = "User", **extra: Any) -> Any:
    return {"body": body, "author_association": association, "user": {"login": login, "type": kind}, **extra}


def app(body: str, **extra: Any) -> Any:
    return rest(body + MARKED, "NONE", APP + "[bot]", "Bot", **extra)


def node(body: str, association: str = "COLLABORATOR", login: str = "amy", kind: str = "User", **extra: Any) -> Any:
    """A GraphQL review or comment; GraphQL spells an App's login without "[bot]" """
    return {"body": body, "authorAssociation": association, "author": {"__typename": kind, "login": login}, **extra}


def app_node(body: str, **extra: Any) -> Any:
    return node(body + MARKED, "NONE", APP, "Bot", **extra)


def said(body: str, when: str, **who: Any) -> Any:
    """A conversation comment"""
    return node(body, **who, createdAt=when)


def review(body: str, when: str, state: str = "CHANGES_REQUESTED", head: str = SHA, **who: Any) -> Any:
    return node(body, **who, state=state, commit={"oid": head}, submittedAt=when)


def app_review(body: str, when: str, head: str = SHA) -> Any:
    return app_node(body, state="COMMENTED", commit={"oid": head}, submittedAt=when)


COMMENT_IDS = iter(range(2_500_000_000, 3_000_000_000))  # past 2**31, as GitHub's are


def line_comment(
    body: str, when: str, path: str, line: int, head: str = SHA, state: str = "SUBMITTED", **who: Any
) -> Any:
    extra: dict[str, Any] = {
        "fullDatabaseId": str(next(COMMENT_IDS)),
        "state": state,
        "path": path,
        "originalLine": line,
        "line": None,
        "originalCommit": {"oid": head},
        "createdAt": when,
    }
    return node(body, **who, **extra)


def closed_pull(number: int, closed: str, merged: bool = False, head: str = SHA) -> Any:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/{REPO}/pull/{number}",
        "mergedAt": closed if merged else None,
        "closedAt": closed,
        "headRefOid": head,
    }


def page(nodes: list[Any], size: int, cursor: Any = None) -> dict[str, Any]:
    """A connection's page after cursor, the index of the next node as a string"""
    start = int(cursor or 0)
    chunk = nodes[start : start + size]
    return {
        "pageInfo": {"hasNextPage": start + size < len(nodes), "endCursor": str(start + len(chunk))},
        "nodes": chunk,
    }


class Forge:
    """A scripted GitHub: the closed pull requests, each one's reviews, review threads, and
    conversation over GraphQL, paged as GitHub pages them, and the repo's rule-proposal issues
    over REST; it records every read and rejects a page past limit for its resource limits"""

    def __init__(
        self,
        pulls: list[Any],
        reviews: Mapping[int, list[Any]],
        threads: Mapping[int, list[list[Any]]],
        talk: Mapping[int, list[Any]],
        issues: list[Any],
        limit: int,
    ) -> None:
        self.pulls, self.reviews, self.threads, self.talk, self.issues = pulls, reviews, threads, talk, issues
        self.limit = limit
        self.calls: list[list[str]] = []
        self.queries: list[tuple[str, dict[str, Any]]] = []

    def read(self, cmd: list[str]) -> Any:
        self.calls.append(cmd)
        if cmd[:2] == ["pr", "list"]:
            return self.pulls
        assert cmd == ["api", "--paginate", f"repos/{REPO}/issues?labels=rule-proposal&state=all&per_page=100"] + [
            "--jq",
            ".[]",
        ], cmd
        return self.issues

    def thread_page(self, number: int, size: int, cursor: Any = None) -> dict[str, Any]:
        threads = self.threads.get(number, [])
        start = int(cursor or 0)
        edges = [
            {"cursor": str(i + 1), "node": {"id": f"T{number}-{i}", "comments": page(threads[i], size)}}
            for i in range(start, min(start + size, len(threads)))
        ]
        found = page(threads, size, cursor)
        return {"pageInfo": found["pageInfo"], "edges": edges}

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        self.queries.append((query, variables))
        assert (variables["owner"], variables["name"]) == tuple(REPO.split("/"))
        size, cursor = variables["size"], variables.get("cursor")
        if size > self.limit:
            return {"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED", "message": "too costly"}]}
        if "fragment items" in query:
            repository: dict[str, Any] = {}
            for alias, n in variables.items():
                if alias.startswith("p") and alias[1:].isdigit():
                    repository[alias] = {
                        "reviews": page(self.reviews.get(n, []), size),
                        "reviewThreads": self.thread_page(n, size),
                        "comments": page(self.talk.get(n, []), size),
                    }
            return {"data": {"repository": repository}}
        number = int(variables["number"])
        if "reviewThreads(first: 1," in query:
            at = int(variables.get("thread", 0))
            thread = {"id": f"T{number}-{at}", "comments": page(self.threads[number][at], size, cursor)}
            pull: dict[str, Any] = {"reviewThreads": {"nodes": [thread]}}
        elif "reviewThreads(first: $size, after: $cursor)" in query:
            pull = {"reviewThreads": self.thread_page(number, size, cursor)}
        elif "reviews(first: $size, after: $cursor)" in query:
            pull = {"reviews": page(self.reviews[number], size, cursor)}
        else:
            assert "comments(first: $size, after: $cursor)" in query, query
            pull = {"comments": page(self.talk[number], size, cursor)}
        return {"data": {"repository": {"pullRequest": pull}}}


def forge(
    pulls: list[Any],
    reviews: Mapping[int, list[Any]] | None = None,
    comments: Mapping[int, list[Any]] | None = None,
    talk: Mapping[int, list[Any]] | None = None,
    issues: list[Any] | None = None,
    threads: Mapping[int, list[list[Any]]] | None = None,
    limit: int = 1000,
) -> Forge:
    """A Forge where each of comments is a review thread of its own, after threads' threads"""
    grouped = {n: list(found) for n, found in (threads or {}).items()}
    for n, flat in (comments or {}).items():
        grouped.setdefault(n, []).extend([c] for c in flat)
    return Forge(pulls, reviews or {}, grouped, talk or {}, issues or [], limit)


def run_findings(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], github: Forge, *flags: str
) -> tuple[dict[str, Any], str]:
    """findings' --json report and its text, over the same forge"""
    args = rt.parse(["findings", REPO, "--bot", APP, *flags])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    text = capsys.readouterr().out
    args = rt.parse(["findings", REPO, "--bot", APP, "--json", *flags])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    report: dict[str, Any] = json.loads(capsys.readouterr().out)
    return report, text


def listed_items(report: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    return {p["number"]: p["items"] for p in report["findings"]}


def test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    record = reviews.body("refuse", (1, 0, 0), report="Breaks I-2, D-16.")
    github = forge(
        [closed_pull(57, day(2), merged=True, head=SHA_C), closed_pull(40, day(30), merged=True)],
        reviews={
            57: [
                app_review(record, day(3)),
                review("Use start:dev, see N-3 and Q-1, not XQ-12.", day(2.6), head=SHA_B),
            ],
            40: [review("Outside the window", day(31))],
        },
        comments={
            57: [line_comment("The dev script is start:dev (I-4, I-4).", day(2.5), "apps/api/package.json", 12, SHA_B)]
        },
    )
    report, text = run_findings(rt, capsys, github)
    calls = github.calls
    assert [p["number"] for p in report["findings"]] == [57]
    found = listed_items(report)[57]
    assert [(i["id"], i["kind"], i["author"], i["head"], i["path"], i["line"], i["cites"]) for i in found] == [
        ("F-1", "record", APP + "[bot]", SHA, None, None, ["I-2", "D-16"]),
        ("F-2", "review", "amy", SHA_B, None, None, ["N-3", "Q-1"]),
        ("F-3", "comment", "amy", SHA_B, "apps/api/package.json", 12, ["I-4"]),
    ]
    assert found[0]["text"] == "Breaks I-2, D-16."
    assert f"F-3 comment by amy at {SHA_B} apps/api/package.json:12; cites I-4" in text
    assert "#57 PR 57 (merged" in text and "#40" not in text and "Outside the window" not in text
    assert calls[0][calls[0].index("--search") + 1] == f"closed:>={END - dt.timedelta(days=28):%Y-%m-%d}"


def test_s077_1_a_review_on_a_commit_github_no_longer_holds_is_listed_without_a_head(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    # GraphQL gives commit null for a commit force-pushed away and collected (kubernetes#37549)
    gone_review = {**review("Split this up.", day(2.6)), "commit": None}
    outsider = {**review("Looks odd", day(2.7), state="COMMENTED", association="NONE", login="zed"), "commit": None}
    gone_comment = {**line_comment("Rename it.", day(2.5), "a.py", 3), "originalCommit": None}
    github = forge([closed_pull(57, day(2))], reviews={57: [outsider, gone_review]}, comments={57: [gone_comment]})
    report, text = run_findings(rt, capsys, github)
    found = listed_items(report)[57]
    assert [(i["kind"], i["head"]) for i in found] == [("review", None), ("comment", None)]
    assert "F-1 review by amy at a commit GitHub no longer holds" in text


def test_s077_2_an_unmerged_pull_lists_its_newest_trusted_comment_at_the_close_as_a_refusal(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    conversation = [
        said("First thoughts", day(3)),
        app_node("Refused: it breaks D-16.", createdAt=day(1.5)),
        said("Outsider's last word", day(1.2), association="NONE", login="zed"),
        said("After the close", day(0.5)),
    ]
    github = forge(
        [closed_pull(60, day(1), head=SHA_B), closed_pull(61, day(1), merged=True), closed_pull(62, day(2))],
        talk={
            60: conversation,
            61: [said("Merged, thanks", day(1.5), association="OWNER")],
            62: [said("No.", day(2), association="MEMBER", login="bo")],
        },
    )
    report, text = run_findings(rt, capsys, github)
    assert [p["number"] for p in report["findings"]] == [60, 62]
    assert [(i["id"], i["kind"], i["author"], i["head"], i["text"], i["cites"]) for i in listed_items(report)[60]] == [
        ("F-1", "refusal", APP + "[bot]", SHA_B, "Refused: it breaks D-16.", ["D-16"])
    ]
    assert [(i["kind"], i["author"]) for i in listed_items(report)[62]] == [("refusal", "bo")]
    assert "#61" not in text and "Merged, thanks" not in text
    assert "#60 PR 60 (closed without a merge" in text


def test_s077_3_outsiders_and_marked_text_are_left_out_and_long_text_is_cut(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    github = forge(
        [closed_pull(70, day(1), merged=True), closed_pull(71, day(2)), closed_pull(72, day(3), merged=True)],
        reviews={
            70: [
                review("OUTSIDER-REVIEW", day(1.5), association="CONTRIBUTOR", login="zed"),
                review("AGENT-REVIEW" + MARKED, day(1.4)),
                review("APP-WITHOUT-RECORD", day(1.3), association="NONE", login=APP, kind="Bot"),
                review("Looks good", day(1.2), state="APPROVED"),
                review("PENDING-REVIEW", day(1.1), state="PENDING"),
            ],
            72: [review("x" * 700, day(3.5))],
        },
        comments={
            70: [
                line_comment("OUTSIDER-COMMENT", day(1.5), "a.py", 1, association="NONE", login="zed"),
                line_comment("AGENT-COMMENT" + MARKED, day(1.4), "a.py", 2),
                line_comment("PENDING-COMMENT", day(1.3), "a.py", 3, state="PENDING"),
            ]
        },
        talk={71: [said("OUTSIDER-CLOSE", day(2.5), association="FIRST_TIME_CONTRIBUTOR", login="zed")]},
    )
    report, text = run_findings(rt, capsys, github)
    dumped = json.dumps(report)
    for left_out in ("OUTSIDER", "AGENT-", "APP-WITHOUT-RECORD", "zed", "Looks good", "PENDING-"):
        assert left_out not in dumped and left_out not in text, left_out
    assert [p["number"] for p in report["findings"]] == [72]
    assert "#70" not in text and "#71" not in text
    assert listed_items(report)[72][0]["text"] == "x" * 600 + "…"
    assert "x" * 600 + "…" in text and "x" * 601 not in text


def proposal(number: int, state: str, reason: str | None, body: str, **who: Any) -> Any:
    url = f"https://github.com/{REPO}/issues/{number}"
    return rest(
        body, **who, number=number, title=f"Rule: rule {number}", state=state, state_reason=reason, html_url=url
    )


def test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    mark = asks.rule_proposal("41,57", "lint") + "\n## Rule\n\nx"
    issues = [
        proposal(97, "open", None, mark),  # a person's, unmarked: prose, which holds no pair (spec 160)
        proposal(96, "open", None, marked("<!-- shipmill:rule-proposal pulls=41,57 place=lint -->\nx")),  # legacy
        proposal(95, "open", None, marked(mark), pull_request={"url": "x"}),  # a pull request, not an issue
        proposal(94, "open", None, marked("## Rule\n" + mark)),  # the pair doesn't open the body
        proposal(93, "open", None, marked(mark), association="NONE", login="zed"),  # an outsider's
        proposal(
            92, "closed", "not_planned", marked(asks.rule_proposal("41,57", "prose") + "\nx"), association="OWNER"
        ),
        proposal(91, "closed", "completed", marked(asks.rule_proposal("3,8,9", "lint") + "\nx")),
        app(mark, number=90, title="Rule: rule 90", state="open", state_reason=None, html_url="u90"),
    ]
    report, text = run_findings(rt, capsys, forge([], issues=issues))
    assert [(p["number"], p["title"], p["pulls"], p["place"], p["state"]) for p in report["proposed"]] == [
        (92, "Rule: rule 92", [41, 57], "prose", "declined"),
        (91, "Rule: rule 91", [3, 8, 9], "lint", "accepted"),
        (90, "Rule: rule 90", [41, 57], "lint", "open"),
    ]
    assert "Proposed: 3" in text
    assert "#92 declined: Rule: rule 92 (place prose; pulls #41, #57)" in text
    assert all(f"#{n}" not in text for n in (93, 94, 95, 96, 97))


def test_s077_5_json_has_its_three_keys_and_bad_input_or_a_failed_read_exits_2_with_no_list(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    report, _ = run_findings(rt, capsys, forge([]), "--days", "7")
    assert set(report) == {"window", "findings", "proposed"}
    assert report["window"] == {"start": "2026-09-27T00:00:00Z", "end": "2026-10-04T00:00:00Z", "days": 7}
    with pytest.raises(SystemExit) as refused:
        rt.parse(["findings", REPO, "--days", "0"])
    assert refused.value.code == 2
    assert "--days must be at least 1" in capsys.readouterr().err
    full = forge([closed_pull(n, day(1)) for n in range(rt.PR_LIMIT)])
    with pytest.raises(SystemExit) as refused:
        rt.findings(rt.parse(["findings", REPO, "--json"]), full.read, END, full.graphql)
    assert refused.value.code == 2
    out, err = capsys.readouterr()
    assert out == "" and "use a shorter --days" in err

    def failing(cmd: list[str]) -> Any:
        return subprocess.CompletedProcess(cmd, 1, "", "HTTP 404: Not Found")

    scripted = forge([closed_pull(57, day(1), merged=True)])

    def read(cmd: list[str]) -> Any:
        return scripted.read(cmd) if cmd[0] == "pr" else rt.gh_read(cmd, failing)

    def graphql(query: str, variables: dict[str, Any]) -> Any:
        return rt.findings_graphql(query, variables, failing)

    for reader, runner in ((read, scripted.graphql), (scripted.read, graphql)):  # a failed REST or GraphQL read
        for flags in ([], ["--json"]):
            with pytest.raises(SystemExit) as refused:
                rt.findings(rt.parse(["findings", REPO, *flags]), reader, END, runner)
            assert refused.value.code == 2
            out, err = capsys.readouterr()
            assert out == "" and "HTTP 404" in err and "gh auth status" in err


def test_findings_reads_120_pull_requests_in_3_queries(rt: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    """#1376: up to 50 pull requests per GraphQL query, not two or three REST reads each"""
    pulls = [closed_pull(n, day(1 + n / 1000), merged=True) for n in range(1, 121)]
    github = forge(pulls, reviews={n: [review(f"Fix {n}", day(2))] for n in range(1, 121)})
    args = rt.parse(["findings", REPO, "--bot", APP, "--json"])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    report = json.loads(capsys.readouterr().out)
    assert len(report["findings"]) == 120
    assert [(p["number"], [i["text"] for i in p["items"]]) for p in report["findings"]][:2] == [
        (1, ["Fix 1"]),
        (2, ["Fix 2"]),
    ]
    assert [len([k for k in v if k.startswith("p")]) for _, v in github.queries] == [50, 50, 20]
    assert [c[:2] for c in github.calls] == [["pr", "list"], ["api", "--paginate"]]  # the pulls, then the proposals


# -- proposal (spec 077) ----------------------------------------------------------------------

RULE = "In apps/api the dev script is start:dev, not dev"
FENCE = "```"


def rule_body(place: str = "lint", pulls: str = "41,57", sections: Mapping[str, str | None] | None = None) -> str:
    """A proposal body as rule-proposal.md writes it; a section given None is left out, one
    given text replaces its content"""
    parts: dict[str, str | None] = {
        "Rule": RULE,
        "Raised in": "- #41: the reviewer asked for start:dev\n- #57: the maintainer corrected dev",
        "Place": "A lint rule: no-restricted-syntax in apps/api/.eslintrc.json.",
    }
    if place == "prose":
        parts["Why prose"] = "No check the repo runs can read a README's wording."
    else:
        parts["Enforced by"] = f"{FENCE}diff\n+ rule: start:dev\n## Rule\n{FENCE}"  # a heading in a block is its text
        parts["Shown failing"] = f"Command: npm run lint\nHead: {SHA}\nExit: 1\n\n{FENCE}\nerror: dev\n{FENCE}"
        parts["On the default branch"] = "passes"
    parts.update(sections or {})
    body = [asks.rule_proposal(pulls, place)]
    for name, text in parts.items():
        if text is not None:
            body += [f"## {name}", "", text, ""]
    return "\n".join(body)


def proposal_issue(
    number: int, title: str, state: str = "open", reason: str | None = None, *labels: str, **who: Any
) -> Any:
    mark = marked(f"{asks.rule_proposal('1,2', 'lint')}\n## Rule\n\n{title}")
    names = [{"name": n} for n in ("rule-proposal", *labels)]
    url = f"https://github.com/{REPO}/issues/{number}"
    extra: dict[str, Any] = {"number": number, "title": title, "state": state, "state_reason": reason, "html_url": url}
    return rest(mark, **who, **extra, labels=names, closed_at=None if state == "open" else "2021-01-04T00:00:00Z")


def run_proposal(
    rt: ModuleType,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    body: str,
    issues: list[Any] | None = None,
    *flags: str,
) -> tuple[int, str, str, Forge]:
    """proposal's exit code, stdout, and stderr over a forge holding issues, and the forge"""
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    github = forge([], issues=issues or [])
    args = rt.parse(["proposal", str(path), "--repo", REPO, "--bot", APP, *flags])
    try:
        code = rt.proposal_command(args, github.read)
    except SystemExit as e:  # a malformed body: exit 2
        code = e.code
    out, err = capsys.readouterr()
    return int(code), out, err, github


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        pytest.param("Intro.\n" + rule_body(), "doesn't open with the rule-proposal pair", id="pair not first"),
        pytest.param(rule_body().split("\n", 2)[2], "doesn't open with the rule-proposal pair", id="no pair"),
        pytest.param(rule_body().split("\n", 1)[1], "doesn't open with the rule-proposal pair", id="no visible line"),
        pytest.param(rule_body().replace(" -->", "-->", 1), "rule-proposal pair is malformed", id="a pair out of form"),
        pytest.param(
            rule_body().replace("place=lint -->", "place=docs -->", 1), "malformed (key place", id="unknown place"
        ),
        pytest.param(
            "<!-- shipmill:rule-proposal pulls=41,57 place=lint -->\n" + rule_body().split("\n", 2)[2],
            "doesn't open with the rule-proposal pair",
            id="a legacy marker",
        ),
        pytest.param(
            rule_body().replace("pulls=41,57 ", "pulls=41,41 ", 1), "malformed (key pulls", id="a PR named twice"
        ),
        pytest.param(rule_body(pulls="41"), "one distinct pull request", id="one PR"),
        pytest.param(rule_body(sections={"Rule": None}), "the Rule section is missing or empty", id="no Rule"),
        pytest.param(rule_body(sections={"Rule": "  "}), "the Rule section is missing or empty", id="empty Rule"),
        pytest.param(rule_body(sections={"Raised in": None}), "the Raised in section is missing", id="no Raised in"),
        pytest.param(rule_body(sections={"Place": ""}), "the Place section is missing or empty", id="empty Place"),
        pytest.param(
            rule_body(sections={"Rule": f"{RULE}\nand more"}), "the Rule is more than one line", id="Rule two lines"
        ),
        pytest.param(
            rule_body(sections={"Rule": "x" * 201}), "the Rule is 201 characters; it is at most 200", id="Rule too long"
        ),
        pytest.param(
            rule_body(sections={"Raised in": "- #41: asked\n- see #57"}), "no `- #57` line", id="Raised in lacks a PR"
        ),
    ],
)
def test_s077_6_a_malformed_body_exits_2_naming_its_fault_and_reads_nothing(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path, body: str, fault: str
) -> None:
    code, out, err, github = run_proposal(rt, capsys, tmp_path, body)
    assert (code, out) == (2, "")
    assert fault in err and "fix the body and check it again" in err
    assert github.calls == []


def test_s077_6_a_rule_of_200_characters_on_one_line_passes(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    rule = "x" * 200
    assert run_proposal(rt, capsys, tmp_path, rule_body(sections={"Rule": rule}))[:2] == (0, f"Rule: {rule}\n")


def output(lines: int) -> str:
    return f"Command: npm run lint\nHead: {SHA}\nExit: 1\n\n{FENCE}\n" + "\n".join(["e"] * lines) + f"\n{FENCE}"


@pytest.mark.parametrize(
    ("sections", "fault"),
    [
        ({"Enforced by": None}, "Enforced by has no fenced block"),
        ({"Enforced by": "add no-restricted-syntax to .eslintrc.json"}, "Enforced by has no fenced block"),
        ({"Enforced by": "    + rule: start:dev"}, "Enforced by has no fenced block"),  # indented, not fenced
        ({"Shown failing": None}, "no `Command:` line"),
        ({"Shown failing": output(1).replace("Command: npm run lint", "Command:")}, "no `Command:` line"),
        ({"Shown failing": output(1).replace(SHA, SHA[:12])}, "no `Head:` line holding a full 40-character SHA"),
        ({"Shown failing": output(1).replace(f"Head: {SHA}\n", "")}, "no `Head:` line"),
        ({"Shown failing": output(1).replace("Exit: 1", "Exit: 0")}, "no `Exit:` line holding a non-zero"),
        ({"Shown failing": output(1).replace("Exit: 1\n", "")}, "no `Exit:` line"),
        ({"Shown failing": output(0)}, "no fenced output"),
        ({"Shown failing": output(1).replace(f"\n\n{FENCE}\ne\n{FENCE}", "")}, "no fenced output"),
        ({"Shown failing": output(31)}, "output is 31 lines; keep at most 30"),
        ({"On the default branch": None}, "the On the default branch section is missing or empty"),
        ({"On the default branch": ""}, "the On the default branch section is missing or empty"),
    ],
)
def test_s077_7_a_check_place_needs_its_check_shown_failing_and_the_default_branch(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path, sections: dict[str, str | None], fault: str
) -> None:
    for place in ("lint", "type", "import", "test"):
        code, out, err, github = run_proposal(rt, capsys, tmp_path, rule_body(place, sections=sections))
        assert (code, out, github.calls) == (2, "", []), place
        assert fault in err, (place, err)


def test_s077_7_a_prose_body_needs_why_prose_and_none_of_the_check_sections(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert "Enforced by" not in rule_body(place="prose")
    assert run_proposal(rt, capsys, tmp_path, rule_body(place="prose"))[:2] == (0, f"Rule: {RULE}\n")
    in_cap = rule_body(sections={"Shown failing": output(30)})  # 30 lines of output is within the cap
    assert run_proposal(rt, capsys, tmp_path, in_cap)[:2] == (0, f"Rule: {RULE}\n")
    for why in (None, "", "\n  \n"):
        code, out, err, _ = run_proposal(rt, capsys, tmp_path, rule_body("prose", sections={"Why prose": why}))
        assert (code, out) == (2, "")
        assert "a prose proposal needs a non-empty Why prose section" in err


def test_s077_8_a_rule_proposed_before_in_any_state_is_a_duplicate(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    for state, reason, shown in (
        ("closed", "not_planned", "declined"),  # declined long ago (2021): still refused
        ("closed", "completed", "accepted"),
        ("open", None, "open"),
    ):
        issues = [
            proposal_issue(
                30, "Rule: in APPS/api, the dev script is start:dev not dev!", association="NONE", login="zed"
            ),
            proposal_issue(12, "Rule:  in APPS/api, the dev-script is start:dev not dev.", state, reason),
            proposal_issue(11, "Rule: another rule", "closed", "not_planned"),
        ]
        code, out, err, github = run_proposal(rt, capsys, tmp_path, rule_body(), issues)
        assert (code, err) == (1, "")
        assert out == f"DUPLICATE #12 ({shown}): Rule:  in APPS/api, the dev-script is start:dev not dev.\n"
        assert [c[:2] for c in github.calls] == [["api", "--paginate"]]
    # an outsider's issue with the same title is no Proposed issue
    issues = [proposal_issue(30, f"Rule: {RULE}", association="NONE", login="zed")]
    assert run_proposal(rt, capsys, tmp_path, rule_body(), issues)[:2] == (0, f"Rule: {RULE}\n")


def test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    waiting = [proposal_issue(n, f"Rule: rule {n}", "open", None, "needs-decision") for n in (21, 22, 23)]
    others = [
        proposal_issue(24, "Rule: rule 24"),  # open without needs-decision
        proposal_issue(25, "Rule: rule 25", "closed", "completed", "needs-decision"),  # closed
        proposal_issue(26, "Rule: rule 26", "open", None, "needs-decision", association="NONE", login="zed"),
    ]
    code, out, err, _ = run_proposal(rt, capsys, tmp_path, rule_body(), waiting + others)
    assert (code, out, err) == (1, "FULL: 3 proposals wait on an answer\n", "")
    assert run_proposal(rt, capsys, tmp_path, rule_body(), waiting[:2] + others)[:2] == (0, f"Rule: {RULE}\n")
    assert run_proposal(rt, capsys, tmp_path, rule_body(), waiting + others, "--max-open", "4")[:2] == (
        0,
        f"Rule: {RULE}\n",
    )
    code, out, _, _ = run_proposal(rt, capsys, tmp_path, rule_body(), waiting[:1], "--max-open", "1")
    assert (code, out) == (1, "FULL: 1 proposals wait on an answer\n")
    with pytest.raises(SystemExit) as refused:
        rt.parse(["proposal", "body.md", "--repo", REPO, "--max-open", "0"])
    assert refused.value.code == 2
    assert "--max-open must be at least 1" in capsys.readouterr().err


def test_proposal_refuses_a_body_file_it_cant_read(
    rt: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    args = rt.parse(["proposal", str(tmp_path / "missing.md"), "--repo", REPO])
    with pytest.raises(SystemExit) as refused:
        rt.proposal_command(args, forge([]).read)
    assert refused.value.code == 2
    assert "can't read" in capsys.readouterr().err
    binary = tmp_path / "binary.md"
    binary.write_bytes(b"\xff\xfe" + asks.rule_proposal("1,2", "lint").encode() + b"\n")
    with pytest.raises(SystemExit) as refused:
        rt.proposal_command(rt.parse(["proposal", str(binary), "--repo", REPO]), forge([]).read)
    assert refused.value.code == 2  # not 1, which means a well-formed body refused
    assert "isn't UTF-8 text" in capsys.readouterr().err


def test_findings_pages_on_alone_a_connection_longer_than_its_page(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    """A pull request's reviews, review threads, a thread's comments, and conversation past
    one page are each read on for that pull request alone, and every finding is listed"""
    reviews = [review(f"R{i}", day(5 - i / 1000)) for i in range(120)]
    long_first = [line_comment(f"A{i}", day(4 - i / 1000), "a.py", i + 1) for i in range(120)]
    single = [[line_comment(f"S{i}", day(3 - i / 1000), "b.py", i + 1)] for i in range(54)]
    long_later = [line_comment(f"B{i}", day(2.5 - i / 1000), "c.py", i + 1) for i in range(120)]
    tail = [[line_comment(f"U{i}", day(2.3 - i / 1000), "d.py", i + 1)] for i in range(3)]
    talk = [said(f"T{i}", day(2.4 - i / 1000)) for i in range(130)]
    github = forge(
        [closed_pull(9, day(1)), closed_pull(8, day(1.5), merged=True)],
        reviews={9: reviews},
        threads={9: [long_first, *single, long_later, *tail]},  # long_later is thread 55, on the second page
        talk={9: talk},
    )
    args = rt.parse(["findings", REPO, "--bot", APP, "--json"])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    items = listed_items(json.loads(capsys.readouterr().out))[9]
    expected = [f"{kind}{i}" for kind, count in (("R", 120), ("A", 120), ("S", 54), ("B", 120)) for i in range(count)]
    assert [i["text"] for i in items] == [*expected, "U0", "U1", "U2", "T129"]
    assert [(i["path"], i["line"]) for i in items if i["text"] in ("A119", "B0")] == [("a.py", 120), ("c.py", 1)]
    names = {
        rt.MORE_THREAD_COMMENTS: "thread comments",
        rt.MORE_THREADS: "threads",
        rt.MORE_TALK: "talk",
        rt.MORE_REVIEWS: "reviews",
    }
    paged = [(names[q], v["number"], v.get("thread"), v["cursor"]) for q, v in github.queries[1:]]
    assert paged == [
        ("thread comments", 9, None, "50"),
        ("threads", 9, None, "50"),
        ("thread comments", 9, "55", "100"),
        ("talk", 9, None, "50"),
        ("reviews", 9, None, "50"),
    ]


def test_findings_pages_shrink_while_github_rejects_them_for_their_resource_limits(
    rt: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    github = forge([closed_pull(1, day(1), merged=True)], reviews={1: [review("Fix", day(2))]}, limit=25)
    args = rt.parse(["findings", REPO, "--bot", APP, "--json"])
    assert rt.findings(args, github.read, END, github.graphql) == 0
    assert [p["number"] for p in json.loads(capsys.readouterr().out)["findings"]] == [1]
    assert [v["size"] for _, v in github.queries] == [50, 25]


def test_findings_graphql_sends_typed_variables_and_hands_back_a_resource_limit(rt: ModuleType) -> None:
    sent: list[list[str]] = []
    limited = {"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED"}]}

    def run(cmd: list[str]) -> Any:
        sent.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, json.dumps(limited), "gh: too costly")

    assert rt.findings_graphql("query", {"owner": "o", "name": "123", "p0": 7}, run) == limited
    assert sent == [["gh", "api", "graphql", "-f", "query=query", "-f", "owner=o", "-f", "name=123", "-F", "p0=7"]]


def test_findings_reads_every_page_as_json_lines(rt: ModuleType) -> None:
    def pages(cmd: list[str]) -> Any:
        return subprocess.CompletedProcess(cmd, 0, '{"n": 1}\n{"n": 2}\n', "")

    cmd = ["api", "--paginate", "repos/o/r/pulls/1/reviews?per_page=100", "--jq", ".[]"]
    assert rt.gh_read(cmd, pages) == [{"n": 1}, {"n": 2}]


Read = Callable[[Callable[[list[str]], Any]], Any]


def retro_reads(rt: ModuleType) -> list[Read]:
    """retro.py's two gh readers, each run with a fake gh"""

    def output(run: Callable[[list[str]], Any]) -> Any:
        return rt.gh_output(["api", "x"], run=run)

    def graphql(run: Callable[[list[str]], Any]) -> Any:
        return rt.findings_graphql("query { x }", {}, run=run)

    return [output, graphql]


SECONDARY = "gh: You have exceeded a secondary rate limit. Please wait a few minutes (HTTP 403)\n"


def refused(stderrs: list[str], answer: str) -> tuple[Callable[[list[str]], Any], list[list[str]]]:
    ran: list[list[str]] = []

    def run(cmd: list[str]) -> Any:
        ran.append(cmd)
        if len(ran) <= len(stderrs):
            return subprocess.CompletedProcess(cmd, 1, "", stderrs[len(ran) - 1])
        return subprocess.CompletedProcess(cmd, 0, answer, "")

    return run, ran


@pytest.mark.parametrize(
    "stderr",
    [
        "gh: API rate limit exceeded for user ID 1. (HTTP 403)\n",
        "gh: API rate limit already exceeded for user ID 1.\n",
        SECONDARY,
    ],
)
def test_s112_11_a_retro_read_refused_by_a_limit_is_not_retried_by_retro(rt: ModuleType, stderr: str) -> None:
    """Spec 155: the budget the read's gh_call.run goes through owns every wait (S-112-10 moved
    there); what reaches retro failed for good"""
    for read in retro_reads(rt):
        run, ran = refused([stderr], "[]")
        with pytest.raises(SystemExit):
            read(run)
        assert len(ran) == 1


def test_retro_and_metrics_parse_as_python_3_10() -> None:
    """The skill scripts run on Python 3.10 (CLAUDE.md), though the package and CI run 3.14"""
    for script in (SCRIPT, SCRIPTS / "metrics.py"):
        ast.parse(script.read_text(encoding="utf-8"), filename=str(script), feature_version=(3, 10))
