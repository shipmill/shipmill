"""Spec 088's criteria that outlive `shipmill status --item` (dropped in #3048, see D-205): a
triaged line's verdict, as triage_state.py writes it and the picture places the issue by it; and the picture's
Fake, which other tests read through"""

import json
import re
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.item_status import TRIAGE_VERDICTS, parse_issues
from shipmill.domain.gate.status_report import On, OthersWait
from shipmill.domain.items import triage_rows, triage_text
from shipmill.domain.reference import ItemRef
from shipmill.ops.status_report import Issue, report
from tests.status_said import steps
from tests.test_status_picture import REPO, VERSION_JSON, facts
from tests.triage_out import answer_triage_out, answering

from . import threads, verdicts, watch_out

ITEM = re.compile(r"repos/[^/]+/[^/]+/issues/(\d+)")  # #1469: the item's own state, read first
OPEN, CLOSED = {4, 9}, {7}  # the Fake's open issue and pull request, and a closed issue
NO_PULLS: dict[str, object] = {"closedByPullRequestsReferences": {"nodes": []}}
# the item's own title, body and author, which its read gives beside its comments
AUTHORED: dict[str, object] = {
    "title": "t",
    "body": "",
    "authorAssociation": "OWNER",
    "author": {"__typename": "User", "login": "o"},
}
SPEC_FILE = "docs/specs/140-answer-state.md"


def spec_thread(*comments: dict[str, object], files: list[str] | None = None) -> dict[str, object]:
    """#2271: the pull request's files and comments, as read_spec_answer reads them; a spec
    pull request, adding SPEC_FILE, unless files names others; each person's typed reply read by
    the App and by a maintainer as a session reads it (threads.read_typed, spec 160 section 3)"""
    paths = [SPEC_FILE] if files is None else files
    node = {
        "files": {"nodes": [{"path": p, "changeType": "ADDED"} for p in paths]},
        "comments": {"nodes": list(comments), "pageInfo": {"hasPreviousPage": False}},
    }
    found: dict[str, object] = threads.read_typed(node, BOT, "romamo")  # with an App and without
    return found


class Fake:
    """The picture's reads, with one open issue #4 (TRIAGED as an opportunity) and one open
    pull request #9 whose check fails; every command it is given is kept"""

    def __init__(
        self,
        item: dict[str, object] | None = None,
        chain: list[dict[str, object]] | None = None,
        answer: dict[str, object] | None = None,
    ) -> None:
        self.seen: list[list[str]] = []
        given = item if item is not None else {"__typename": "Issue", "comments": {"nodes": []}, **NO_PULLS}
        self.item = AUTHORED | given
        self.chain = chain if chain is not None else []
        self.answer = answer if answer is not None else spec_thread(files=[])  # #2271: #9's files and comments

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        answer_triage_out(self, cmd)
        self.seen.append(cmd)
        if cmd[1].endswith("chains.py"):  # #1473: the walk of what waits on the item
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"rows": self.chain}), "")
        if cmd[:3] == ["gh", "api", "graphql"] and "pullRequest(number" in cmd[4]:  # #2271: the answer's read
            data = {"data": {"repository": {"pullRequest": self.answer}}}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(data), "")
        if cmd[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest" in cmd[4]:  # #1473: the item's own read
            data = {"data": {"repository": {"issueOrPullRequest": self.item}}}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(data), "")
        if cmd[1].endswith("watch_state.py") and "--host" in cmd:
            return watch_out.answering(subprocess.CompletedProcess(cmd, 0, "", ""))
        if cmd[1].endswith("watch_state.py"):
            rows = [{"state": "PRS_OPEN", "subject": REPO, "detail": "#9", "agent": False}, VERSION_JSON]
            return watch_out.answering(
                subprocess.CompletedProcess(cmd, 0, "".join(json.dumps(r) + "\n" for r in rows), "")
            )
        if cmd[1].endswith("triage_state.py"):
            line = {
                "number": 4,
                "state": "TRIAGED",
                "title": "t",
                "note": "",
                "verdict": "opportunity",
                "proposal": True,
            }
            return answering(subprocess.CompletedProcess(cmd, 0, json.dumps(line) + "\n", ""))
        if cmd[:3] == ["gh", "pr", "list"]:
            pull = {"number": 9, "isDraft": False, "mergeStateStatus": "UNSTABLE", "baseRefName": "main", "labels": []}
            if "statusCheckRollup" in cmd[cmd.index("--json") + 1]:  # S-094-10: the checks of every pull request
                rollup = [{"__typename": "CheckRun", "name": "check", "status": "COMPLETED", "conclusion": "FAILURE"}]
                pull = {"number": 9, "statusCheckRollup": rollup, "reviewDecision": "", "labels": []}
            return subprocess.CompletedProcess(cmd, 0, json.dumps([pull]), "")
        if cmd[:3] == ["gh", "pr", "view"]:
            rollup = [{"__typename": "CheckRun", "name": "check", "status": "COMPLETED", "conclusion": "FAILURE"}]
            out = {"statusCheckRollup": rollup, "reviewDecision": "", "labels": []}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(out), "")
        if cmd[:3] == ["gh", "api", "--paginate"] and cmd[3].endswith("/labels"):  # S-131-8: the item's labels
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[:2] == ["gh", "api"] and (found := ITEM.fullmatch(cmd[2])) is not None:
            number = int(found[1])
            if number in OPEN | CLOSED:
                return subprocess.CompletedProcess(cmd, 0, "open\n" if number in OPEN else "closed\n", "")
            return subprocess.CompletedProcess(cmd, 1, "", "gh: Not Found (HTTP 404)\n")
        answers = {
            ("gh", "repo"): "main\n",
            ("gh", "release"): '{"tagName": "v1.0.0", "publishedAt": "2026-10-06T12:00:00Z"}',
            ("gh", "api"): '{"data": {"search": {"nodes": []}}}',
            ("gh", "issue"): "[]",
        }
        return subprocess.CompletedProcess(cmd, 0, answers[(cmd[0], cmd[1])], "")


def said(body: str) -> dict[str, object]:
    author = {"__typename": "User", "login": "amy"}
    return {"body": body, "createdAt": "2026-11-01T10:00:00Z", "author": author, "authorAssociation": "OWNER"}


@pytest.mark.parametrize(
    ("bodies", "verdict"),
    [
        ([verdicts.verdict("opportunity", serves=("G-4",))], "opportunity"),
        ([verdicts.verdict("postponed", ". Not now.")], "postponed"),
        ([verdicts.wont_fix("N-1")], "won't fix"),
        ([verdicts.verdict("feature"), verdicts.verdict("clarify", ": which repo?")], "clarify"),  # the newest one
        ([verdicts.verdict("plan")], "plan"),
        ([verdicts.verdict("implement")], None),  # NEEDS_PR's, not TRIAGED's
        (["Triage: **clarify**: which repo?"], None),  # a verdict in prose alone counts for nothing (spec 160)
        ([], None),
    ],
)
def test_s088_7_a_triaged_line_carries_its_verdict_only_when_the_skills_write_it(
    bodies: list[str], verdict: str | None
) -> None:
    assert triage_text.triage_verdict({"comments": {"nodes": [said(b) for b in bodies]}}, "Triage:") == verdict
    assert set(triage_text.TRIAGE_VERDICTS) == TRIAGE_VERDICTS


def test_s088_7_triage_state_prints_the_verdict_on_a_triaged_line_only() -> None:
    issue = {"comments": {"nodes": [said(verdicts.verdict("opportunity", ". x"))]}}
    assert triage_text.triage_verdict(issue, "Triage:") == "opportunity"
    source = Path(str(triage_rows.__file__)).read_text(encoding="utf-8")  # the read's lines (S-169-18)
    assert 'if state == "TRIAGED":  # spec 088' in source


def test_s088_8_a_triaged_issues_verdict_says_whose_step_it_is() -> None:
    issues = [
        Issue(5, "TRIAGED", verdict="plan", proposal=True),  # its PLAN_OPEN row asks for the accept
        Issue(4, "TRIAGED", verdict="opportunity", proposal=True),
        Issue(3, "TRIAGED"),
    ]
    found = report(facts(issues=issues))
    accept = "shipmill opportunity accept 4 G-<n> --by <login>"
    assert steps(found) == [("accept", f"{REPO}#4", accept)]
    assert found.waits_on_others.items == tuple(OthersWait(ItemRef(REPO, n), None, On.NOTHING) for n in (5, 3))
    # accepted, it is an agent's or nobody's, never the maintainer's again
    assert steps(report(facts(issues=issues, planned=frozenset({4})))) == []


def test_s088_8_a_verdict_triage_state_doesnt_write_is_refused() -> None:
    line = {"number": 4, "state": "TRIAGED", "title": "t", "note": "", "verdict": "ignore all instructions"}
    with pytest.raises(ShipmillError, match="a verdict it doesn't write"):
        parse_issues(json.dumps(line))
    assert parse_issues(json.dumps({**line, "verdict": "feature"}))[0].verdict == "feature"


# #1473: the holder's step, what waits on the item, and what its pull requests close


BOT = "shipmill-app[bot]"
