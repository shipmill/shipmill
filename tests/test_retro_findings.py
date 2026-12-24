"""`script retro findings`, `proposal` and `dedupe` (spec 169, slice 14): what reviews raised on the
closed pull requests and the rule proposals so far (spec 077), a proposal's body checked before it is
filed, and each proposed title against the repo's issues (D-10), from fixtures"""

import ast
import datetime as dt
import io
import json
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import commands, present, script_commands
from shipmill.agent_marker import marked
from shipmill.commands import entry
from shipmill.commands import script_retro_dedupe as dedupe_command
from shipmill.commands import script_retro_findings as findings_command
from shipmill.commands import script_retro_proposal as proposal_command
from shipmill.commands._script_retro import proposal_titles, proposals
from shipmill.commands.script_retro_findings import Findings, Sources
from shipmill.domain import grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.measures import thread_answers
from shipmill.forge import finding_reads, gh_call
from shipmill.forge.graphql_pages import gh_graphql
from shipmill.ops.result import Result
from shipmill.policy import role_flags
from shipmill.scripts import retro as old
from shipmill.views import View

from . import asks, reviews

ROOT = Path(__file__).resolve().parents[1]
END = dt.datetime(2026, 10, 4, tzinfo=dt.UTC)
SHA = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40
REPO = "o/r"
NAME = RepoName(REPO)
APP = "shipmill-app"
BOTS = frozenset({APP})
MARKED = "\n\n<!-- shipmill:agent -->"


def done(stdout: str, code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], code, stdout, stderr)


def day(n: float) -> str:
    return (END - dt.timedelta(days=n)).isoformat().replace("+00:00", "Z")


def as_json(found: Result) -> dict[str, Any]:
    """What the command prints under --json"""
    read: dict[str, Any] = json.loads(present.render(found, present.Format.JSON, view=View.of(found)))
    return read


def as_text(found: Result) -> str:
    return present.render(found, present.Format.TEXT, view=View.of(found))


def exit_code(found: Result) -> int:
    return View.of(found).exit_code(found)


def no_permission(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """D-223's read: write access for no one"""
    assert cmd[2].endswith("/permission"), cmd
    return done(json.dumps({"permission": "read"}))


def ran(*argv: str) -> tuple[int, dict[str, Any]]:
    """`shipmill <argv>` as the CLI's runner runs it: its exit code and its JSON; a gh it starts reads
    nothing"""
    found = commands.find(argv)
    assert found is not None
    out = io.StringIO()
    with gh_call.executing(lambda cmd: done("", 1, "no gh in a test")):
        code = entry.execute(found, out, io.StringIO())
    return code, json.loads(out.getvalue())


# -- the move (S-169-25) -----------------------------------------------------------------------------


def test_s169_25_the_rest_of_script_retro_runs_from_commands_and_the_old_module_holds_imports_alone() -> None:
    """S-169-25: findings, proposal and dedupe are moved commands, the script table names no retro, and
    scripts/retro.py holds the lines importing what pr_gate.py and the others read an item's thread with,
    the same objects as their new places' (D-182)"""
    for word in ("findings", "proposal", "dedupe"):
        found = commands.find(["script", "retro", word, REPO])
        assert found is not None and found.module == f"script_retro_{word}", word
    assert "retro" not in script_commands.COMMANDS[script_commands.SCRIPT]
    assert "retro" not in script_commands.MOVED[script_commands.SCRIPT]
    source = ROOT / "src" / "shipmill" / "scripts" / "retro.py"
    body = ast.parse(source.read_text(encoding="utf-8")).body
    assert isinstance(body[0], ast.Expr)  # the docstring
    assert all(isinstance(node, ast.ImportFrom) for node in body[1:])
    assert old.takes is thread_answers.takes and old.readings_of is thread_answers.readings_of
    assert old.live is thread_answers.live and old.answered_before is thread_answers.answered_before
    assert old.OPTION is grammar.OPTION and old.maintainer_logins is role_flags.maintainer_logins


def test_s169_25_role_flags_the_fleets_queue_reads_through_retro_py_are_refused_with_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """scripts/retro.py's maintainer_logins is policy.role_flags' now, which raises where the old one
    exited 2: the fleet's queue still ends `error: <message>`, exit 2, not a traceback"""
    from shipmill.scripts import fleet

    from .test_fleet_queue import FLEET, NOW, FakeGh

    path = tmp_path / "fleet.toml"
    path.write_text(FLEET, encoding="utf-8")
    fake = FakeGh(roles={"o/r": "--role reviewer=bob\n", "o/s": "--role reviewer=bob\n"})
    with pytest.raises(SystemExit) as stopped:
        fleet.main(["queue", "--fleet", str(path)], runner=fake, clock=lambda: NOW)
    assert stopped.value.code == 2
    assert "error: --role flags must include maintainer" in capsys.readouterr().err


def test_s169_25_each_refuses_a_bad_argument_before_any_read(tmp_path: Path) -> None:
    for words in (("findings",), ("dedupe", "--title", "x")):
        for slug in ("widget", "acme/widget/extra", "acme/.."):
            code, told = ran("script", "retro", words[0], slug, *words[1:])
            assert (code, told["ok"], told["refusals"][0]["code"]) == (2, False, "BAD_ARGUMENTS"), (words, slug)
    body = tmp_path / "body.md"
    body.write_text("x", encoding="utf-8")
    code, told = ran("script", "retro", "proposal", str(body), "--repo", "widget")
    assert (code, told["refusals"][0]["code"]) == (2, "BAD_ARGUMENTS")


# -- dedupe (D-10) -----------------------------------------------------------------------------------

MET = "Direction: G-7 met for 4 weeks"
STALLED = "Direction: G-7 stalled for 3 weeks"


def test_proposals_matching_an_open_issue_are_duplicates() -> None:
    issues = [{"number": 12, "title": "Add a check: CHANGELOG entries end with (#N)"}, {"number": 3, "title": "Other"}]
    titles = ["add a check  changelog entries end with #N.", "Teach the watch about stuck lanes"]
    verdicts = proposal_titles.dedupe(titles, issues)
    assert [(v.duplicate, v.existing) for v in verdicts] == [
        (12, "Add a check: CHANGELOG entries end with (#N)"),
        (None, ""),
    ]


@pytest.mark.parametrize(
    ("titles", "said"),
    [(["  ...  "], "an empty proposal title"), (["Add a lint", "add a LINT."], "two proposals share a title")],
)
def test_an_empty_or_repeated_title_is_refused_before_any_read(titles: list[str], said: str) -> None:
    flags = [flag for title in titles for flag in ("--title", title)]
    code, told = ran("script", "retro", "dedupe", REPO, *flags)
    assert (code, told["refusals"][0]["code"]) == (2, "BAD_ARGUMENTS")
    assert said in told["refusals"][0]["message"]


def issue_reads(
    open_issues: list[dict[str, Any]], closed: Mapping[str, list[dict[str, Any]]]
) -> tuple[list[list[str]], Callable[[list[str]], subprocess.CompletedProcess[str]]]:
    """A fake gh: `issue list --state open` gives open_issues, a closed search gives the closed issues
    keyed by its query; every command is recorded"""
    asked: list[list[str]] = []

    def run(args: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(args)
        assert args[:2] == ["issue", "list"], args
        state = args[args.index("--state") + 1]
        if state == "open":
            return done(json.dumps(open_issues))
        assert state == "closed", args
        return done(json.dumps(closed[args[args.index("--search") + 1]]))

    return asked, run


def test_a_proposal_closed_as_not_planned_reads_declined() -> None:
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
    asked, run = issue_reads([], closed)
    found = dedupe_command.read(NAME, [MET, STALLED], run)
    assert exit_code(found) == 1
    assert as_text(found).splitlines() == [
        f"DECLINED   {MET} (closed as not planned as #40)",
        f"NEW        {STALLED}",
    ]
    searched = [args for args in asked if "closed" in args]
    assert len(searched) == 2
    assert all("stateReason" in args[args.index("--json") + 1] for args in searched)


def test_s169_25_dedupes_json_is_one_object_with_its_verdicts() -> None:
    closed = {"in:title direction g 7 met for 4 weeks": [{"number": 40, "title": MET, "stateReason": "NOT_PLANNED"}]}
    _, run = issue_reads([], closed)
    told = as_json(dedupe_command.read(NAME, [MET], run))
    assert told == {
        "ok": True,
        "command": "script retro dedupe",
        "outcome": "filed or declined",
        "verdicts": [{"title": MET, "duplicate": None, "existing": "", "declined": 40}],
    }


def test_an_open_match_reads_duplicate_without_a_closed_search() -> None:
    asked, run = issue_reads([{"number": 50, "title": MET}], {})
    found = dedupe_command.read(NAME, [MET], run)
    assert exit_code(found) == 1
    assert as_text(found).splitlines() == [f"DUPLICATE  {MET} (open as #50: {MET})"]
    assert [args for args in asked if "closed" in args] == []


def test_every_title_new_exits_zero() -> None:
    _, run = issue_reads([], {"in:title direction g 7 met for 4 weeks": []})
    found = dedupe_command.read(NAME, [MET], run)
    assert (exit_code(found), as_json(found)["outcome"]) == (0, "new")
    assert as_text(found).splitlines() == [f"NEW        {MET}"]


def test_a_closed_search_at_the_limit_is_refused() -> None:
    limit = finding_reads.ISSUE_LIMIT
    many = [{"number": n, "title": f"Direction {n}", "stateReason": "COMPLETED"} for n in range(limit)]
    _, run = issue_reads([], {"in:title direction g 7 met for 4 weeks": many})
    with pytest.raises(ShipmillError, match="closed issues"):
        dedupe_command.read(NAME, [MET], run)


# -- findings (spec 077) -------------------------------------------------------------------------------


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
    """A scripted GitHub: the closed pull requests, each one's reviews, review threads, and conversation
    over GraphQL, paged as GitHub pages them, and the repo's rule-proposal issues over REST; it records
    every read and rejects a page past limit for its resource limits"""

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

    def command(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        if args[:2] == ["pr", "list"]:
            return done(json.dumps(self.pulls))
        assert args == ["api", "--paginate", f"repos/{REPO}/issues?labels=rule-proposal&state=all&per_page=100"] + [
            "--jq",
            ".[]",
        ], args
        return done("".join(json.dumps(issue) + "\n" for issue in self.issues))

    def thread_page(self, number: int, size: int, cursor: Any = None) -> dict[str, Any]:
        threads = self.threads.get(number, [])
        start = int(cursor or 0)
        edges = [
            {"cursor": str(i + 1), "node": {"id": f"T{number}-{i}", "comments": page(threads[i], size)}}
            for i in range(start, min(start + size, len(threads)))
        ]
        found = page(threads, size, cursor)
        return {"pageInfo": found["pageInfo"], "edges": edges}

    def graphql(self, query: str, variables: Mapping[str, Any]) -> dict[str, Any]:
        self.queries.append((query, dict(variables)))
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

    def sources(self) -> Sources:
        return Sources(self.command, self.graphql, no_permission, lambda: END)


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


def run_findings(github: Forge, days: int = findings_command.DAYS) -> tuple[dict[str, Any], str]:
    """findings' JSON and its text, over the same forge"""
    found = findings_command.read(NAME, days, BOTS, github.sources())
    assert exit_code(found) == 0
    return as_json(found), as_text(found)


def listed_items(report: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    return {p["number"]: p["items"] for p in report["findings"]}


def test_s077_1_records_reviews_and_inline_comments_of_the_window_are_listed() -> None:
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
    report, text = run_findings(github)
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


def test_s077_1_a_review_on_a_commit_github_no_longer_holds_is_listed_without_a_head() -> None:
    # GraphQL gives commit null for a commit force-pushed away and collected (kubernetes#37549)
    gone_review = {**review("Split this up.", day(2.6)), "commit": None}
    outsider = {**review("Looks odd", day(2.7), state="COMMENTED", association="NONE", login="zed"), "commit": None}
    gone_comment = {**line_comment("Rename it.", day(2.5), "a.py", 3), "originalCommit": None}
    github = forge([closed_pull(57, day(2))], reviews={57: [outsider, gone_review]}, comments={57: [gone_comment]})
    report, text = run_findings(github)
    found = listed_items(report)[57]
    assert [(i["kind"], i["head"]) for i in found] == [("review", None), ("comment", None)]
    assert "F-1 review by amy at a commit GitHub no longer holds" in text


def test_s077_2_an_unmerged_pull_lists_its_newest_trusted_comment_at_the_close_as_a_refusal() -> None:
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
    report, text = run_findings(github)
    assert [p["number"] for p in report["findings"]] == [60, 62]
    assert [(i["id"], i["kind"], i["author"], i["head"], i["text"], i["cites"]) for i in listed_items(report)[60]] == [
        ("F-1", "refusal", APP + "[bot]", SHA_B, "Refused: it breaks D-16.", ["D-16"])
    ]
    assert [(i["kind"], i["author"]) for i in listed_items(report)[62]] == [("refusal", "bo")]
    assert "#61" not in text and "Merged, thanks" not in text
    assert "#60 PR 60 (closed without a merge" in text


def test_s077_3_outsiders_and_marked_text_are_left_out_and_long_text_is_cut() -> None:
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
    report, text = run_findings(github)
    dumped = json.dumps(report)
    for left_out in ("OUTSIDER", "AGENT-", "APP-WITHOUT-RECORD", "zed", "Looks good", "PENDING-"):
        assert left_out not in dumped and left_out not in text, left_out
    assert [p["number"] for p in report["findings"]] == [72]
    assert "#70" not in text and "#71" not in text
    assert listed_items(report)[72][0]["text"] == "x" * 600 + "…"
    assert "x" * 600 + "…" in text and "x" * 601 not in text


def test_s169_25_a_person_whose_association_reads_none_counts_with_write_access() -> None:
    """D-223: the run's permission read trusts a reviewer GitHub shows as NONE who has write access"""
    github = forge(
        [closed_pull(80, day(1), merged=True)],
        reviews={80: [review("Use the helper.", day(1.5), association="NONE", login="wes")]},
    )

    def write_for_wes(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return done(json.dumps({"permission": "write" if "/wes/" in cmd[2] else "read"}))

    found = findings_command.read(NAME, 28, BOTS, Sources(github.command, github.graphql, write_for_wes, lambda: END))
    assert [(i.kind, i.author) for p in found.findings for i in p.items] == [("review", "wes")]


def proposal(number: int, state: str, reason: str | None, body: str, **who: Any) -> Any:
    url = f"https://github.com/{REPO}/issues/{number}"
    return rest(
        body, **who, number=number, title=f"Rule: rule {number}", state=state, state_reason=reason, html_url=url
    )


def test_s077_4_proposed_lists_trusted_marked_rule_proposals_in_any_state() -> None:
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
    report, text = run_findings(forge([], issues=issues))
    assert [(p["number"], p["title"], p["pulls"], p["place"], p["state"]) for p in report["proposed"]] == [
        (92, "Rule: rule 92", [41, 57], "prose", "declined"),
        (91, "Rule: rule 91", [3, 8, 9], "lint", "accepted"),
        (90, "Rule: rule 90", [41, 57], "lint", "open"),
    ]
    assert "Proposed: 3" in text
    assert "#92 declined: Rule: rule 92 (place prose; pulls #41, #57)" in text
    assert all(f"#{n}" not in text for n in (93, 94, 95, 96, 97))


def test_s077_5_s169_25_findings_json_has_ok_and_command_and_a_failed_read_is_refused_with_no_list() -> None:
    report, _ = run_findings(forge([]), days=7)
    assert set(report) == {"ok", "command", "repo", "window", "findings", "proposed"}
    assert (report["ok"], report["command"], report["repo"]) == (True, "script retro findings", REPO)
    assert report["window"] == {"start": "2026-09-27T00:00:00+00:00", "end": "2026-10-04T00:00:00+00:00", "days": 7}
    code, told = ran("script", "retro", "findings", REPO, "--days", "0")
    assert (code, told["refusals"][0]["code"]) == (2, "BAD_ARGUMENTS")
    assert "--days must be at least 1" in told["refusals"][0]["message"]
    full = forge([closed_pull(n, day(1)) for n in range(finding_reads.PULL_LIMIT)])
    with pytest.raises(ShipmillError, match="use a shorter --days"):
        findings_command.read(NAME, 28, BOTS, full.sources())

    def failing(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return done("", 1, "HTTP 404: Not Found")

    scripted = forge([closed_pull(57, day(1), merged=True)])

    def command(args: list[str]) -> subprocess.CompletedProcess[str]:
        return scripted.command(args) if args[0] == "pr" else failing(args)

    def graphql(query: str, variables: Any) -> dict[str, Any]:
        return gh_graphql(query, variables, failing)

    for sources in (  # a failed REST or GraphQL read
        Sources(command, scripted.graphql, no_permission, lambda: END),
        Sources(scripted.command, graphql, no_permission, lambda: END),
    ):
        with pytest.raises(ShipmillError, match="HTTP 404") as failed:
            findings_command.read(NAME, 28, BOTS, sources)
        assert failed.value.fix is not None and "gh auth status" in failed.value.fix


def test_findings_reads_120_pull_requests_in_3_queries() -> None:
    """#1376: up to 50 pull requests per GraphQL query, not two or three REST reads each"""
    pulls = [closed_pull(n, day(1 + n / 1000), merged=True) for n in range(1, 121)]
    github = forge(pulls, reviews={n: [review(f"Fix {n}", day(2))] for n in range(1, 121)})
    report, _ = run_findings(github)
    assert len(report["findings"]) == 120
    assert [(p["number"], [i["text"] for i in p["items"]]) for p in report["findings"]][:2] == [
        (1, ["Fix 1"]),
        (2, ["Fix 2"]),
    ]
    assert [len([k for k in v if k.startswith("p")]) for _, v in github.queries] == [50, 50, 20]
    assert [c[:2] for c in github.calls] == [["pr", "list"], ["api", "--paginate"]]  # the pulls, then the proposals


def test_findings_pages_on_alone_a_connection_longer_than_its_page() -> None:
    """A pull request's reviews, review threads, a thread's comments, and conversation past one page are
    each read on for that pull request alone, and every finding is listed"""
    many = [review(f"R{i}", day(5 - i / 1000)) for i in range(120)]
    long_first = [line_comment(f"A{i}", day(4 - i / 1000), "a.py", i + 1) for i in range(120)]
    single = [[line_comment(f"S{i}", day(3 - i / 1000), "b.py", i + 1)] for i in range(54)]
    long_later = [line_comment(f"B{i}", day(2.5 - i / 1000), "c.py", i + 1) for i in range(120)]
    tail = [[line_comment(f"U{i}", day(2.3 - i / 1000), "d.py", i + 1)] for i in range(3)]
    talk = [said(f"T{i}", day(2.4 - i / 1000)) for i in range(130)]
    github = forge(
        [closed_pull(9, day(1)), closed_pull(8, day(1.5), merged=True)],
        reviews={9: many},
        threads={9: [long_first, *single, long_later, *tail]},  # long_later is thread 55, on the second page
        talk={9: talk},
    )
    items = listed_items(run_findings(github)[0])[9]
    expected = [f"{kind}{i}" for kind, count in (("R", 120), ("A", 120), ("S", 54), ("B", 120)) for i in range(count)]
    assert [i["text"] for i in items] == [*expected, "U0", "U1", "U2", "T129"]
    assert [(i["path"], i["line"]) for i in items if i["text"] in ("A119", "B0")] == [("a.py", 120), ("c.py", 1)]
    names = {
        finding_reads.MORE_THREAD_COMMENTS: "thread comments",
        finding_reads.MORE_THREADS: "threads",
        finding_reads.MORE_TALK: "talk",
        finding_reads.MORE_REVIEWS: "reviews",
    }
    paged = [(names[q], v["number"], v.get("thread"), v["cursor"]) for q, v in github.queries[1:]]
    assert paged == [
        ("thread comments", 9, None, "50"),
        ("threads", 9, None, "50"),
        ("thread comments", 9, "55", "100"),
        ("talk", 9, None, "50"),
        ("reviews", 9, None, "50"),
    ]


def test_findings_pages_shrink_while_github_rejects_them_for_their_resource_limits() -> None:
    github = forge([closed_pull(1, day(1), merged=True)], reviews={1: [review("Fix", day(2))]}, limit=25)
    report, _ = run_findings(github)
    assert [p["number"] for p in report["findings"]] == [1]
    assert [v["size"] for _, v in github.queries] == [50, 25]


def test_findings_graphql_sends_typed_variables_and_hands_back_a_resource_limit() -> None:
    sent: list[list[str]] = []
    limited = {"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED"}]}

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        sent.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, json.dumps(limited), "gh: too costly")

    assert gh_graphql("query", {"owner": "o", "name": "123", "p0": 7}, run) == limited
    assert sent == [["gh", "api", "graphql", "-f", "query=query", "-f", "owner=o", "-f", "name=123", "-F", "p0=7"]]


def test_findings_reads_every_page_of_the_proposals_as_json_lines() -> None:
    def pages(args: list[str]) -> subprocess.CompletedProcess[str]:
        return done('{"n": 1}\n{"n": 2}\n')

    assert finding_reads.proposal_issues(pages, NAME) == [{"n": 1}, {"n": 2}]


SECONDARY = "gh: You have exceeded a secondary rate limit. Please wait a few minutes (HTTP 403)\n"


@pytest.mark.parametrize(
    "stderr",
    [
        "gh: API rate limit exceeded for user ID 1. (HTTP 403)\n",
        "gh: API rate limit already exceeded for user ID 1.\n",
        SECONDARY,
    ],
)
def test_s112_11_a_retro_read_refused_by_a_limit_is_not_retried_by_retro(stderr: str) -> None:
    """Spec 155: the budget the read's gh_call.run goes through owns every wait (S-112-10 moved there);
    what reaches the retro failed for good"""
    asked: list[list[str]] = []

    def refused(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, "", stderr)

    for read in (
        lambda: finding_reads.proposal_issues(refused, NAME),
        lambda: finding_reads.open_issues(refused, NAME),
        lambda: gh_graphql("query { x }", {}, refused),
    ):
        asked.clear()
        with pytest.raises(ShipmillError):
            read()
        assert len(asked) == 1


# -- proposal (spec 077) -------------------------------------------------------------------------------

RULE = "In apps/api the dev script is start:dev, not dev"
FENCE = "```"


def rule_body(place: str = "lint", pulls: str = "41,57", sections: Mapping[str, str | None] | None = None) -> str:
    """A proposal body as rule-proposal.md writes it; a section given None is left out, one given text
    replaces its content"""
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


def run_proposal(tmp_path: Path, body: str, issues: list[Any] | None = None, *flags: str) -> tuple[int, str, Forge]:
    """proposal's exit code and its text over a forge holding issues, or for a refusal its exit code and
    its refusal's message, and the forge"""
    path = tmp_path / "body.md"
    path.write_text(body, encoding="utf-8")
    github = forge([], issues=issues or [])
    found = commands.find(["script", "retro", "proposal", str(path), "--repo", REPO, "--bot", APP, *flags])
    assert found is not None
    out = io.StringIO()

    def load(_: str) -> Any:
        class Bound:
            HELP = proposal_command.HELP

            @staticmethod
            def run(argv: list[str]) -> Any:
                return proposal_command.run(argv, github.command, no_permission)

        return Bound

    code = entry.execute(found, out, io.StringIO(), load)
    told = json.loads(out.getvalue())
    if not told["ok"]:
        return code, told["refusals"][0]["message"] + "; " + str(told["refusals"][0]["fix"]), github
    return code, told_text(told), github


def told_text(told: dict[str, Any]) -> str:
    """The proposal's JSON as its text prints it"""
    if told["duplicate"] is not None:
        earlier = told["duplicate"]
        return f"DUPLICATE #{earlier['number']} ({earlier['state']}): {earlier['title']}\n"
    if told["outcome"] == "full":
        return f"FULL: {told['waiting']} proposals wait on an answer\n"
    return f"{told['title']}\n"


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
        pytest.param(rule_body() + "\n## Rule\n\nagain\n", "the Rule section appears twice", id="a section twice"),
    ],
)
def test_s077_6_a_malformed_body_is_refused_naming_its_fault_and_reads_nothing(
    tmp_path: Path, body: str, fault: str
) -> None:
    code, said_, github = run_proposal(tmp_path, body)
    assert code == 2
    assert fault in said_ and "fix the body and check it again" in said_
    assert github.calls == []


def test_s077_6_a_rule_of_200_characters_on_one_line_passes(tmp_path: Path) -> None:
    rule = "x" * 200
    assert run_proposal(tmp_path, rule_body(sections={"Rule": rule}))[:2] == (0, f"Rule: {rule}\n")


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
    tmp_path: Path, sections: dict[str, str | None], fault: str
) -> None:
    for place in ("lint", "type", "import", "test"):
        code, said_, github = run_proposal(tmp_path, rule_body(place, sections=sections))
        assert (code, github.calls) == (2, []), place
        assert fault in said_, (place, said_)


def test_s077_7_a_prose_body_needs_why_prose_and_none_of_the_check_sections(tmp_path: Path) -> None:
    assert "Enforced by" not in rule_body(place="prose")
    assert run_proposal(tmp_path, rule_body(place="prose"))[:2] == (0, f"Rule: {RULE}\n")
    in_cap = rule_body(sections={"Shown failing": output(30)})  # 30 lines of output is within the cap
    assert run_proposal(tmp_path, in_cap)[:2] == (0, f"Rule: {RULE}\n")
    for why in (None, "", "\n  \n"):
        code, said_, _ = run_proposal(tmp_path, rule_body("prose", sections={"Why prose": why}))
        assert code == 2
        assert "a prose proposal needs a non-empty Why prose section" in said_


def test_s077_8_a_rule_proposed_before_in_any_state_is_a_duplicate(tmp_path: Path) -> None:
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
        code, out, github = run_proposal(tmp_path, rule_body(), issues)
        assert code == 1  # S-077-8
        assert out == f"DUPLICATE #12 ({shown}): Rule:  in APPS/api, the dev-script is start:dev not dev.\n"
        assert [c[:2] for c in github.calls] == [["api", "--paginate"]]
    # an outsider's issue with the same title is no Proposed issue
    issues = [proposal_issue(30, f"Rule: {RULE}", association="NONE", login="zed")]
    assert run_proposal(tmp_path, rule_body(), issues)[:2] == (0, f"Rule: {RULE}\n")


def test_s077_9_three_open_proposals_waiting_on_an_answer_hold_back_another(tmp_path: Path) -> None:
    waiting = [proposal_issue(n, f"Rule: rule {n}", "open", None, "needs-decision") for n in (21, 22, 23)]
    others = [
        proposal_issue(24, "Rule: rule 24"),  # open without needs-decision
        proposal_issue(25, "Rule: rule 25", "closed", "completed", "needs-decision"),  # closed
        proposal_issue(26, "Rule: rule 26", "open", None, "needs-decision", association="NONE", login="zed"),
    ]
    assert run_proposal(tmp_path, rule_body(), waiting + others)[:2] == (1, "FULL: 3 proposals wait on an answer\n")
    assert run_proposal(tmp_path, rule_body(), waiting[:2] + others)[:2] == (0, f"Rule: {RULE}\n")
    assert run_proposal(tmp_path, rule_body(), waiting + others, "--max-open", "4")[:2] == (0, f"Rule: {RULE}\n")
    code, out, _ = run_proposal(tmp_path, rule_body(), waiting[:1], "--max-open", "1")
    assert (code, out) == (1, "FULL: 1 proposals wait on an answer\n")
    code, said_, github = run_proposal(tmp_path, rule_body(), [], "--max-open", "0")
    assert (code, github.calls) == (2, [])
    assert "--max-open must be at least 1" in said_


def test_s169_25_proposals_view_prints_its_text_and_exits_by_its_outcome(tmp_path: Path) -> None:
    """S-077-8 as spec 169 section 3 declares it: exit 1 for a duplicate and for a full pool, 0 for new"""
    earlier = proposals.Proposed(12, f"Rule: {RULE}", "u", (1, 2), "lint", proposals.State.DECLINED)
    check = proposal_command.ProposalCheck
    duplicate = check(proposal_command.NAME, proposal_command.Outcome.DUPLICATE, f"Rule: {RULE}", earlier, 0)
    full = check(proposal_command.NAME, proposal_command.Outcome.FULL, f"Rule: {RULE}", None, 3)
    new = check(proposal_command.NAME, proposal_command.Outcome.NEW, f"Rule: {RULE}", None, 0)
    assert [(exit_code(r), as_text(r)) for r in (duplicate, full, new)] == [
        (1, f"DUPLICATE #12 (declined): Rule: {RULE}\n"),
        (1, "FULL: 3 proposals wait on an answer\n"),
        (0, f"Rule: {RULE}\n"),
    ]
    told = as_json(duplicate)
    assert (told["ok"], told["command"], told["outcome"], told["duplicate"]["number"]) == (
        True,
        "script retro proposal",
        "duplicate",
        12,
    )


def test_proposal_refuses_a_body_file_it_cant_read(tmp_path: Path) -> None:
    code, said_, github = run_proposal(tmp_path, "")
    (tmp_path / "body.md").unlink()
    found = commands.find(["script", "retro", "proposal", str(tmp_path / "missing.md"), "--repo", REPO])
    assert found is not None
    out = io.StringIO()
    assert entry.execute(found, out, io.StringIO()) == 2
    assert "can't read" in json.loads(out.getvalue())["refusals"][0]["message"]
    binary = tmp_path / "binary.md"
    binary.write_bytes(b"\xff\xfe" + asks.rule_proposal("1,2", "lint").encode() + b"\n")
    found = commands.find(["script", "retro", "proposal", str(binary), "--repo", REPO])
    assert found is not None
    out = io.StringIO()
    assert entry.execute(found, out, io.StringIO()) == 2  # not 1, which is a well-formed body held back
    assert "isn't UTF-8 text" in json.loads(out.getvalue())["refusals"][0]["message"]
    assert (code, github.calls) == (2, [])  # an empty body is malformed, and reads nothing


def test_s169_25_a_result_with_no_findings_prints_none() -> None:
    found = Findings(findings_command.NAME, REPO, findings_command.Since(END, END, 1), (), ())
    assert as_text(found).splitlines()[1:] == ["  none", "Proposed: none"]
