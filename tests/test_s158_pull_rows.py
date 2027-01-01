"""#2939, spec 158: the production rules (`item_rules.TriageRules`) give a pull request its waiting row from
its facts, as `status --item` reads the watch row that names it, and a warm reader of the item
cache reads no GitHub for the rules' repo reads (`store.answers.StoredReads`): S-158-14 and S-158-11
on this version's rules, not on fixture rules"""

import datetime as dt
import json
import re
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import items_show, state_watch
from shipmill.domain import author as domain_author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.merge_verdict import GateError
from shipmill.domain.items import item as items_item
from shipmill.domain.items import item_rules, label
from shipmill.domain.items import state as items_state
from shipmill.domain.items.holder import Holder
from shipmill.domain.items.item import ItemFacts
from shipmill.domain.items.kind import Kind
from shipmill.domain.items.walk import GateRecord
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_facts
from shipmill.ops.label_move import WITHDRAWN
from shipmill.policy import role_table
from shipmill.store.answers import ANSWER_AGE, StoredReads
from shipmill.store.cache import Cache, Mode

from . import answer_shown, questions, threads, triage_rules, verdicts
from . import test_2857_ready_unreviewed as unreviewed_case
from . import watch_out as watch
from .test_s158_item_cache import HEAD_A, LOCAL, REPO, T0, Clock, Forge, iso, ref
from .test_s158_triage_facts import BOT, author, said
from .test_triage_state import backward, tag

NOW = T0 + dt.timedelta(minutes=4)
DAY = dt.timedelta(days=1)
RETRY = dt.timedelta(hours=24)
ISSUE, BLOCKER, PULL = 4, 11, 9  # S-149-3's fixture: #4 waits on #11, whose pull request #9 waits on the maintainer
OWNER = domain_author.Author("amy", domain_author.Association.OWNER)
STABLE = tag("v1.0.0", "2026-12-01T00:00:00Z")


class GitHub:
    """A GraphQL runner answering the tags query, counting each call; once ``down`` it raises"""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.down = False

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        if self.down:
            raise AssertionError(f"no GitHub read: {query[:60]!r}")
        self.asked.append(query)
        return {"data": {"repository": {"tags": backward([STABLE])}}}


def no_process(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"no command runs: {cmd}")


def issue(number: int, **fields: Any) -> ItemFacts:
    return ItemFacts(ref(number), Kind.ISSUE, title=f"issue {number}", updated_at=iso(T0), **fields)


def pull(number: int, labels: Sequence[str] = (), **fields: Any) -> ItemFacts:
    head = items_item.PullFacts(HEAD_A, "main", False, items_item.MergeState.BLOCKED, items_item.Rollup.PENDING)
    return ItemFacts(
        ref(number),
        Kind.PULL,
        title=f"pull {number}",
        updated_at=iso(T0),
        pull=head,
        labels=label.Labels.of(labels),
        author=OWNER,
        **fields,
    )


def s149_3(forge: Forge) -> None:
    """S-149-3's fixture as GitHub holds it: an issue its owner postponed, waiting on a blocker
    whose pull request is labelled needs-decision with its question unanswered"""
    postpone = threads.remark(
        verdicts.verdict("postponed", repo=REPO), OWNER, T0 - dt.timedelta(days=2), repo=REPO, id=40
    )
    linked = items_item.LinkedPull(PULL, items_item.PullState.OPEN, items_item.PullLink.WHOLE, author=OWNER)
    forge.put(issue(ISSUE, waits_on=(ref(BLOCKER),), labels=label.Labels.of(["postponed"]), comments=(postpone,)))
    forge.put(issue(BLOCKER, closes=(ref(PULL),), pulls=(linked,)))
    forge.put(pull(PULL, ["needs-decision"]))


@pytest.fixture
def forge() -> Forge:
    found = Forge()
    s149_3(found)
    return found


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def cache(tmp_path: Path, forge: Forge, clock: Clock) -> Iterator[Cache]:
    found = Cache(tmp_path / "shipmill", forge, clock, listed_mounts=LOCAL)
    yield found
    found.close()


def production(cache: Cache, top: Path, github: GitHub) -> item_rules.TriageRules:
    return triage_rules.rules(top, RETRY, StoredReads(cache).through(github), no_process)


# -- S-158-14


def test_s158_14_items_show_on_the_production_rules_places_s149_3(cache: Cache, forge: Forge, tmp_path: Path) -> None:
    shown = answer_shown.show(cache, ref(ISSUE), GateRecord(), production(cache, tmp_path, GitHub()), NOW, DAY)
    assert forge.item_reads == [ref(ISSUE), ref(BLOCKER), ref(PULL)]
    assert shown.reading is not None and shown.placement is not None
    placed = shown.placement
    assert (placed.holder.value, shown.reading.own.value, placed.chain, placed.root) == (
        "maintainer",
        "postponed",
        (BLOCKER, PULL),
        PULL,
    )


def test_s158_14_the_pull_requests_row_is_its_needs_decision_question(cache: Cache, tmp_path: Path) -> None:
    rules = production(cache, tmp_path, GitHub())
    asked = pull(PULL, ["needs-decision"])
    assert rules.pull(asked, {asked.ref: asked}, NOW) == items_state.PullRow("NEEDS_DECISION")
    labelled = pull(PULL)
    assert rules.pull(labelled, {labelled.ref: labelled}, NOW) == items_state.PullRow(None)  # waits on nobody


# -- S-158-11


def test_s158_11_a_warm_items_show_reads_no_github_on_the_production_rules(
    cache: Cache, forge: Forge, clock: Clock, tmp_path: Path
) -> None:
    for n in range(20, 34):  # 14 open pull requests besides the fixture's
        forge.put(pull(n))
    github = GitHub()
    answer_shown.show(cache, ref(ISSUE), GateRecord(), production(cache, tmp_path, github), NOW, DAY)
    assert len(github.asked) == 1  # cold: the tags, for the postponed issue, once
    lists, reads = list(forge.list_reads), list(forge.item_reads)
    github.down = True  # no gh at all from here
    clock.at = T0 + dt.timedelta(minutes=30)  # warm: within the answers' hour (D-196)
    shown = answer_shown.show(cache, ref(ISSUE), GateRecord(), production(cache, tmp_path, github), clock.at, DAY)
    assert shown.reading is not None and shown.reading.item.state == "POSTPONED"
    assert forge.list_reads == lists and len(lists) <= 1
    assert forge.item_reads == reads  # no read per pull request, nor of the drill


def test_stored_reads_keep_whole_answers_for_an_hour(cache: Cache, clock: Clock) -> None:
    github = GitHub()
    run = StoredReads(cache).through(github)
    first = run("query tags", {"owner": "acme", "name": "widget"})
    assert run("query tags", {"name": "widget", "owner": "acme"}) == first  # one answer, however ordered
    assert len(github.asked) == 1
    clock.at = T0 + ANSWER_AGE + dt.timedelta(minutes=1)
    run("query tags", {"owner": "acme", "name": "widget"})
    assert len(github.asked) == 2  # older than an hour: read again


@pytest.mark.parametrize("age", [ANSWER_AGE + dt.timedelta(seconds=1), DAY, -dt.timedelta(seconds=1)])
def test_d196_an_answer_is_served_for_at_most_an_hour(cache: Cache, age: dt.timedelta) -> None:
    with pytest.raises(ValueError, match="D-196"):
        StoredReads(cache, age)
    assert StoredReads(cache, dt.timedelta(0)) is not None  # --fresh reads every answer


def test_stored_reads_keep_no_answer_with_errors(cache: Cache) -> None:
    calls: list[str] = []

    def limited(query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        calls.append(query)
        return {"errors": [{"type": "RESOURCE_LIMITS_EXCEEDED"}]}

    run = StoredReads(cache).through(limited)
    run("query", {})
    run("query", {})
    assert len(calls) == 2


def test_stored_reads_keep_nothing_in_a_read_only_cache(tmp_path: Path, forge: Forge, clock: Clock) -> None:
    folder = tmp_path / "shipmill"
    Cache(folder, forge, clock, listed_mounts=LOCAL).close()
    folder.chmod(0o500)
    try:
        cache = Cache(folder, forge, clock, listed_mounts=LOCAL)
        assert cache.mode in (Mode.READ_ONLY, Mode.NONE)  # mode=ro, or none where WAL can't open it
        github = GitHub()
        run = StoredReads(cache).through(github)
        run("query", {})
        run("query", {})
        assert len(github.asked) == 2
        cache.close()
    finally:
        folder.chmod(0o700)


# -- a pull request's waiting row is the one status --item reads


AMY_ROLES = ("--role", "maintainer=amy")
OTHER = "acme/lib"
SPLIT = ("acme", "widget")  # REPO as triage's readers take it


@dataclass(frozen=True)
class Case:
    """One open pull request as GitHub holds it: its labels, draft, fork, author, assignees, its
    body and comments, and the reader's flags and land level"""

    labels: tuple[str, ...] = ()
    draft: bool = False
    fork: bool = False
    by: str = "amy"
    assignees: tuple[str, ...] = ()
    body: str = ""
    comments: tuple[dict[str, Any], ...] = ()
    flags: tuple[str, ...] = ("--bot-login", BOT, *AMY_ROLES)
    land: str | None = "act"
    states: Mapping[str, str] = field(default_factory=dict)  # each item it names: OPEN or CLOSED
    unreviewed: bool = False  # #2857: the merge gate reads it UNREVIEWED (D-239)


DECIDED = questions.decided("triage-verdict", dt.datetime(2026, 12, 1, tzinfo=dt.UTC))
QUESTION = questions.question()
RELAYED_VETO = marked(question_family.relay_pair(REPO, by="amy", own=True, veto=True))
UNREAD = {**said("Yes, go", minute=1), "databaseId": 77}

SECOND = questions.question("a second question, dropped later")
TAKEN_BACK = marked(f"{WITHDRAWN}\nAnother item decided it")
RELAY = marked(question_family.relay_pair(REPO, by="amy", option=1))
# `shipmill wait`'s holds on the pull request (S-160-23)
WAITS_12 = threads.waits_on("acme/widget#12", "it lands first", repo="acme/widget")
WAITS_13 = threads.waits_on("acme/widget#13", "it lands first", repo="acme/widget")
WAITS_14 = threads.waits_on("acme/widget#14", "it lands first", repo="acme/widget")
WAITS_OTHER = threads.waits_on(f"{OTHER}#3", "it lands first", repo="acme/widget")


def read(*comments: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """comments, each person's read by the App as a session reads it (threads.typed), its
    readings comment first (spec 160 section 3)"""
    return tuple(
        threads.read_typed({"number": 9, "comments": {"nodes": list(comments)}}, BOT, repo=REPO)["comments"]["nodes"]
    )


CASES = {
    "plain": Case(),
    "asked, no question": Case(("needs-decision",)),
    "asked by the bot": Case(("needs-decision",), comments=(said(QUESTION, BOT, "NONE"),)),
    "asked and answered": Case(("needs-decision",), comments=read(said(QUESTION, BOT, "NONE"), said("yes", minute=1))),
    # #3386, D-182: a withdrawn question is gone, the question before it is the open one
    "answered, a second question withdrawn": Case(
        ("needs-decision",),
        comments=read(
            said(QUESTION, BOT, "NONE"),
            said("1", minute=1),
            said(SECOND, BOT, "NONE", 2),
            said(TAKEN_BACK, BOT, "NONE", 3),
        ),
    ),
    "answered by a relay, a second question withdrawn": Case(
        ("needs-decision",),
        comments=(
            said(QUESTION, BOT, "NONE"),
            said(RELAY, BOT, "NONE", 1),
            said(SECOND, BOT, "NONE", 2),
            said(TAKEN_BACK, BOT, "NONE", 3),
        ),
    ),
    "asked, a second question answered and withdrawn": Case(
        ("needs-decision",),
        comments=read(
            said(QUESTION, BOT, "NONE"),
            said(SECOND, BOT, "NONE", 1),
            said("1", minute=2),
            said(TAKEN_BACK, BOT, "NONE", 3),
        ),
    ),
    "answered, an outsider's withdrawal": Case(
        ("needs-decision",),
        comments=read(
            said(QUESTION, BOT, "NONE"),
            said("1", minute=1),
            said(SECOND, BOT, "NONE", 2),
            said(TAKEN_BACK, "eve", "NONE", 3),
        ),
    ),
    "an unread answer, a second question withdrawn": Case(
        ("needs-decision",),
        comments=(
            said(QUESTION, BOT, "NONE"),
            UNREAD,
            said(SECOND, BOT, "NONE", 2),
            said(TAKEN_BACK, BOT, "NONE", 3),
        ),
    ),
    "a fork, trusted only": Case(fork=True, flags=("--bot-login", BOT, "--trusted-only")),
    "a fork": Case(fork=True),
    "vetoed": Case(("decided",), comments=read(said(DECIDED, BOT, "NONE"), said("veto: no", minute=1))),
    # #3382, D-103: a relayed veto is the maintainer's own, so nobody is asked to merge it
    "vetoed by a relay, ready under propose": Case(
        ("decided", "shipmill-ready"),
        comments=(said(DECIDED, BOT, "NONE"), said(RELAYED_VETO, BOT, "NONE", 1)),
        land="propose",
    ),
    # #3384, S-160-13: an answer no reading covers is read before the maintainer is waited on
    "asked, the answer unread": Case(("needs-decision",), comments=(said(QUESTION, BOT, "NONE"), UNREAD)),
    "asked, the answer unread, ready under propose": Case(
        ("needs-decision", "shipmill-ready"), comments=(said(QUESTION, BOT, "NONE"), UNREAD), land="propose"
    ),
    "asked, an outsider's reply": Case(
        ("needs-decision",),
        comments=(said(QUESTION, BOT, "NONE"), {**said("yes", "eve", "NONE", 1), "databaseId": 77}),
    ),
    "the bot's draft": Case(draft=True, by=BOT),
    "the bot's draft, held": Case(
        draft=True, by=BOT, comments=(said(WAITS_12, BOT, "NONE"),), states={"acme/widget#12": "OPEN"}
    ),
    "the bot's draft, its hold closed": Case(
        draft=True, by=BOT, comments=(said(WAITS_13, BOT, "NONE"),), states={"acme/widget#13": "CLOSED"}
    ),
    "the bot's draft, an outsider's hold": Case(
        draft=True, by=BOT, comments=(said(WAITS_12, "eve", "NONE"),), states={"acme/widget#12": "OPEN"}
    ),
    "the bot's draft, asked": Case(("needs-decision",), draft=True, by=BOT, comments=(said(QUESTION, BOT, "NONE"),)),
    "a person's draft": Case(draft=True),
    # S-160-23: a person's pull request depends on shipmill's waits-on pair, never a Depends on line
    "depends on an open issue": Case(comments=(said(WAITS_12, BOT, "NONE"),), states={"acme/widget#12": "OPEN"}),
    "depends on a closed issue": Case(comments=(said(WAITS_13, BOT, "NONE"),), states={"acme/widget#13": "CLOSED"}),
    "depends on another repo's": Case(comments=(said(WAITS_OTHER, BOT, "NONE"),), states={f"{OTHER}#3": "OPEN"}),
    "depends on an item unread": Case(comments=(said(WAITS_14, BOT, "NONE"),)),
    "a Depends on line alone": Case(body="Depends on #12", states={"acme/widget#12": "OPEN"}),
    "a person's, the maintainer's": Case(("human", "role:maintainer"), assignees=("amy",)),
    "a person's": Case(("human",), assignees=("dee",)),
    "a person's, no assignee": Case(("human",)),
    "ready under propose": Case(("shipmill-ready",), land="propose"),
    "ready under act": Case(("shipmill-ready",), land="act"),
    # #2857, D-239: an agent's code pull request the merge gate reads UNREVIEWED is a session's to review
    "an agent's, ready under propose, the gate reads it unreviewed": Case(
        ("shipmill-ready",), by=BOT, land="propose", unreviewed=True
    ),
    "an agent's, ready under propose, reviewed at its head": Case(("shipmill-ready",), by=BOT, land="propose"),
}


def node(number: int, case: Case) -> dict[str, Any]:
    """The pull request's node as the item cache's full read (PULL_FACTS) gives it"""
    bot = case.by == BOT
    return {
        "number": number,
        "title": "Change",
        "body": case.body,
        "state": "OPEN",
        "closedAt": None,
        "updatedAt": iso(T0),
        "author": author(case.by, bot),
        "authorAssociation": "NONE" if bot else "OWNER",
        "labels": {"nodes": [{"name": n} for n in case.labels]},
        "headRefOid": HEAD_A,
        "baseRefName": "main",
        "isDraft": case.draft,
        "mergeStateStatus": "CLEAN",
        "isCrossRepository": case.fork,
        "assignees": {"nodes": [{"login": a} for a in case.assignees]},
        "commits": {"nodes": []},
        "comments": {"nodes": list(case.comments)},
    }


def listed(number: int, case: Case) -> dict[str, Any]:
    """The pull request as watch_state.py's gh pr list reads it"""
    login = case.by.removesuffix("[bot]")
    return {
        "number": number,
        "isDraft": case.draft,
        "isCrossRepository": case.fork,
        "labels": [{"name": n} for n in case.labels],
        "headRefOid": HEAD_A,
        "assignees": [{"login": a} for a in case.assignees],
        "author": {"login": login, "is_bot": case.by == BOT},
        "depends": [str(ItemRef(f"{o}/{n}", k)) for o, n, k in item_facts.pull_depends(node(number, case), SPLIT, BOT)],
    }


def status_row(number: int, case: Case) -> items_state.PullRow:
    """The row `status --item` reads for the pull request: the first of watch_state.py's rows,
    in the walk's order, that names it (walk.row_names), kept when model.WAITING keys it, with
    walk's pull_row's draft, maintainer and elsewhere"""
    comments = item_rules.comment_tuples({"comments": {"nodes": list(case.comments)}}, BOT)
    states = {tuple(re.split(r"[/#]", r)): s for r, s in case.states.items()}

    def hold_states(asked: set[tuple[str, str, int]]) -> dict[tuple[str, str, int], str]:
        return {r: states[(r[0], r[1], str(r[2]))] for r in asked if (r[0], r[1], str(r[2])) in states}

    rows = watch.intake(
        REPO,
        0,
        "",
        [listed(number, case)],
        lambda n: comments,
        bot_login=BOT,
        trusted_only="--trusted-only" in case.flags,
        land=case.land,
        hold_states=hold_states,
        maintainers=frozenset({"amy"}) if "maintainer=amy" in case.flags else frozenset(),
        unreviewed=lambda n: case.unreviewed,  # the merge gate's review read (#2857)
    )
    place = {kind: i for tier in watch.TIERS.values() for i, kind in enumerate(tier)}
    tiers = {kind: t for t, kinds in watch.TIERS.items() for kind in kinds}
    ordered = sorted(rows, key=lambda r: (tiers.get(r.state, 99), place.get(r.state, 99)))
    found: tuple[str, str] | None = None
    for row in ordered:
        if row.state == "PRS_PARKED":
            for part in row.detail.split("; "):
                word, _, rest = part.partition(" ")
                if any(int(m[1]) == number for m in re.finditer(r"#(\d+)(?: \(([^)]*)\))?", rest)):
                    found = found or (f"PRS_PARKED {word}", part)
        elif re.search(rf"#{number}\b", row.detail):
            found = found or (row.state, row.detail)
    name = None if found is None or found[0] not in items_state.WAITING else found[0]
    refs = [] if found is None else re.findall(r"[\w.-]+/[\w.-]+#[1-9]\d*", found[1])
    values = [v for f, v in zip(case.flags, case.flags[1:], strict=False) if f == "--role"]
    roles = role_table.parsed(values) if values else None
    mine = set() if roles is None else {u.casefold() for u in (*roles["maintainer"][0], *roles["maintainer"][1])}
    return items_state.PullRow(
        name,
        draft=case.draft and name is None,
        maintainers="role:maintainer" in case.labels and bool({a.casefold() for a in case.assignees} & mine),
        elsewhere=any(r.split("#")[0].casefold() != REPO for r in refs),
    )


def known_of(case: Case) -> dict[ItemRef, ItemFacts]:
    found: dict[ItemRef, ItemFacts] = {}
    for text, state in case.states.items():
        item = ItemRef.parse(text)
        if state == "OPEN":
            found[item] = ItemFacts(item, Kind.ISSUE, updated_at=iso(T0))
        else:
            found[item] = ItemFacts(
                item,
                Kind.ISSUE,
                open=False,
                updated_at=iso(T0),
                closed_at=iso(T0),
                closed_as=items_item.Closed.COMPLETED,
            )
    return found


@pytest.mark.parametrize("name", list(CASES))
def test_a_pull_requests_waiting_row_is_the_one_status_item_reads(name: str, tmp_path: Path) -> None:
    case = CASES[name]
    facts = item_facts.pull_facts(node(PULL, case), SPLIT, bot_login=BOT)  # as the item cache reads it (D-62)
    setup = item_rules.Setup(
        bot_login=BOT if "--bot-login" in case.flags else None,
        trusted_only="--trusted-only" in case.flags,
        roles={"maintainer": (("amy",), ())} if "maintainer=amy" in case.flags else None,
    )
    rules = triage_rules.rules(tmp_path, RETRY, GitHub(), no_process, setup, case.land)
    rules = rules.reviewed_by(lambda r: case.unreviewed)  # the gate's review read, as the watch's (#2857)
    known = {**known_of(case), facts.ref: facts}
    row = rules.pull(facts, known, NOW)
    assert row == status_row(PULL, case)
    item = items_item.Item(facts, Holder.NOBODY, None, None, "", "", None, ())
    assert items_state.waiting_holder(item, pull=row) is items_state.waiting_holder(item, pull=status_row(PULL, case))


def test_2857_an_agents_ready_pull_request_the_gate_reads_unreviewed_is_no_persons_merge(tmp_path: Path) -> None:
    """D-239: under land = "propose", items show places an agent's shipmill-ready pull request the merge gate
    reads UNREVIEWED where the watch does, for a session to review, and asks the review read only of it"""
    asked: list[ItemRef] = []

    def unreviewed(found: ItemRef) -> bool:
        asked.append(found)
        return True

    rows: dict[str, items_state.PullRow] = {}
    for name in ("an agent's, ready under propose, the gate reads it unreviewed", "ready under act", "plain"):
        case = CASES[name]
        facts = item_facts.pull_facts(node(PULL, case), SPLIT, bot_login=BOT)
        rules = triage_rules.rules(tmp_path, RETRY, GitHub(), no_process, item_rules.Setup(bot_login=BOT), case.land)
        rows[name] = rules.reviewed_by(unreviewed).pull(facts, {facts.ref: facts}, NOW)
    assert set(rows.values()) == {items_state.PullRow(None)}
    assert asked == [ref(PULL)]  # only the shipmill-ready one under propose
    reviewed = CASES["an agent's, ready under propose, reviewed at its head"]
    assert status_row(PULL, reviewed) == items_state.PullRow("PRS_PARKED TO_MERGE")
    assert status_row(PULL, CASES["an agent's, ready under propose, the gate reads it unreviewed"]).row is None
    # the rules' default asks nothing and answers no, as before #2857
    facts = item_facts.pull_facts(node(PULL, reviewed), SPLIT, bot_login=BOT)
    plain = triage_rules.rules(tmp_path, RETRY, GitHub(), no_process, item_rules.Setup(bot_login=BOT), "propose")
    assert plain.pull(facts, {facts.ref: facts}, NOW) == items_state.PullRow("PRS_PARKED TO_MERGE")


def test_2857_items_shows_review_read_is_the_watchs(tmp_path: Path) -> None:
    """items show reads the merge gate's review as `state watch` does, the gate's reads and its review step
    (`ops.gate_review.owed`), on the same stand-in gh: an agent's pull request whose record names no writer,
    covers an older head, or is missing reads UNREVIEWED, one whose record names a writer at its head doesn't,
    and a person's reads none"""
    views = {n: unreviewed_case.viewed() for n in (7, 8, 9, 10)} | {4: unreviewed_case.viewed("amy", "By hand")}
    # #3956: a person's pull request a session pushed a commit to owes the review, as the gate reads it
    views[5] = unreviewed_case.viewed("amy", "By hand")
    views[5]["commits"] = [{"messageHeadline": "Fix", "messageBody": f"Shipmill-Session: {unreviewed_case.AUTHOR}"}]
    records = {
        7: [unreviewed_case.record(writer=None)],
        8: [unreviewed_case.record(unreviewed_case.OLDER)],
        9: [],
        10: [unreviewed_case.record()],
        5: [],
    }
    bot, repo = unreviewed_case.BOT, unreviewed_case.REPO
    for number, owed in ((7, True), (8, True), (9, True), (10, False), (4, False), (5, True)):
        here = items_show.review_owed(ItemRef(repo, number), bot, tmp_path, unreviewed_case.Gh(views, records))
        watched = state_watch.review_owed(number, repo, bot, str(tmp_path), unreviewed_case.Gh(views, records))
        assert (bool(here), here) == (owed, watched), number


def test_2857_items_show_reads_each_pull_requests_review_once_and_refuses_what_the_gate_cant_judge(
    tmp_path: Path,
) -> None:
    asked: list[ItemRef] = []

    def owed(found: ItemRef, bot: str | None, top: Path) -> str:
        asked.append(found)
        if found.number == 5:
            raise GateError("gh pr view failed")
        return "no review on record" if found.number == 7 else ""

    unreviewed = items_show.gate_unreviewed(tmp_path, BOT, owed)
    assert (unreviewed(ref(7)), unreviewed(ref(7)), unreviewed(ref(8))) == (True, True, False)
    assert asked == [ref(7), ref(8)]  # one read each
    with pytest.raises(ShipmillError, match="review read of acme/widget#5: gh pr view failed"):
        unreviewed(ref(5))


def test_3384_an_unread_answer_leaves_the_maintainers_row_for_a_session() -> None:
    assert status_row(PULL, CASES["asked, the answer unread"]).row is None
    assert status_row(PULL, CASES["asked, an outsider's reply"]).row == "NEEDS_DECISION"
    assert status_row(PULL, CASES["vetoed by a relay, ready under propose"]).row is None


@pytest.mark.parametrize(
    ("name", "row"),
    [
        ("answered, a second question withdrawn", None),
        ("answered by a relay, a second question withdrawn", None),
        ("asked, a second question answered and withdrawn", "NEEDS_DECISION"),
        ("answered, an outsider's withdrawal", "NEEDS_DECISION"),
    ],
)
def test_3386_a_withdrawn_question_is_gone_for_the_watch(name: str, row: str | None) -> None:
    assert status_row(PULL, CASES[name]).row == row


def test_the_rows_cases_cover_every_waiting_row() -> None:
    rows = {status_row(PULL, c).row for c in CASES.values()}
    assert set(items_state.WAITING) - {"DRAFT", "LAND_QUEUED"} <= rows  # LAND_QUEUED: the gate's queue, no fact
    assert any(status_row(PULL, c).draft for c in CASES.values())
    assert any(status_row(PULL, c).maintainers for c in CASES.values())
    assert any(status_row(PULL, c).elsewhere for c in CASES.values())


def test_the_rules_refuse_a_land_level_they_dont_know(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="land"):
        triage_rules.rules(tmp_path, RETRY, GitHub(), no_process, land="later")


def test_the_facts_hold_a_pull_requests_fork_and_assignees(tmp_path: Path) -> None:
    case = Case(fork=True, assignees=("dee",))
    facts = item_facts.pull_facts(node(PULL, case), SPLIT, bot_login=BOT)  # as the item cache reads it (D-62)
    assert facts.pull is not None and facts.pull.fork is True and facts.assignees == ("dee",)
    with pytest.raises(ShipmillError, match="fork"):
        items_item.PullFacts(HEAD_A, "main", False, items_item.MergeState.CLEAN, None, json.loads('"yes"'))
