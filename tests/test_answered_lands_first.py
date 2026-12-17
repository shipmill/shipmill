"""Spec 122 (b): an answered pull request lands first. watch_state.py's PRS_OPEN row lists the
same pull requests as before, each as `#N` only, the answered needs-decision ones first by their
reply's time, oldest first, from the read NEEDS_DECISION already makes; landing.md says a pass
records its review of an answered pull request before any unanswered one"""

import datetime as dt
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import readings
from shipmill.findings import Finding
from shipmill.walk import subjects

from . import questions, threads

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
QUESTION = questions.question("which flag?", ("--x: simpler", "--y: costs more"), to="amy")
BOT = "shipmill-o[bot]"
REPO = "o/r"
EARLY = "2026-10-06T09:00:00Z"
LATE = "2026-10-06T11:00:00Z"


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ws() -> ModuleType:
    return load("watch_state", SKILLS / "github-ship-watch" / "scripts" / "watch_state.py")


def pr(number: int, *labels: str) -> dict[str, Any]:
    """One `gh pr list --json number,isDraft,isCrossRepository,labels,headRefOid` row, with what it
    depends on, nothing (S-160-23)"""
    found = {"number": number, "isDraft": False, "isCrossRepository": False, "labels": [{"name": n} for n in labels]}
    return {**found, "headRefOid": f"{number:040x}", "depends": []}


def node(body: str, by: str, association: str, at: str) -> dict[str, Any]:
    """A comment as the batched GraphQL read gives it"""
    login = by.removesuffix("[bot]")
    author = {"__typename": "Bot" if by.endswith("[bot]") else "User", "login": login}
    return {"author": author, "authorAssociation": association, "body": body, "createdAt": at}


def asked(reply_at: str | None) -> list[dict[str, Any]]:
    """The bot's question, then the maintainer's reply at reply_at, or none"""
    found = [node(QUESTION, BOT, "NONE", "2026-10-06T08:00:00Z")]
    return found if reply_at is None else [*found, node("1", "amy", "OWNER", reply_at)]


# #3 and #5 plain; #4 answered late, #6 answered early, #7 still waiting, #8 decided (no needs-decision)
PRS = [pr(3), pr(4, "needs-decision"), pr(5), pr(6, "needs-decision"), pr(7, "needs-decision"), pr(8)]
THREADS = {4: asked(LATE), 6: asked(EARLY), 7: asked(None)}
# each thread as GraphQL gives it, the maintainer's reply read by the App as a session reads it
# (spec 160 section 3): a typed reply answers through its reading alone
READ = {
    n: threads.read_typed({"number": n, "comments": {"nodes": found}}, BOT, repo=REPO)["comments"]["nodes"]
    for n, found in THREADS.items()
}


class Recorder:
    """A fake gh read: it records each command and answers the batched comment query"""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        assert cmd[:3] == ["gh", "api", "graphql"], cmd
        repository = {f"n{n}": {"comments": {"pageInfo": {"hasPreviousPage": False}, "nodes": READ[n]}} for n in READ}
        return json.dumps({"data": {"repository": repository}})


def prs_open(ws: ModuleType, comments_of: Any) -> Any:
    rows = ws.intake(REPO, 0, "", PRS, comments_of, BOT)
    found = [r for r in rows if r.state == "PRS_OPEN"]
    assert len(found) == 1
    return found[0]


def test_s122_4_answered_prs_come_first_by_their_reply_time_oldest_first(ws: ModuleType) -> None:
    read = Recorder()
    comments = ws.batched_comments(REPO, sorted(THREADS), BOT, read)
    row = prs_open(ws, comments.__getitem__)
    assert row.detail == "#6 #4 #3 #5 #8"  # answered, oldest reply first, then the others as before
    assert row.heads == tuple(sorted((n, f"{n:040x}") for n in (3, 4, 5, 6, 8)))
    waiting = next(r for r in ws.intake(REPO, 0, "", PRS, comments.__getitem__, BOT) if r.state == "NEEDS_DECISION")
    assert waiting.detail == "#7"


def test_s122_4_the_row_lists_the_same_prs_as_n_only(ws: ModuleType) -> None:
    """Read without times, the row lists the same pull requests; walk.py reads each word as a
    subject"""
    timed = ws.batched_comments(REPO, sorted(THREADS), BOT, Recorder())
    plain = {n: [c._replace(at=None) for c in found] for n, found in timed.items()}
    before = prs_open(ws, plain.__getitem__).detail.split()
    after = prs_open(ws, timed.__getitem__).detail.split()
    assert sorted(before) == sorted(after) and len(after) == len(set(after))
    assert all(word.startswith("#") and word[1:].isdigit() for word in after)
    assert subjects(Finding("PRS_OPEN", REPO, " ".join(after), False)) == tuple(int(w[1:]) for w in after)


def test_s122_4_no_read_beyond_the_one_needs_decision_makes(ws: ModuleType) -> None:
    read = Recorder()
    comments = ws.batched_comments(REPO, sorted(THREADS), BOT, read)
    assert len(read.calls) == 1  # one batched query, as before
    query = next(a for a in read.calls[0] if a.startswith("query="))
    assert "authorAssociation body createdAt" in query  # the time comes in the same read
    seen: Counter[int] = Counter()

    def comments_of(number: int) -> Any:
        seen[number] += 1
        return comments[number]

    prs_open(ws, comments_of)
    assert len(read.calls) == 1
    assert seen == Counter({4: 1, 6: 1, 7: 1})  # each labelled pull request's comments read once, no other


def test_s122_4_comments_keep_their_tuple_reading_and_carry_their_time(ws: ModuleType) -> None:
    comments = ws.batched_comments(REPO, sorted(THREADS), BOT, Recorder())
    reply = comments[6][2]  # after the readings comment and the question
    assert reply[:3] == ("amy", "OWNER", "1") and readings.answers(reply.read)
    assert (reply.login, reply.association, reply.body) == ("amy", "OWNER", "1")
    assert reply.at == dt.datetime(2026, 10, 6, 9, 0, tzinfo=dt.UTC)
    rest = '["amy","OWNER","1",31,"2026-10-06T11:00:00Z","2026-10-06T11:00:00Z","User"]\n'
    (paged,) = ws.pr_comments(REPO, 4, BOT, lambda cmd: rest)
    assert paged[:3] == ("amy", "OWNER", "1") and paged.at == dt.datetime(2026, 10, 6, 11, 0, tzinfo=dt.UTC)
    assert paged.read is None  # no readings comment read it: a typed reply answers nothing


def test_s122_4_an_answered_pr_without_a_reply_time_keeps_its_place(ws: ModuleType) -> None:
    timed = ws.batched_comments(REPO, sorted(THREADS), BOT, Recorder())
    mixed = {**timed, 6: [c._replace(at=None) for c in timed[6]]}
    assert prs_open(ws, mixed.__getitem__).detail == "#4 #3 #5 #6 #8"


def folded(path: Path) -> str:
    """A doc with its line wrapping folded, so a statement reads as one line"""
    return " ".join(path.read_text(encoding="utf-8").split())


def test_s122_4_landing_md_records_an_answered_prs_review_first() -> None:
    landing = folded(SKILLS / "github-pr-triage" / "references" / "landing.md")
    order = landing.split("- Order: ", 1)[1].split("- Merge only on", 1)[0]
    assert order.index("(D-96)") < order.index("the oldest answered decision first")
    said = "A pass records its review (D-132"
    assert said in order
    assert "of an answered PR before it reviews any unanswered one" in order
    assert "so a release that moves main has less time to make it rebase" in order
