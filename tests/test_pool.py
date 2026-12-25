"""Spec 145: the pool review.

tests/fixtures/pool/2026-12-13.json holds shipmill/shipmill's open issues and pull requests as
the full read's query (`pool_reads.ISSUE_FIELDS`, `pool_reads.PULL_FIELDS`) returned them on 2026-12-13,
with #2700 (closed that day) added back, then turned into the pool before that day's hand
moves: the blocked-by relations and `Depends on` lines #2631, #2549 and #2622 gained on #2727,
#2722 on #2645 and #2407 on #2649 removed; `focus` on #2279 instead of #2646 (and the `held`
#2279 and the `project` #2646 gained in the same move taken off); #2700's closing comment
dropped. Comments a review never reads (no triage verdict, relay or hold phrase) are trimmed.
"""

import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_list, link, model, pool, question_family
from shipmill.agent_marker import marked
from shipmill.autonomy import Autonomy, AutonomyPolicy
from shipmill.cli import main
from shipmill.domain.items import pool_findings, pool_proposal, pool_record, pool_settle
from shipmill.domain.items.pool_findings import Findings, PoolDirection
from shipmill.domain.items.pool_item import Pool, PoolComment, PoolItem
from shipmill.domain.items.pool_proposal import Proposal, ProposalKind, proposal_id, ref_of
from shipmill.domain.items.pool_record import OPEN_CAP, PoolRecord
from shipmill.domain.marks import pool_marks
from shipmill.domain.marks.mention import bare_mention
from shipmill.errors import ReleaseError
from shipmill.forge import pool_reads
from shipmill.forge.pool_reads import Meter
from shipmill.model import ItemRef, Kind
from shipmill.operations import Refused
from shipmill.policy.decide import DecisionPolicy, Level, Zone
from shipmill.pr_plan import _gate
from tests import threads, verdicts
from tests.test_app import REPO as GH_REPO
from tests.test_app import FakeSigner, key_file
from tests.test_app_gh import Host, checkout, host
from tests.test_app_token import MintApi
from tests.test_product_token import HOME as PRODUCT_HOME
from tests.test_product_token import LISTED as PRODUCT_LISTED
from tests.test_product_token import ProductApi
from tests.test_triage_state import open_issue as triage_issue
from tests.test_triage_state import run_script as triage_run

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

__all__ = ["host"]  # the fixture, shared with test_app_gh

FIXTURE = Path(__file__).parent / "fixtures" / "pool" / "2026-12-13.json"
REPO = "o/r"
BOT = "app[bot]"
T0 = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


def fixture() -> dict[str, Any]:
    found: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return found


def fixture_pool() -> tuple[Pool, str]:
    data = fixture()
    items = [pool_reads.item_of(n, data["repo"], Kind.ISSUE) for n in data["issues"]]
    items += [pool_reads.item_of(n, data["repo"], Kind.PULL) for n in data["pulls"]]
    return Pool(data["repo"], {i.ref: i for i in items}), data["viewer"]


def ref(number: int, repo: str = REPO) -> ItemRef:
    return ref_of(repo, number)


def issue(
    number: int,
    body: str = "",
    *,
    day: int = 1,
    labels: tuple[str, ...] = (),
    parent: int | None = None,
    blockers: tuple[int, ...] = (),
    comments: tuple[PoolComment, ...] = (),
    edited: str | None = None,
) -> PoolItem:
    at = T0 + dt.timedelta(days=day)
    return PoolItem(
        ref(number),
        Kind.ISSUE,
        f"issue {number}",
        body,
        at,
        at,
        edited,
        model.Labels.of(labels),
        None if parent is None else ref(parent),
        tuple(ref(b) for b in blockers),
        comments,
    )


def pull(number: int, body: str = "", *, closes: tuple[int, ...] = (), head: str = "a" * 40) -> PoolItem:
    return PoolItem(
        ref(number),
        Kind.PULL,
        f"pull {number}",
        body,
        T0,
        T0,
        None,
        model.Labels(),
        head=head,
        closes=tuple(map(ref, closes)),
    )


def pool_of(*items: PoolItem) -> Pool:
    return Pool(REPO, {i.ref: i for i in items})


def words(start: int, count: int) -> str:
    """A run of words no other run shares"""
    return " ".join(f"w{start + k}" for k in range(count))


def plan(serves: str) -> str:
    return f"## Plan\n\nServes: {serves}\nFiles: a\nOrder: b\nProof: c\n"


def find(p: Pool, direction: PoolDirection | None = None, slots: int | None = None) -> Findings:
    return pool_findings.find(p, BOT, direction, slots, _gate().plan_serves)


def dupes(p: Pool) -> list[tuple[int, int, int]]:
    return [
        (x.items[0].number, x.items[1].number, int(x.evidence["shared"]))
        for x in find(p).proposals
        if x.kind is ProposalKind.DUPLICATE
    ]


# -- S-145-2: the fixture ------------------------------------------------------------------------


def test_s145_2_the_fixture_proposes_2700_as_a_duplicate_of_2622_first_and_seeds_2727() -> None:
    p, viewer = fixture_pool()
    found = pool_findings.find(p, viewer, None, None, _gate().plan_serves)
    duplicates = [x for x in found.proposals if x.kind is ProposalKind.DUPLICATE]
    assert duplicates[0].items == (
        ref_of("shipmill/shipmill", 2700),
        ref_of("shipmill/shipmill", 2622),
    )
    assert duplicates[0].evidence["shared"] == 99
    assert all(d.score <= duplicates[0].score for d in duplicates)
    assert {"item": "#2727", "names": "#2622"} in [{k: r[k] for k in ("item", "names")} for r in found.references]


def test_s145_19_an_accepted_opportunity_or_a_goal_plan_is_never_a_duplicate() -> None:
    text = words(0, 27)
    for label in ("planned", "goal-plan"):
        assert dupes(pool_of(issue(1, text, day=1), issue(2, text, day=2, labels=("opportunity", label)))) == []
        assert dupes(pool_of(issue(1, text, day=1, labels=(label,)), issue(2, text, day=2))) == []
    assert dupes(pool_of(issue(1, text, day=1), issue(2, text, day=2, labels=("opportunity",)))) == [(2, 1, 20)]


def test_s145_19_the_fixture_proposes_2700_and_2622_as_its_only_duplicate() -> None:
    p, viewer = fixture_pool()
    found = pool_findings.find(p, viewer, None, None, _gate().plan_serves)
    duplicates = [x.items for x in found.proposals if x.kind is ProposalKind.DUPLICATE]
    assert duplicates == [(ref_of("shipmill/shipmill", 2700), ref_of("shipmill/shipmill", 2622))]


# -- S-145-3: duplicates -------------------------------------------------------------------------


def test_s145_3_twenty_shared_phrases_make_a_duplicate_the_newer_closed() -> None:
    text = words(0, 27)  # 20 eight-word phrases
    assert dupes(pool_of(issue(1, text, day=1), issue(2, text, day=2))) == [(2, 1, 20)]


def test_s145_3_fewer_than_twenty_shared_phrases_make_none() -> None:
    text = words(0, 26)  # 19 phrases
    assert dupes(pool_of(issue(1, text, day=1), issue(2, text, day=2))) == []


def test_s145_3_a_phrase_a_third_open_item_holds_doesnt_count() -> None:
    text = words(0, 27)
    third = issue(3, words(0, 9), day=3)  # holds two of the twenty phrases
    assert dupes(pool_of(issue(1, text), issue(2, text, day=2), third)) == []
    held_by_a_pull = pull(9, words(0, 9))
    assert dupes(pool_of(issue(1, text), issue(2, text, day=2), held_by_a_pull)) == []


def test_s145_3_the_older_is_closed_when_only_the_newer_has_an_open_pull_request() -> None:
    text = words(0, 30)
    items = (issue(1, text, day=1), issue(2, text, day=2))
    assert dupes(pool_of(*items, pull(9, closes=(2,)))) == [(1, 2, 23)]
    assert dupes(pool_of(*items, pull(9, closes=(1, 2)))) == [(2, 1, 23)]


def test_s145_3_a_joined_pair_is_never_a_duplicate() -> None:
    text = words(0, 30)
    wait = threads.waits_on(f"{REPO}#1", "#1 landing first", repo=REPO)  # S-160-23: the one hold a comment gives
    hold = PoolComment(BOT, "NONE", wait, "2026-12-03T00:00:00Z")  # D-62: the App writes the pair
    outsider = PoolComment("someone", "NONE", wait, "2026-12-03T00:00:00Z")
    joined = {
        "parent": issue(2, text, day=2, parent=1),
        "blocked-by": issue(2, text, day=2, blockers=(1,)),
        "waits-on pair": issue(2, text, day=2, comments=(hold,)),
    }
    for how, second in joined.items():
        assert dupes(pool_of(issue(1, text), second)) == [], how
    assert dupes(pool_of(issue(1, text), issue(2, text, day=2, comments=(outsider,)))) == [(2, 1, 23)]
    # S-160-23: a Depends on line records no link, so it joins nothing
    assert dupes(pool_of(issue(1, text), issue(2, text + "\n\nDepends on #1", day=2))) == [(2, 1, 23)]


def test_s145_3_each_issue_joins_one_duplicate_and_the_most_shared_ranks_first() -> None:
    a, b, c = words(0, 40), words(100, 30), words(200, 35)
    items = (issue(1, a + " " + b), issue(2, a, day=2), issue(3, b, day=3), issue(4, c, day=4), issue(5, c, day=5))
    assert dupes(pool_of(*items)) == [(2, 1, 33), (5, 4, 28)]  # #1 joins #2 alone, never #3 too


def test_s145_3_fences_and_depends_lines_are_left_out() -> None:
    fenced = "```\n" + words(0, 30) + "\n```"
    assert dupes(pool_of(issue(1, fenced), issue(2, fenced, day=2))) == []


# -- S-145-6: focus ------------------------------------------------------------------------------


def project(head: int, sub: int, held: tuple[int, ...], *, labels: tuple[str, ...] = ()) -> list[PoolItem]:
    """A head, one sub-issue of it, and the open items outside it that the sub-issue holds"""
    return [
        issue(head, labels=("project", *labels)),
        issue(sub, parent=head),
        *(issue(n, blockers=(sub,)) for n in held),
    ]


def focus(*items: PoolItem, slots: int | None = None) -> list[dict[str, Any]]:
    return [dict(x.evidence) for x in find(pool_of(*items), slots=slots).proposals if x.kind is ProposalKind.FOCUS]


def test_s145_6_focus_is_proposed_on_the_head_that_holds_three_when_none_is_in_focus() -> None:
    found = focus(*project(1, 2, (10, 11, 12)), *project(3, 4, (13,)))
    assert [(f["focus"], f["unfocus"], f["slot"]) for f in found] == [("#1", None, {"active": True})]
    assert focus(*project(1, 2, (10, 11)), *project(3, 4, (13,))) == []


def test_s145_6_focus_moves_only_at_twice_what_the_head_in_focus_holds() -> None:
    held = project(3, 4, (20, 21), labels=("focus",))
    assert focus(*project(1, 2, (10, 11, 12)), *held) == []  # 3 < 2 * 2
    found = focus(*project(1, 2, (10, 11, 12, 13)), *held)
    assert [(f["focus"], f["unfocus"]) for f in found] == [("#1", "#3")]


def test_s145_6_a_held_head_takes_a_free_slot_or_holds_the_active_head_holding_fewest() -> None:
    items = [*project(1, 2, (10, 11, 12), labels=("held",)), *project(3, 4, (13,)), *project(5, 6, ())]
    assert focus(*items, slots=3)[0]["slot"] == {"free": True}
    assert focus(*items, slots=2)[0]["slot"] == {"hold": "#5"}
    assert focus(*items)[0]["slot"] == {"free": True}


def test_s145_6_with_no_slot_and_no_active_head_to_hold_no_focus_is_proposed() -> None:
    items = project(1, 2, (10, 11, 12), labels=("held",))
    assert focus(*items, slots=0) == []


def test_s145_6_items_inside_the_project_dont_count() -> None:
    inside = [
        issue(10, parent=1, blockers=(2,)),
        issue(11, parent=1, blockers=(2,)),
        issue(12, parent=1, blockers=(2,)),
    ]
    assert focus(issue(1, labels=("project",)), issue(2, parent=1), *inside) == []


# -- S-145-7: the pool against the direction ------------------------------------------------------


def verdict(goals: str) -> PoolComment:
    return PoolComment(
        BOT, "NONE", verdicts.verdict("implement", " Why.", serves=goals.split(", ")), "2026-12-02T00:00:00Z"
    )


# its digest 8 hex digits, as a run comment's pool-state pair names it
DIRECTION = PoolDirection(frozenset({"G-1", "G-2", "G-3"}), frozenset({"G-9"}), "d" * 8)


def kinds(p: Pool, kind: ProposalKind) -> list[dict[str, Any]]:
    return [dict(x.evidence) for x in find(p, DIRECTION).proposals if x.kind is kind]


def test_s145_7_an_open_goal_no_verdict_or_plan_serves_is_idle() -> None:
    p = pool_of(issue(1, comments=(verdict("G-1"),)), pull(5, plan("G-2")))
    assert [e["goal"] for e in kinds(p, ProposalKind.IDLE_GOAL)] == ["G-3"]


def test_s145_7_a_pull_request_serving_only_goals_not_open_is_no_goal() -> None:
    p = pool_of(
        pull(5, plan("G-7, G-8")),
        pull(6, plan("G-7, G-1")),
        pull(7, plan("G-9")),
        pull(8, plan("quality bar")),
        pull(9, plan("G-7, quality bar (Q-4)")),
        pull(10, "no plan"),
    )
    assert [e["pull"] for e in kinds(p, ProposalKind.NO_GOAL)] == ["#5"]


def test_s145_7_without_a_direction_nothing_is_proposed_against_it() -> None:
    assert [x for x in find(pool_of(pull(5, plan("G-7")))).proposals if x.kind is ProposalKind.NO_GOAL] == []


# -- the ids, fingerprints and seeds --------------------------------------------------------------


def test_a_proposal_keeps_its_id_and_its_fingerprint_follows_its_evidence() -> None:
    text = words(0, 30)
    first = find(pool_of(issue(1, text), issue(2, text, day=2))).proposals[0]
    again = find(pool_of(issue(1, text), issue(2, text, day=2))).proposals[0]
    edited = find(pool_of(issue(1, text), issue(2, text, day=2, edited="2026-12-05T00:00:00Z"))).proposals[0]
    assert first.id == again.id == edited.id and first.fingerprint == again.fingerprint != edited.fingerprint
    assert first.id == proposal_id(ProposalKind.DUPLICATE, (ref(1), ref(2)))


def test_near_seeds_pair_issues_by_their_rare_code_spans_and_skip_joined_ones() -> None:
    a = issue(1, "Run `gate --tick` with `walk.py` and `queue`.")
    b = issue(2, "Then `gate --tick` and `walk.py` fail.")
    c = issue(3, "Unrelated `queue`.")
    found = find(pool_of(a, b, c))
    assert found.near[0]["items"] == ["#1", "#2"] and found.near[0]["spans"] == ["gate --tick", "walk.py"]
    joined = find(pool_of(a, issue(2, "Then `gate --tick` and `walk.py` fail.", parent=1), c))
    assert all(n["items"] != ["#1", "#2"] for n in joined.near)


def test_the_digest_lists_every_item_with_its_joins_pulls_and_spans() -> None:
    found = find(
        pool_of(issue(1, "See `x.py`.", comments=(verdict("G-1"),)), issue(2, blockers=(1,)), pull(5, closes=(1,)))
    )
    first = found.items[0]
    assert first["number"] == "#1" and first["serves"] == ["G-1"] and first["joins"] == ["#2"]
    assert first["pulls"] == ["#5"] and first["spans"] == ["x.py"] and first["kind"] == "issue"


# -- S-145-16: triage reads the record as a proposal ---------------------------------------------


def record_node(author: str, association: str) -> dict[str, Any]:
    node = triage_issue(7, labels=("shipmill-pool-review",))
    node["body"] = marked(pool_record.body(7, [], "shipmill"))
    node["author"] = {
        "__typename": "Bot" if author.endswith("[bot]") else "User",
        "login": author.removesuffix("[bot]"),
    }
    node["authorAssociation"] = association
    node["updatedAt"] = "2026-12-13T10:00:00Z"
    return node


def test_s145_16_triage_state_reads_the_record_as_a_proposal_never_as_work(tmp_path: Path) -> None:
    proc = triage_run(tmp_path, [record_node("shipmill-app[bot]", "NONE")], "--bot-login", "shipmill-app[bot]")
    rows = [json.loads(r) for r in proc.stdout.splitlines()]
    assert [(r["state"], r.get("proposal"), r["note"]) for r in rows] == [
        ("TRIAGED", True, "pool review record: its proposals wait on the maintainer")
    ], proc.stderr


def test_s145_16_an_outsiders_issue_with_the_label_is_work_to_triage(tmp_path: Path) -> None:
    proc = triage_run(tmp_path, [record_node("someone", "NONE")], "--bot-login", "shipmill-app[bot]")
    rows = [json.loads(r) for r in proc.stdout.splitlines()]
    assert [(r["state"], r.get("proposal")) for r in rows] == [("NEW", None)], proc.stderr


# -- the forge: a fake GitHub the commands read, and a fake hub that writes to it ----------------

NOW = dt.datetime(2026, 12, 13, 10, 0, tzinfo=dt.UTC)
RECORD = 9000


def gnode(
    number: int,
    body: str = "",
    *,
    created: str = "2026-12-01T00:00:00Z",
    updated: str = "2026-12-01T00:00:00Z",
    edited: str | None = None,
    labels: tuple[str, ...] = (),
    parent: int | None = None,
    blockers: tuple[int, ...] = (),
    comments: tuple[dict[str, Any], ...] = (),
) -> dict[str, Any]:
    """An open issue as the full read's query returns it"""
    return {
        "number": number,
        "title": f"issue {number}",
        "body": body,
        "createdAt": created,
        "updatedAt": updated,
        "lastEditedAt": edited,
        "labels": {"nodes": [{"name": n} for n in labels]},
        "parent": None if parent is None else {"number": parent, "repository": {"nameWithOwner": REPO}},
        "blockedBy": {
            "nodes": [
                {"number": b, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}
                for b in blockers
            ]
        },
        "comments": {"nodes": list(comments)},
    }


def pnode(
    number: int, body: str = "", *, closes: tuple[int, ...] = (), updated: str = "2026-12-01T00:00:00Z"
) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"pull {number}",
        "body": body,
        "createdAt": "2026-12-01T00:00:00Z",
        "updatedAt": updated,
        "headRefOid": "b" * 40,
        "labels": {"nodes": []},
        "closingIssuesReferences": {"nodes": [{"number": c, "repository": {"nameWithOwner": REPO}} for c in closes]},
    }


class Forge:
    """GitHub as the pool commands see it: open issues and pull requests in the full read's
    shape, the record issue with its comments, and the repository's labels; every GraphQL call
    is counted by its kind and costs what GitHub charges for it"""

    def __init__(self, repo: str, issues: list[dict[str, Any]], pulls: list[dict[str, Any]], viewer: str = BOT) -> None:
        self.repo = repo
        self.issues = {n["number"]: n for n in issues}
        self.pulls = {n["number"]: n for n in pulls}
        self.viewer = viewer
        self.record: dict[str, Any] | None = None
        self.record_comments: list[dict[str, Any]] = []
        self.closed: dict[int, dict[str, Any]] = {}  # the issues a close took out of the pool
        self.labels: set[str] = set()
        self.calls: list[str] = []
        self.costs: list[tuple[str, int]] = []
        self.clock = NOW

    # reads

    def graphql(self, query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        assert query.rstrip().endswith("rateLimit { cost } }"), query[-80:]
        if "viewer { login }" in query:
            return self.answer("record", 1, {"viewer": {"login": self.viewer}, "repository": self.record_page(query)})
        if "before: $before" in query:
            assert self.record is not None and f"issue(number: {RECORD})" in query
            page = self.comments_page(query, int(variables["before"]))
            return self.answer("record comments", 1, {"repository": {"issue": {"comments": page}}})
        if "closingIssuesReferences" in query:
            return self.full("pullRequests", self.pulls, query, variables, 2)
        if "lastEditedAt" in query:
            return self.full("issues", self.issues, query, variables, 3)
        if "resource(url:" in query:
            raise AssertionError("no listed issue carries text-wait in these tests")
        listed = [self.listed(n) for n in self.issues.values()]
        pulls = [
            {k: n[k] for k in ("number", "title", "updatedAt", "labels")}
            | {"headRefOid": n.get("headRefOid", "a" * 40), "commits": {"nodes": []}}  # S-158-27
            | {"headRefName": f"branch-{n['number']}", "isCrossRepository": False}  # S-161-4
            for n in self.pulls.values()
        ]
        if self.record is not None:
            listed.append(self.listed(self.record_as_issue()))
        cost = -(-(1 + 2 * len(listed) + len(pulls)) // 100)
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}}
        return self.answer(
            "list", cost, {"repository": {"issues": {**page, "nodes": listed}, "pulls": {**page, "nodes": pulls}}}
        )

    def answer(self, kind: str, cost: int, data: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(kind)
        self.costs.append((kind, cost))
        return {"data": {**data, "rateLimit": {"cost": cost}}}

    def full(
        self, name: str, nodes: Mapping[int, Any], query: str, variables: Mapping[str, str], per: int
    ) -> dict[str, Any]:
        first = int(query.split("first: ", 1)[1].split(",", 1)[0])
        ordered = sorted(nodes.values(), key=lambda n: n["updatedAt"], reverse=True)
        start = int(variables.get("after", "0"))
        page = ordered[start : start + first]
        more = start + first < len(ordered)
        cost = max(1, round((1 + per * len(page)) / 100))
        info = {"hasNextPage": more, "endCursor": str(start + first) if more else None}
        return self.answer(name, cost, {"repository": {name: {"pageInfo": info, "nodes": page}}})

    @staticmethod
    def listed(n: dict[str, Any]) -> dict[str, Any]:
        return {
            "number": n["number"],
            "title": n["title"],
            "updatedAt": n["updatedAt"],
            "labels": n["labels"],
            "blockedBy": {**n["blockedBy"], "pageInfo": {"hasNextPage": False, "endCursor": None}},
        }

    def record_as_issue(self) -> dict[str, Any]:
        assert self.record is not None
        return gnode(RECORD, self.record["body"], updated=self.record["updatedAt"], labels=("shipmill-pool-review",))

    def record_page(self, query: str) -> dict[str, Any]:
        if self.record is None:
            return {"issues": {"nodes": []}}
        node = {**self.record, "comments": self.comments_page(query, len(self.record_comments))}
        return {"issues": {"nodes": [node]}}

    def comments_page(self, query: str, before: int) -> dict[str, Any]:
        """The record's `comments(last: N[, before: cursor])`, a cursor being a comment's index"""
        last = int(query.split("comments(last: ", 1)[1].split(")", 1)[0].split(",", 1)[0])
        start = max(0, before - last)
        info = {"hasPreviousPage": start > 0, "startCursor": str(start)}
        return {"pageInfo": info, "nodes": self.record_comments[start:before]}

    def stamp(self) -> str:
        return self.clock.strftime("%Y-%m-%dT%H:%M:%SZ")

    def later(self, minutes: int) -> None:
        self.clock += dt.timedelta(minutes=minutes)

    def note(self, by: str, text: str, until: str | None, association: str = "OWNER") -> None:
        """A decision note on the record, as `shipmill decision note` writes it"""
        self.later(1)
        keys = {"by": by, "choice": text} | ({} if until is None else {"until": until})
        body = marked(f"{question_family.pair(question_family.NOTE_KIND, **keys)}\n\nRecorded by Claude Code.")
        self.record_comments.append(
            {
                "databaseId": len(self.record_comments) + 1,
                "author": {"login": "app", "__typename": "Bot"},
                "authorAssociation": association,
                "body": body,
                "createdAt": self.stamp(),
            }
        )


class Hub:
    """The writes, each recorded, made to the forge so a later read sees them"""

    def __init__(self, forge: Forge, refuse_links: frozenset[int] = frozenset(), fail: str | None = None) -> None:
        self.forge = forge
        self.writes: list[tuple[Any, ...]] = []
        self.rest_calls = 0
        self.refuse_links = refuse_links
        self.fail = fail

    def wrote(self, *what: Any) -> None:
        self.rest_calls += 1
        if self.fail is not None and what[0] == self.fail:
            from shipmill.errors import ReleaseError

            raise ReleaseError(f"gh {what[0]} exited 1")
        self.writes.append(what)

    def open_issue(self, title: str, text: str, label: str) -> int:
        self.wrote("open", title, label)
        bot = self.forge.viewer.removesuffix("[bot]")
        self.forge.record = {
            "number": RECORD,
            "author": {"login": bot, "__typename": "Bot"},
            "editor": None,
            "body": marked(text),  # as `shipmill gh` files it
            "updatedAt": self.forge.stamp(),
        }
        return RECORD

    def edit_body(self, number: int, text: str) -> None:
        self.wrote("body", number)
        assert self.forge.record is not None and number == RECORD
        bot = self.forge.viewer.removesuffix("[bot]")
        self.forge.record |= {
            "body": marked(text),
            "editor": {"login": bot, "__typename": "Bot"},
            "updatedAt": self.forge.stamp(),
        }

    def comment(self, number: int, text: str) -> str:
        self.wrote("comment", number, text)
        bot = {"login": self.forge.viewer.removesuffix("[bot]"), "__typename": "Bot"}
        said = {"author": bot, "authorAssociation": "NONE", "body": marked(text), "createdAt": self.forge.stamp()}
        if number == RECORD:
            self.forge.record_comments.append({**said, "databaseId": 500 + len(self.forge.record_comments)})
        else:
            (self.forge.issues.get(number) or self.forge.closed[number])["comments"]["nodes"].append(said)
        return f"https://github.com/{REPO}/issues/{number}#issuecomment-1"

    def edit_comment(self, comment_id: str, text: str) -> None:
        self.wrote("edit", comment_id)
        for c in self.forge.record_comments:
            if str(c["databaseId"]) == comment_id:
                c["body"] = marked(text)

    def close_duplicate(self, number: int) -> None:
        self.wrote("close", number)
        self.forge.closed[number] = self.forge.issues.pop(number)

    def close_not_planned(self, number: int) -> None:
        self.wrote("close not planned", number)
        self.forge.closed[number] = self.forge.issues.pop(number)

    def add_label(self, number: int, label: str) -> None:
        self.wrote("label", number, label)

    def repo_labels(self) -> frozenset[str]:
        self.rest_calls += 1
        return frozenset(self.forge.labels)

    def thread(self, number: int) -> str:
        self.rest_calls += 1
        node = self.forge.issues[number]
        return "\n".join([node["body"], *(c["body"] for c in node["comments"]["nodes"])])

    def create_label(self, name: str, color: str, description: str) -> None:
        self.wrote("create-label", name)
        self.forge.labels.add(name)

    def link(self, member: ItemRef, root: ItemRef) -> None:
        if member.number in self.refuse_links:
            raise pool.LinkRefused(f"{member} --blocked-by {root}: the forge refused it")
        self.wrote("link", member.number, root.number)
        blocked = self.forge.issues[member.number]["blockedBy"]["nodes"]
        blocked.append(
            {"number": root.number, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}
        )


def settings(
    repo: str = REPO,
    *,
    triage: str = "act",
    verdict: str | None = None,
    implementation: str | None = None,
    direction: PoolDirection | None = None,
    product: tuple[str, ...] = (),
) -> pool.Settings:
    configured = {} if verdict is None else {Zone.TRIAGE_VERDICT: Level(verdict)}
    if implementation is not None:
        configured[Zone.IMPLEMENTATION] = Level(implementation)
    return pool.Settings(
        repo,
        AutonomyPolicy(triage=Autonomy(triage)),
        DecisionPolicy(configured),
        None,
        "romamo",
        direction,
        _gate().plan_serves,
        NOW,
        product,
    )


def reader(forge: Forge) -> pool.Reader:
    return lambda repo: forge.graphql


def run_review(forge: Forge, hub: Hub, s: pool.Settings | None = None, dry: bool = False) -> dict[str, Any]:
    return pool.review(dataclasses.replace(s or settings(forge.repo), now=forge.clock), reader(forge), hub, dry)


def fixture_forge() -> Forge:
    data = fixture()
    return Forge(data["repo"], data["issues"], data["pulls"], data["viewer"])


def codes(error: ReleaseError) -> list[str]:
    assert isinstance(error, Refused), error
    return [r.code.value for r in error.refusals]


def refused(call: Any) -> Refused:
    with pytest.raises(Refused) as caught:
        call()
    return caught.value


def dup_forge(*extra: dict[str, Any], pulls: tuple[dict[str, Any], ...] = ()) -> Forge:
    text = words(0, 30)
    return Forge(REPO, [gnode(1, text), gnode(2, text, created="2026-12-02T00:00:00Z"), *extra], list(pulls))


def dup_id() -> str:
    return proposal_id(ProposalKind.DUPLICATE, (ref(1), ref(2))).value


# -- S-145-1: the review's JSON -------------------------------------------------------------------


def test_s145_1_review_json_is_one_object_with_every_key() -> None:
    forge = dup_forge()
    result = run_review(forge, Hub(forge))
    printed = json.loads(pool.as_json("pool review", REPO, result))
    assert printed["ok"] is True and printed["operation"] == "pool review" and printed["item"] == REPO
    found = printed["result"]
    for key in ("proposals", "references", "near", "items", "unchanged", "partial", "spend"):
        assert key in found, key
    assert set(found["proposals"][0]) == {"id", "kind", "items", "evidence", "fingerprint", "state"}
    assert found["proposals"][0]["state"] == "open" and found["unchanged"] is False and found["partial"] is False


# -- S-145-2: the review on the fixture ----------------------------------------------------------


def test_s145_2_review_on_the_fixture_proposes_2700_first_and_lists_2727_naming_2622() -> None:
    forge = fixture_forge()
    result = run_review(forge, Hub(forge))
    duplicates = [p for p in result["proposals"] if p["kind"] == "duplicate"]
    assert duplicates[0]["items"] == ["#2700", "#2622"] and duplicates[0]["evidence"]["shared"] == 99
    assert any(r["item"] == "#2727" and r["names"] == "#2622" for r in result["references"])


# -- S-145-4: a cluster on the fixture, recorded and taken ----------------------------------------


def test_s145_4_the_hand_moves_cluster_is_recorded_then_taken_as_the_three_links() -> None:
    forge = fixture_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    case = "each symptom has no typed refusal; #2727's operations layer removes the cause"
    s = settings(forge.repo)
    result = pool.propose_cluster(s, reader(forge), hub, "2727", ["2622", "2549", "2631"], case, False)
    pid = result["proposal"]["id"]
    assert result["proposal"]["kind"] == "cluster" and result["proposal"]["items"] == [
        "#2727",
        "#2549",
        "#2622",
        "#2631",
    ]
    assert forge.record is not None and pid in forge.record["body"] and case in forge.record["body"]
    assert f"- proposed {pid}" in forge.record_comments[-1]["body"]
    assert len([c for c in forge.record_comments]) == 1  # added to the run's comment, none of its own
    before = len(hub.writes)
    taken = pool.take(s, reader(forge), hub, pid, False)
    links = [w for w in hub.writes[before:] if w[0] == "link"]
    assert links == [("link", 2549, 2727), ("link", 2622, 2727), ("link", 2631, 2727)]
    comments = [w for w in hub.writes[before:] if w[0] == "comment" and w[1] == 2727]
    assert len(comments) == 1 and pid in comments[0][2]
    assert taken["proposal"]["state"] == "taken" and pid not in forge.record["body"]
    assert f"- taken {pid}" in forge.record_comments[-1]["body"]


def test_s145_4_chains_link_runs_shipmill_links_chains_py_and_names_its_refusal(tmp_path: Path) -> None:
    ran: list[list[str]] = []

    def chains(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0 if len(ran) == 1 else 2, "", "a link would close a cycle\n")

    pool.chains_link(chains, tmp_path, ref(2622, "shipmill/shipmill"), ref(2727, "shipmill/shipmill"))
    assert ran[0][1:] == [
        str(link.chains_script()),
        "link",
        "shipmill/shipmill#2622",
        "--blocked-by",
        "shipmill/shipmill#2727",
    ]
    with pytest.raises(pool.LinkRefused, match="a link would close a cycle"):
        pool.chains_link(chains, tmp_path, ref(2622, "shipmill/shipmill"), ref(2727, "shipmill/shipmill"))


# -- S-145-5: pool propose cluster's refusals -----------------------------------------------------


def cluster_forge() -> Forge:
    return Forge(
        REPO,
        [gnode(1), gnode(2), gnode(3, blockers=(1,)), gnode(4, blockers=(5,)), gnode(5)],
        [],
    )


def propose(forge: Forge, hub: Hub, root: str, *members: str, s: pool.Settings | None = None) -> dict[str, Any]:
    return pool.propose_cluster(s or settings(), reader(forge), hub, root, list(members), "one cause", False)


def test_s145_5_each_rule_refuses_with_nothing_written() -> None:
    cases = {
        "NOT_OPEN": ("1", "2", "77"),
        "ALREADY_LINKED": ("1", "3"),
        "LINK_CYCLE": ("4", "5"),
        "OTHER_REPO": ("1", "other/repo#5"),
    }
    for code, (root, *members) in cases.items():
        forge = cluster_forge()
        hub = Hub(forge)
        error = refused(lambda forge=forge, hub=hub, root=root, members=members: propose(forge, hub, root, *members))
        assert codes(error) == [code], code
        assert hub.writes == [] and forge.record is None, code


def test_s145_5_a_declined_cluster_is_refused() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    pid = propose(forge, hub, "1", "2")["proposal"]["id"]
    forge.note("romamo", f"decline {pid}: not one cause", None)
    before = len(hub.writes)
    assert codes(refused(lambda: propose(forge, hub, "1", "2"))) == ["PROPOSAL_DECLINED"]
    assert hub.writes[before:] == []


def test_s145_5_a_declined_cluster_is_refused_with_every_other_failing_rule() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    pid = propose(forge, hub, "1", "2")["proposal"]["id"]
    forge.note("romamo", f"decline {pid}: not one cause", None)
    hub.link(ref_of(REPO, 2), ref_of(REPO, 1))  # linked by hand since
    assert codes(refused(lambda: propose(forge, hub, "1", "2"))) == ["ALREADY_LINKED", "PROPOSAL_DECLINED"]


def test_s145_5_every_failing_rule_is_in_one_refusal() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    error = refused(lambda: propose(forge, hub, "4", "5", "77", "other/repo#9"))
    assert codes(error) == ["OTHER_REPO", "NOT_OPEN", "LINK_CYCLE"]
    printed = json.loads(pool.as_json("pool propose cluster", f"{REPO}#4", error))
    assert printed["ok"] is False and [r["code"] for r in printed["refusals"]] == codes(error)
    assert printed["refusals"][1]["rule"] == "S-145-5" and hub.writes == []


# -- S-145-8: the maintainer's moves --------------------------------------------------------------


def test_s145_8_focus_no_goal_and_idle_goal_are_the_maintainers_moves() -> None:
    issues = [
        gnode(1, labels=("project",)),
        gnode(2, parent=1),
        *(gnode(n, blockers=(2,)) for n in (10, 11, 12)),
    ]
    forge = Forge(REPO, issues, [pnode(20, plan("G-7"))])
    hub = Hub(forge)
    direction = PoolDirection(frozenset({"G-1"}), frozenset(), "d" * 8)
    s = settings(direction=direction)
    found = run_review(forge, hub, s)["proposals"]
    assert sorted(p["kind"] for p in found) == ["focus", "idle-goal", "no-goal"]
    before = len(hub.writes)
    for p in found:
        error = refused(lambda p=p: pool.take(s, reader(forge), hub, p["id"], False))
        (only,) = error.refusals
        assert (only.code.value, only.next.value) == ("MAINTAINER_MOVE", "maintainer")
        if p["kind"] == "focus":
            assert only.fix is not None and only.fix.endswith("project focus 1 --by romamo")
    assert hub.writes[before:] == []


# -- S-145-9: a duplicate's take at each level ----------------------------------------------------


def take_duplicate(verdict: str | None, triage: str = "act") -> tuple[Hub, Forge, dict[str, Any] | Refused]:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    hub.writes.clear()
    s = settings(verdict=verdict, triage=triage)
    try:
        return hub, forge, pool.take(s, reader(forge), hub, dup_id(), False)
    except Refused as exc:
        return hub, forge, exc


def item_writes(hub: Hub) -> list[tuple[Any, ...]]:
    return [w for w in hub.writes if w[0] in ("comment", "label", "close", "create-label") and w[1] != RECORD]


def test_s145_9_at_act_it_closes_with_the_duplicate_verdict() -> None:
    hub, forge, _ = take_duplicate("act")
    found = item_writes(hub)
    assert [w[0] for w in found] == ["close", "comment"] and found[0] == ("close", 2)
    lines = found[1][2].splitlines()  # spec 160: the verdict pair, then its prose
    assert lines[:3] == [
        "Triage verdict: duplicate.",
        "<!-- shipmill:verdict word=duplicate -->",
        "Triage: **duplicate** of #1.",
    ]
    assert dup_id() in found[1][2]
    assert 2 not in forge.issues


def test_s145_9_at_notify_and_at_ask_it_closes_with_the_decided_comment_and_label() -> None:
    for at in ("notify", "ask"):
        hub, _, _ = take_duplicate(at)
        found = item_writes(hub)
        assert [w[0] for w in found] == ["close", "comment", "comment", "create-label", "label"], at
        decided = found[2][2]
        assert decided.startswith(
            "Decided in zone triage-verdict, open to a veto until 2026-12-14 10:00.\n"
            "<!-- shipmill:decided zone=triage-verdict until=2026-12-14T10:00:00Z -->\n@romamo"
        )
        assert found[4] == ("label", 2, "decided")
        assert all("needs-decision" not in str(w) for w in hub.writes), at


def test_s145_9_at_never_it_refuses_level_proposes() -> None:
    hub, forge, outcome = take_duplicate("never")
    assert isinstance(outcome, Refused) and codes(outcome) == ["LEVEL_PROPOSES"] and hub.writes == []
    assert 2 in forge.issues


def test_s145_9_a_cluster_take_refuses_level_proposes_under_propose() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    pid = propose(forge, hub, "1", "2")["proposal"]["id"]
    before = len(hub.writes)
    for s in (settings(triage="propose"), settings()):
        held = (gnode(30, labels=("shipmill-hold",)),) if s.autonomy.triage is Autonomy.ACT else ()
        for node in held:
            forge.issues[node["number"]] = node
        error = refused(lambda s=s: pool.take(s, reader(forge), hub, pid, False))
        assert codes(error) == ["LEVEL_PROPOSES"]  # propose, then act lowered by an open shipmill-hold
    assert hub.writes[before:] == []


# -- S-145-10: pool take's refusals ---------------------------------------------------------------


def test_s145_10_take_refuses_unknown_stale_and_declined_with_nothing_written() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    before = len(hub.writes)
    assert codes(refused(lambda: pool.take(settings(), reader(forge), hub, "P-00000000", False))) == [
        "PROPOSAL_UNKNOWN"
    ]
    gone = forge.issues.pop(1)
    assert codes(refused(lambda: pool.take(settings(), reader(forge), hub, dup_id(), False))) == ["PROPOSAL_STALE"]
    forge.issues[1] = gone
    forge.note("romamo", f"decline {dup_id()}: they differ", None)
    assert codes(refused(lambda: pool.take(settings(), reader(forge), hub, dup_id(), False))) == ["PROPOSAL_DECLINED"]
    assert hub.writes[before:] == []


def test_s145_10_take_refuses_a_cluster_whose_links_are_there_already() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    pid = propose(forge, hub, "1", "2")["proposal"]["id"]
    forge.issues[2]["blockedBy"]["nodes"].append(
        {"number": 1, "state": "OPEN", "closedAt": None, "repository": {"nameWithOwner": REPO}}
    )
    assert codes(refused(lambda: pool.take(settings(), reader(forge), hub, pid, False))) == ["PROPOSAL_STALE"]


def test_s145_10_take_refuses_another_repositorys_item() -> None:
    text = words(0, 30)
    home = Forge(REPO, [gnode(1, text)], [])
    component = Forge("o/c", [gnode(2, text, created="2026-12-02T00:00:00Z")], [])
    forges = {REPO: home, "o/c": component}
    hub = Hub(home)
    s = settings(product=("o/c",))
    found = pool.review(s, lambda repo: forges[repo].graphql, hub, False)["proposals"]
    assert found[0]["items"] == ["o/c#2", "#1"]
    error = refused(lambda: pool.take(s, lambda repo: forges[repo].graphql, hub, found[0]["id"], False))
    assert codes(error)[0] == "OTHER_REPO"


def test_s145_10_a_refused_link_is_link_refused_and_a_failed_write_is_failed() -> None:
    forge = cluster_forge()
    hub = Hub(forge, refuse_links=frozenset({2}))
    pid = propose(forge, hub, "1", "2")["proposal"]["id"]
    error = refused(lambda: pool.take(settings(), reader(forge), hub, pid, False))
    assert codes(error) == ["LINK_REFUSED"] and "the forge refused it" in str(error)
    forge = dup_forge()
    hub = Hub(forge, fail="close")
    run_review(forge, hub)
    with pytest.raises(ReleaseError) as caught:
        pool.take(settings(), reader(forge), hub, dup_id(), False)
    printed = json.loads(pool.as_json("pool take", dup_id(), caught.value))
    assert [r["code"] for r in printed["refusals"]] == ["FAILED"]


def test_s145_10_a_cycle_that_appeared_since_the_proposal_is_refused_before_any_link() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    pid = propose(forge, hub, "1", "2", "5")["proposal"]["id"]
    hub.link(ref_of(REPO, 1), ref_of(REPO, 5))  # the root now waits on a member
    hub.writes.clear()
    error = refused(lambda: pool.take(settings(), reader(forge), hub, pid, False))
    assert codes(error) == ["LINK_CYCLE"] and [w for w in hub.writes if w[0] == "link"] == []


def test_s145_10_a_write_that_fails_after_others_landed_names_them() -> None:
    forge = cluster_forge()
    hub = Hub(forge, refuse_links=frozenset({5}))
    pid = propose(forge, hub, "1", "2", "5")["proposal"]["id"]
    error = refused(lambda: pool.take(settings(), reader(forge), hub, pid, False))
    assert codes(error) == ["FAILED"] and "already written: link: #2 --blocked-by #1" in str(error)
    forge = dup_forge()
    hub = Hub(forge, fail="comment")
    run_review(forge, Hub(forge))
    error = refused(lambda: pool.take(settings(), reader(forge), hub, dup_id(), False))
    assert codes(error) == ["FAILED"] and "already written: close: #2 as a duplicate" in str(error)
    assert 2 not in forge.issues  # the close landed before the verdict


# -- S-145-11: the record --------------------------------------------------------------------------


def touch(forge: Forge, number: int) -> None:
    """Something changed on an open item after the newest run"""
    forge.later(5)
    forge.issues[number]["updatedAt"] = forge.stamp()


def test_s145_11_the_first_run_that_writes_opens_the_record_then_each_run_rewrites_it() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    assert ("open", "Pool review", "shipmill-pool-review") in hub.writes
    assert ("create-label", "shipmill-pool-review") in hub.writes
    assert forge.record is not None and forge.record["body"].startswith(pool_marks.record_pair() + "\n")
    assert len(forge.record_comments) == 1
    assert forge.record_comments[0]["body"].startswith("Pool run at 2026-12-13 10:00.\n")
    assert pool_marks.run(forge.record_comments[0]["body"]) == pool_marks.Run(NOW, "e7982fa0")
    touch(forge, 1)
    run_review(forge, hub)
    assert [w[0] for w in hub.writes].count("open") == 1 and len(forge.record_comments) == 2
    assert forge.record_comments[1]["body"].startswith("Pool run at 2026-12-13 10:05.\n")


def test_s145_11_a_run_adds_at_most_ten_new_and_the_record_holds_at_most_thirty() -> None:
    issues = []
    for k in range(40):
        text = words(1000 * k, 30)
        issues += [gnode(2 * k + 1, text), gnode(2 * k + 2, text, created="2026-12-02T00:00:00Z")]
    forge = Forge(REPO, issues, [])
    hub = Hub(forge)
    counts = []
    for _ in range(4):
        result = run_review(forge, hub)
        counts.append(len(result["proposals"]))
        touch(forge, 1)
    assert counts == [10, 20, 30, 30]
    assert forge.record is not None and forge.record["body"].count("- **P-") == 30


# -- S-145-12: declines ----------------------------------------------------------------------------


def test_s145_12_a_decline_note_holds_until_the_fingerprint_it_names_changes() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    first = run_review(forge, hub)["proposals"][0]
    forge.note(
        "romamo",
        f"decline {first['id']}: they differ",
        f"the evidence of {first['id']} changes from {first['fingerprint']}",
    )
    result = run_review(forge, hub)
    assert result["proposals"] == [] and any(e.startswith(f"declined {first['id']}") for e in result["events"])
    touch(forge, 2)
    assert run_review(forge, hub)["proposals"] == []  # updated, but its evidence is the same
    forge.issues[2]["lastEditedAt"] = forge.stamp()
    touch(forge, 2)
    again = run_review(forge, hub)["proposals"]
    assert [p["id"] for p in again] == [first["id"]] and again[0]["fingerprint"] != first["fingerprint"]


def test_s145_12_a_decline_older_than_a_page_of_record_comments_still_holds() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    forge.note("romamo", f"decline {dup_id()}: they differ", None)
    for n in range(150):
        forge.record_comments.append(
            {
                "databaseId": 1000 + n,
                "author": {"login": "bob", "__typename": "User"},
                "authorAssociation": "NONE",
                "body": "+1",
                "createdAt": forge.stamp(),
            }
        )
    assert run_review(forge, hub)["proposals"] == []
    assert "record comments" in forge.calls  # the note is older than the newest 100 comments


def test_s145_12_a_decline_note_without_until_holds_whatever_the_fingerprint() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    first = run_review(forge, hub)["proposals"][0]
    forge.note("romamo", f"decline {first['id']}: never", None)
    forge.issues[2]["lastEditedAt"] = "2026-12-12T00:00:00Z"
    touch(forge, 2)
    assert run_review(forge, hub)["proposals"] == []


def test_s145_12_a_duplicate_the_app_closed_that_was_reopened_is_declined_until_it_changes() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    reopened = json.loads(json.dumps(forge.issues[2]))
    pool.take(settings(), reader(forge), hub, dup_id(), False)
    forge.issues[2] = reopened
    touch(forge, 2)
    result = run_review(forge, hub)
    assert result["proposals"] == [] and any(e.startswith(f"declined (undone) {dup_id()}") for e in result["events"])
    touch(forge, 1)
    assert run_review(forge, hub)["proposals"] == []
    forge.issues[2]["lastEditedAt"] = forge.stamp()
    touch(forge, 2)
    assert [p["id"] for p in run_review(forge, hub)["proposals"]] == [dup_id()]


def test_s145_12_a_link_the_app_wrote_that_is_gone_declines_the_cluster() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    pid = propose(forge, hub, "1", "2")["proposal"]["id"]
    pool.take(settings(), reader(forge), hub, pid, False)
    forge.issues[2]["blockedBy"]["nodes"] = []
    touch(forge, 2)
    result = run_review(forge, hub)
    assert any(e.startswith(f"declined (undone) {pid}") for e in result["events"])
    assert codes(refused(lambda: propose(forge, hub, "1", "2"))) == ["PROPOSAL_DECLINED"]
    forge.issues[2]["lastEditedAt"] = forge.stamp()
    assert propose(forge, hub, "1", "2")["proposal"]["id"] == pid


# -- S-145-13: only what changed ------------------------------------------------------------------


def test_s145_13_with_nothing_changed_a_run_reads_two_queries_and_writes_nothing() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    first = run_review(forge, hub)
    forge.calls.clear()
    before = len(hub.writes)
    result = run_review(forge, hub)
    assert forge.calls == ["record", "list"] and hub.writes[before:] == []
    assert result["unchanged"] is True and [p["id"] for p in result["proposals"]] == [
        p["id"] for p in first["proposals"]
    ]


def test_s145_13_a_comment_on_the_record_or_an_updated_item_is_a_change() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    forge.later(1)
    forge.note("romamo", "decline P-00000000: none", None)
    assert run_review(forge, hub)["unchanged"] is False
    touch(forge, 1)
    assert run_review(forge, hub)["unchanged"] is False
    assert run_review(forge, hub)["unchanged"] is True


# -- S-145-14: the cost ---------------------------------------------------------------------------


def test_s145_14_a_full_read_costs_at_most_three_points_per_hundred_and_reads_no_rest() -> None:
    forge = fixture_forge()
    hub = Hub(forge)
    result = run_review(forge, hub, dry=True)
    spend = result["spend"]
    count = len(forge.issues) + len(forge.pulls)
    assert spend["rest_calls"] == 0 and spend["graphql_calls"] == len(forge.calls)
    full = sum(cost for kind, cost in forge.costs if kind in ("issues", "pullRequests"))
    rest = sum(cost for kind, cost in forge.costs if kind in ("record", "list"))
    assert spend["graphql_points"] == full + rest and 0 < full <= 3 * -(-count // 100)
    assert forge.calls == ["record", "list", "issues", "pullRequests", "issues"]


def test_s145_14_a_run_stops_at_four_thousand_open_items_and_says_partial() -> None:
    forge = Forge(REPO, [gnode(n, updated=f"2026-12-01T{n % 24:02d}:00:00Z") for n in range(1, 4101)], [pnode(9000)])
    meter = Meter(forge.graphql)
    items, partial = pool_reads.read_full(REPO, meter)
    assert len(items) == 4000 and partial is True and meter.calls == 41  # 40 pages of issues, 1 of pulls
    assert all(i.kind is Kind.ISSUE for i in items)


def test_s145_14_the_cap_keeps_the_most_recently_updated_of_issues_and_pull_requests_alike() -> None:
    old = [gnode(n, updated="2026-11-01T00:00:00Z") for n in range(1, 151)]
    forge = Forge(REPO, old, [pnode(9000 + n, updated="2026-12-01T00:00:00Z") for n in range(20)])
    items, partial = pool_reads.read_full(REPO, Meter(forge.graphql), limit=150)
    assert len(items) == 150 and sum(i.kind is Kind.PULL for i in items) == 20 and partial is True


def test_s145_14_exactly_the_cap_of_open_items_is_not_partial() -> None:
    forge = Forge(REPO, [gnode(n) for n in range(1, 151)], [])
    items, partial = pool_reads.read_full(REPO, Meter(forge.graphql), limit=150)
    assert len(items) == 150 and partial is False


# -- S-145-15: observe and --dry-run --------------------------------------------------------------


def test_s145_15_under_observe_no_pool_command_writes() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    s = settings(triage="observe")
    result = run_review(forge, hub, s)
    assert result["dry_run"] is True and result["writes"] and hub.writes == [] and forge.record is None
    propose_result = pool.propose_cluster(s, reader(cluster_forge()), Hub(cluster_forge()), "1", ["2"], "c", False)
    assert propose_result["dry_run"] is True
    acting = Hub(forge)
    run_review(forge, acting)
    acting.writes.clear()
    taken = pool.take(s, reader(forge), acting, dup_id(), False)
    assert taken["dry_run"] is True and taken["writes"] and acting.writes == []


def test_s145_15_dry_run_writes_nothing_at_any_level() -> None:
    for triage in ("propose", "act"):
        forge = dup_forge()
        hub = Hub(forge)
        assert run_review(forge, hub, settings(triage=triage), dry=True)["writes"] and hub.writes == []
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    hub.writes.clear()
    assert pool.take(settings(), reader(forge), hub, dup_id(), True)["writes"] and hub.writes == []
    assert pool.propose_cluster(settings(), reader(forge), hub, "1", ["2"], "c", True)["writes"] and hub.writes == []


# -- S-145-17: a product -------------------------------------------------------------------------


def test_s145_17_with_product_a_run_reads_each_repo_with_its_reader_and_writes_only_home() -> None:
    home = Forge(REPO, [gnode(1, words(0, 30))], [])
    component = Forge("o/c", [gnode(2, words(0, 30), created="2026-12-02T00:00:00Z")], [])
    forges = {REPO: home, "o/c": component}
    asked: list[str] = []

    def read(repo: str) -> item_list.GraphQL:
        asked.append(repo)
        return forges[repo].graphql

    hub = Hub(home)
    result = pool.review(settings(product=("o/c",)), read, hub, False)
    assert asked == [REPO, "o/c"] and component.calls == ["list", "issues", "pullRequests"]
    assert result["proposals"][0]["items"] == ["o/c#2", "#1"]
    assert all(w[1] in (RECORD, "Pool review", "shipmill-pool-review") for w in hub.writes)


# -- the CLI: `shipmill pool`, through shipmill gh's path ------------------------------------------

CONFIG = 'name = "demo"\nmode = "off"\nbranch = "main"\n\n[agents]\nprompt = "/t"\nidentity = "host"\n'


class GhForge:
    """gh as `shipmill gh` runs it, its output captured: GraphQL reads answered by the forge, and
    the pool's writes made to it through the test hub"""

    def __init__(self, forge: Forge) -> None:
        self.forge = forge
        self.hub = Hub(forge)
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        flags = {a.split("=", 1)[0]: a.split("=", 1)[1] for a in args if "=" in a}
        if args[:2] == ["api", "graphql"]:
            query = flags.pop("query")
            return 0, json.dumps(self.forge.graphql(query, flags))
        if args[:2] == ["api", "--paginate"] and args[2].endswith("/labels"):
            return 0, "".join(f"{n}\n" for n in self.forge.labels)
        if args[:2] == ["label", "create"]:
            self.hub.create_label(args[2], "", "")
            return 0, ""
        if args[:2] == ["issue", "create"]:
            text = self.text(args)
            number = self.hub.open_issue(args[args.index("--title") + 1], text, args[args.index("--label") + 1])
            return 0, f"https://github.com/{REPO}/issues/{number}\n"
        if args[:2] == ["issue", "edit"] and ("--body-file" in args or "--body" in args):
            self.hub.edit_body(int(args[2]), self.text(args))
            return 0, ""
        if args[:2] == ["issue", "comment"]:
            return 0, self.hub.comment(int(args[2]), self.text(args)) + "\n"
        if args[0] == "api" and "PATCH" in args:
            return 0, ""
        if args[0] == "api":  # an item read shipmill gh makes before a write
            data = {"state": "open", "title": "t", "labels": [], "body": "", "created_at": "2026-12-01T00:00:00Z"}
            return (0, "") if "--paginate" in args else (0, json.dumps(data))
        return 0, ""

    @staticmethod
    def text(args: list[str]) -> str:
        """A write's body, as shipmill gh hands it to gh: --body, or the file of --body-file"""
        if "--body" in args:
            return args[args.index("--body") + 1]
        return Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")


def pool_cli(root: Path, host: Host, gh: GhForge, *args: str) -> int:
    return main(
        ["--repo", str(root), "pool", *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
        now=NOW,
    )


def test_s145_1_through_the_cli_review_json_prints_one_object_and_exits_0(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, CONFIG)
    gh = GhForge(Forge(GH_REPO, [gnode(1, words(0, 30)), gnode(2, words(0, 30), created="2026-12-02T00:00:00Z")], []))
    assert pool_cli(root, host, gh, "review", "--json") == 0
    out, err = capsys.readouterr()
    (line,) = out.splitlines()
    printed = json.loads(line)
    assert printed["ok"] is True and printed["operation"] == "pool review" and printed["item"] == GH_REPO
    assert {"proposals", "references", "near", "items", "unchanged", "partial", "spend"} <= set(printed["result"])
    assert printed["result"]["proposals"][0]["kind"] == "duplicate"
    assert any(call[:2] == ["issue", "create"] for call in gh.calls)


def test_s145_5_through_the_cli_a_refusal_exits_2_with_its_json(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, CONFIG)
    gh = GhForge(Forge(GH_REPO, [gnode(1), gnode(2)], []))
    code = pool_cli(root, host, gh, "propose", "cluster", "--root", "1", "--member", "77", "--case", "c", "--json")
    printed = json.loads(capsys.readouterr().out)
    assert code == 2 and printed["ok"] is False and printed["refusals"][0]["code"] == "NOT_OPEN"
    assert not any(call[0] == "issue" for call in gh.calls)


def test_s145_15_through_the_cli_dry_run_writes_nothing(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, CONFIG)
    gh = GhForge(Forge(GH_REPO, [gnode(1, words(0, 30)), gnode(2, words(0, 30), created="2026-12-02T00:00:00Z")], []))
    assert pool_cli(root, host, gh, "review", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would write: open: `Pool review`" in out
    assert not any(call[0] in ("issue", "label") for call in gh.calls)


def test_identity_none_exits_2_before_any_write(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, CONFIG.replace('"host"', '"none"'))
    gh = GhForge(Forge(GH_REPO, [gnode(1)], []))
    with pytest.raises(ReleaseError):
        pool_cli(root, host, gh, "review")
    assert not any(call[0] in ("issue", "label") for call in gh.calls)


# -- S-145-18: the skills ------------------------------------------------------------------------

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def test_s145_18_triage_has_the_review_the_pool_workflow_and_the_weekly_retro_runs_it() -> None:
    triage = (SKILLS / "github-issue-triage" / "SKILL.md").read_text(encoding="utf-8")
    section = triage.split("## Review the pool\n", 1)[1].split("\n## ", 1)[0]
    for named in ("shipmill pool review --json", "shipmill pool propose cluster", "shipmill pool take <P-id>"):
        assert named in section, named
    assert 'shipmill decision note <record> --by <login> --text "decline P-<id>: <why>"' in section
    assert '--until "the evidence of P-<id> changes from <fingerprint>"' in section
    watch = (SKILLS / "github-ship-watch" / "SKILL.md").read_text(encoding="utf-8")
    retro = watch.split("## Weekly retro\n", 1)[1].split("\n## ", 1)[0]
    assert "6. Review the pool: run github-issue-triage's [Review the pool]" in retro
    assert "shipmill pool review --json" in retro


# -- S-145-17 through the CLI: a component's read goes through `shipmill gh --product` ----------


class ProductGh:
    """gh as the coordinator's `shipmill gh` runs it: each GraphQL read answered by the forge of
    the repository its variables name, with the token and GH_REPO it ran with"""

    def __init__(self, forges: Mapping[str, Forge]) -> None:
        self.forges = forges
        self.reads: list[tuple[str, str, str]] = []  # (the repo read, GH_TOKEN, GH_REPO)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        assert args[:2] == ["api", "graphql"], args
        flags = {a.split("=", 1)[0]: a.split("=", 1)[1] for a in args if "=" in a}
        query = flags.pop("query")
        repo = f"{flags['owner']}/{flags['name']}"
        self.reads.append((repo, env.get("GH_TOKEN", ""), env.get("GH_REPO", "")))
        return 0, json.dumps(self.forges[repo].graphql(query, flags))


def test_s145_17_through_the_cli_a_component_is_read_with_the_product_token(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root = checkout(tmp_path, 'name = "demo"\nmode = "off"\nbranch = "main"\n\n' + PRODUCT_HOME)
    forges = {r: Forge(r, [], []) for r in (GH_REPO, *PRODUCT_LISTED)}
    gh = ProductGh(forges)
    code = main(
        ["--repo", str(root), "pool", "review", "--product", "--dry-run", "--json"],
        api=ProductApi(),
        signer=FakeSigner(),
        environ=host.env(SHIPMILL_APP_KEY=str(key_file(tmp_path))),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
        now=NOW,
    )
    assert code == 0, capsys.readouterr()
    components = [(token, target) for repo, token, target in gh.reads if repo != GH_REPO]
    assert {target for _, target in components} == set(PRODUCT_LISTED)  # `--product <repo>` sets GH_REPO
    home_tokens = {token for repo, token, _ in gh.reads if repo == GH_REPO}
    assert home_tokens.isdisjoint(token for token, _ in components)  # the product's token, not the home's


def test_s145_13_new_proposals_take_only_the_room_left_so_a_kept_one_is_never_cut() -> None:
    def proposal(kind: ProposalKind, n: int) -> Proposal:
        items = (ref_of(GH_REPO, n),)
        said = {"close": f"#{n}", "keep": "#1", "shared": 1, "phrase": "p", "goal": f"#{n}"}
        return Proposal(proposal_id(kind, items), kind, items, said, pool_proposal.fingerprint(str(n)))

    kept = [proposal(ProposalKind.IDLE_GOAL, n) for n in range(1, 26)]
    better = [proposal(ProposalKind.DUPLICATE, n) for n in range(100, 110)]
    record = PoolRecord(1, "shipmill-app[bot]", tuple(kept))
    settled = pool_settle.settle(record, pool_of(), [*kept, *better])
    assert {p.id for p in kept} <= {p.id for p in settled.open}
    assert len(settled.open) == OPEN_CAP and len(settled.proposed) == OPEN_CAP - len(kept)


def test_s145_9_the_cited_line_is_quoted_in_a_code_span_so_it_mentions_no_one() -> None:
    forge = dup_forge()
    forge.issues[2]["body"] = words(0, 30) + "\n\ncc @bob: this is ``#1`` again"
    hub = Hub(forge)
    run_review(forge, hub)
    hub.writes.clear()
    pool.take(settings(verdict="act"), reader(forge), hub, dup_id(), False)
    (verdict,) = [w[2] for w in item_writes(hub) if w[0] == "comment"]
    assert "The line that names the other: ``` cc @bob: this is ``#1`` again ```" in verdict
    assert bare_mention(verdict) is None  # D-61


def test_s145_13_a_judged_cluster_at_the_cap_lapses_the_lowest_ranked_kept_one_with_an_event() -> None:
    forge = Forge(REPO, [gnode(n) for n in range(1, 63)], [])
    hub = Hub(forge)
    ids = [propose(forge, hub, str(2 * k - 1), str(2 * k))["proposal"]["id"] for k in range(1, 31)]
    last = sorted(ids)[-1]  # the same kind and score: the highest id ranks lowest
    new = propose(forge, hub, "61", "62")
    assert forge.record is not None
    assert new["proposal"]["id"] in forge.record["body"] and last not in forge.record["body"]
    run = forge.record_comments[-1]["body"]
    assert f"- lapsed {last} " in run and f"- proposed {new['proposal']['id']} " in run


def test_s145_11_a_run_comment_someone_else_edited_last_is_ignored() -> None:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    assert len(pool_reads.read_record(REPO, Meter(forge.graphql)).runs) == 1
    forge.record_comments[-1]["editor"] = {"login": "mallory", "__typename": "User"}  # D-16
    assert pool_reads.read_record(REPO, Meter(forge.graphql)).runs == ()


def test_s145_14_under_partial_an_unread_item_is_unknown_not_closed() -> None:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    record = pool_reads.read_record(REPO, Meter(forge.graphql))
    items, _ = pool_reads.read_full(REPO, Meter(forge.graphql))
    keep = {i.ref: i for i in items if i.ref.number == 1}  # the duplicate #2 fell outside the cap
    for read in ({}, keep):
        settled = pool_settle.settle(record, Pool(REPO, read, True), [])
        assert [p.id.value for p in settled.open] == [dup_id()] and settled.lines == []


def test_s145_5_the_case_is_quoted_so_no_written_text_mentions_anyone() -> None:
    forge = cluster_forge()
    hub = Hub(forge)
    s = settings()
    pid = pool.propose_cluster(s, reader(forge), hub, "1", ["2"], "@bob saw it first", False)["proposal"]["id"]
    pool.take(s, reader(forge), hub, pid, False)
    assert forge.record is not None
    texts = [w[2] for w in hub.writes if w[0] == "comment"] + [forge.record["body"]]
    texts += [c["body"] for c in forge.record_comments]
    assert any("`@bob saw it first`" in x for x in texts)
    assert [x for x in texts if bare_mention(x) is not None] == []  # D-61


def test_s145_5_a_case_with_a_carriage_return_is_refused_with_nothing_written() -> None:
    # a record line split at a CR loses its hidden kind and items, so an undone link goes unseen
    forge = cluster_forge()
    hub = Hub(forge)
    for case in ("one\rcause", "one\r\ncause", "one cause"):
        error = refused(lambda case=case: pool.propose_cluster(settings(), reader(forge), hub, "1", ["2"], case, False))
        assert codes(error) == ["BAD_ARGUMENTS"], repr(case)
    assert hub.writes == [] and forge.record is None


def test_s145_9_a_failure_after_the_close_finds_the_take_already_recorded() -> None:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    hub = Hub(forge, fail="label")
    error = refused(lambda: pool.take(settings(verdict="notify"), reader(forge), hub, dup_id(), False))
    assert codes(error) == ["FAILED"] and "close: #2 as a duplicate" in str(error) and "record" in str(error)
    assert forge.record is not None and dup_id() not in forge.record["body"]
    assert f"- taken {dup_id()} " in forge.record_comments[-1]["body"]


def test_s145_9_a_decided_comment_on_an_item_naming_a_cve_is_refused_before_any_write() -> None:
    forge = dup_forge()
    run_review(forge, Hub(forge))
    forge.issues[2]["comments"]["nodes"].append(
        {
            "author": {"login": "bob", "__typename": "User"},
            "authorAssociation": "NONE",
            "body": "see CVE-2026-12345",
            "createdAt": forge.stamp(),
        }
    )
    hub = Hub(forge)
    for at in ("notify", "ask"):
        error = refused(lambda at=at: pool.take(settings(verdict=at), reader(forge), hub, dup_id(), False))
        assert codes(error) == ["LEVEL_PROPOSES"] and "CVE-2026-12345" in str(error) and "D-104" in str(error)
    assert hub.writes == [] and 2 in forge.issues
    pool.take(settings(verdict="act"), reader(forge), hub, dup_id(), False)  # act posts no decided comment
    assert 2 not in forge.issues


def test_s145_9_a_cluster_take_follows_the_implementation_zones_level() -> None:
    def take_at(at: str) -> tuple[Hub, dict[str, Any] | Refused]:
        forge = cluster_forge()
        hub = Hub(forge)
        pid = propose(forge, hub, "1", "2")["proposal"]["id"]
        hub.writes.clear()
        try:
            return hub, pool.take(settings(implementation=at), reader(forge), hub, pid, False)
        except Refused as exc:
            return hub, exc

    for at in ("ask", "never"):
        hub, outcome = take_at(at)
        assert isinstance(outcome, Refused) and codes(outcome) == ["LEVEL_PROPOSES"] and hub.writes == [], at
    hub, _ = take_at("act")
    on_root = [w for w in item_writes(hub) if w[1] == 1]
    assert [w[0] for w in on_root] == ["comment"]
    hub, _ = take_at("notify")
    on_root = [w for w in item_writes(hub) if w[1] == 1]
    assert [w[0] for w in on_root] == ["comment", "comment", "label"]
    assert on_root[1][2].startswith(
        "Decided in zone implementation, open to a veto until 2026-12-14 10:00.\n"
        "<!-- shipmill:decided zone=implementation until=2026-12-14T10:00:00Z -->\n@romamo"
    )
    assert on_root[2] == ("label", 1, "decided")
