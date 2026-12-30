"""Spec 165 build 2: the self-found hold's read side. With `--self-found-since` (the config's
`[agents] self_found_held_since`) an open issue the App filed itself in a gate session on or after
the date, outside accepted work, reads BLOCKED `self-found, held until the maintainer accepts it`
until the maintainer accepts it with `decision note --accept` (S-165-3, S-165-4, S-165-5); its start
record carries a `found` hold the start predicate returns last (S-165-6); the triage read asks what
those issues block in a query of its own, and no issue's reactions (S-165-8), and a patched tier 6
read notices the acceptance as any comment (S-165-14). GitHub is a fake: nothing reaches the network"""

import datetime as dt
import hashlib
import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain import reference
from shipmill.domain.gate import start
from shipmill.domain.gate.start_record import Hold, Start, parse_start
from shipmill.domain.items import graph, holder, item, item_marks, item_rules, triage_context
from shipmill.domain.items import state as items_state
from shipmill.domain.items.clause import Clause, HoldState, Kind
from shipmill.domain.items.origin import GATE_ENV
from shipmill.domain.marks import plan_marks
from shipmill.forge import item_facts, triage_queries

from . import pairs, questions, threads, triage_rules, verdicts
from . import watch_out as watch
from .in_process import gh_answering, triage_run
from .test_s158_triage_facts import BOT, REPO, T0, author, issue, round_trip, said
from .test_start import blocked_row, held_clauses, walked
from .test_triage_patch import gh_answer
from .test_triage_state import forward
from .text_rules import checked

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

SINCE = dt.date(2026, 12, 12)
NOW = T0 + dt.timedelta(hours=6)
RETRY = dt.timedelta(hours=4)
ROLES: item_rules.Roles = {"maintainer": (("amy",), ())}
SPEC = "docs/specs/165-self-found-hold.md"
NOTE = item_rules.SELF_FOUND_NOTE
BEFORE = "2026-12-10T07:00:00Z"  # before SINCE


def no_read(flag: str, path: str) -> str:
    raise AssertionError(f"no body file is read here: {flag} {path}")


def sent_body(args: list[str]) -> str:
    """The --body gh got: the last one"""
    return [value for name, value in zip(args, args[1:], strict=False) if name == "--body"][-1]


def filed(text: str = "Found a fault in the walk.", gate: bool = True) -> str:
    """A body as `shipmill gh issue create` sends it (S-165-2): its `filed` pair, `origin=gate`
    with SHIPMILL_GATE=1 and `origin=steered` without, under any pair text opens with, signed"""
    return sent_body(checked(["issue", "create", "-t", "t", "-b", text], environ={GATE_ENV: "1"} if gate else {}))


def node(
    body: str,
    *comments: dict[str, Any],
    labels: tuple[str, ...] = (),
    created: str = "2026-12-15T07:00:00Z",
    by: str = BOT,
    number: int = 7,
    blocking: Sequence[tuple[str, int, str]] = (),
) -> dict[str, Any]:
    """An open issue as the triage read's query gives it, the App's unless by says otherwise, with
    the issues it blocks"""
    found = issue(
        *comments,
        labels=labels,
        by=author(by, by.endswith("[bot]")),
        association="NONE" if by.endswith("[bot]") else "OWNER",
        body=body,
        number=number,
        created=created,
    )
    found["blocking"] = {
        "nodes": [{"number": n, "state": s, "repository": {"nameWithOwner": r}} for r, n, s in blocking]
    }
    return found


def facts_of(*nodes: dict[str, Any]) -> dict[reference.ItemRef, item.ItemFacts]:
    found = [item_facts.issue_facts(n, REPO, bot_login=BOT) for n in nodes]
    return {f.ref: f for f in found}


def setup(since: dt.date | None = SINCE) -> item_rules.Setup:
    return item_rules.Setup(bot_login=BOT, roles=ROLES, self_found_since=since)


def rules(since: dt.date | None = SINCE, reads: triage_rules.Answers | None = None) -> item_rules.TriageRules:
    return item_rules.TriageRules(setup(since), reads or triage_rules.Answers(), RETRY)


def read(
    *nodes: dict[str, Any], since: dt.date | None = SINCE, reads: triage_rules.Answers | None = None
) -> tuple[str, str]:
    """The first node's state and note as derive reads it over the facts of every node"""
    known = facts_of(*nodes)
    first = next(iter(known.values()))
    found = rules(since, reads).triaged(known, NOW)[first.ref]
    return found.state, found.note or ""


IMPLEMENT = said(verdicts.verdict("implement", "."))  # the App's triage verdict: NEEDS_PR
NOTED = sent_body(checked(["issue", "comment", "7", "-b", "Noted."]))  # the App's comment


# -- S-165-3: the hold ---------------------------------------------------------------------------


def test_s165_3_an_untriaged_self_found_issue_reads_blocked_where_it_would_read_new() -> None:
    assert read(node(filed()), since=None) == ("NEW", "")
    assert read(node(filed())) == ("BLOCKED", NOTE)


def test_s165_3_a_triaged_self_found_issue_reads_blocked_where_it_would_read_needs_pr() -> None:
    assert read(node(filed(), IMPLEMENT), since=None)[0] == "NEEDS_PR"
    assert read(node(filed(), IMPLEMENT)) == ("BLOCKED", NOTE)


def test_s165_3_an_issue_with_no_filed_pair_is_held_too() -> None:
    signed = sent_body(checked(["issue", "comment", "7", "-b", "Found it."]))
    assert "shipmill:filed" not in signed
    assert read(node(signed)) == ("BLOCKED", NOTE)


@pytest.mark.parametrize("state", ["NEW", "NEEDS_PR", "UNBLOCKED", "PARKED_DUE", "REVISIT"])
def test_s165_3_each_held_state_reads_blocked(state: str) -> None:
    facts = item_facts.issue_facts(node(filed()), REPO, BOT)
    assert item_rules.self_found_rule((state, "its note"), facts, setup(), ctx()) == ("BLOCKED", NOTE)
    assert item_rules.self_found_rule((state, "its note"), facts, setup(None), ctx()) == (state, "its note")


def test_s165_3_one_blocked_already_keeps_its_note_and_adds_this_one() -> None:
    facts = item_facts.issue_facts(node(filed()), REPO, BOT)
    assert item_rules.self_found_rule(("BLOCKED", "o/r#9:open"), facts, setup(), ctx()) == (
        "BLOCKED",
        f"o/r#9:open; {NOTE}",
    )


def test_s165_3_every_other_state_reads_as_before() -> None:
    facts = item_facts.issue_facts(node(filed()), REPO, BOT)
    for state in ("IN_PROGRESS", "NEEDS_DECISION", "DECIDED", "DONE_NOT_CLOSED", "TRIAGED", "UNTRUSTED"):
        assert item_rules.self_found_rule((state, "n"), facts, setup(), ctx()) == (state, "n")
    asked = node(filed(), said(questions.question("which flag?", ("--x", "--y"), to="amy")), labels=("needs-decision",))
    assert read(asked)[0] == "NEEDS_DECISION"


def test_s165_3_created_before_the_date_or_by_a_person_reads_as_before() -> None:
    assert read(node(filed(), created=BEFORE)) == ("NEW", "")
    assert read(node("Found a fault.", by="amy")) == ("NEW", "")


def ctx() -> item_rules.ReadContext:
    """A read's context with no other item, as facts_context gives it over one issue"""
    found, _ = item_rules.facts_context({}, "o/r", setup(), triage_rules.Answers(), NOW)
    return found


# -- S-165-4: accepted work is exempt ------------------------------------------------------------


def test_s165_4_an_issue_filed_from_a_steered_session_reads_as_before() -> None:
    assert read(node(filed(gate=False))) == ("NEW", "")


def build(status: str | None) -> tuple[str, str]:
    body = filed(f"{item_marks.pair('o/r', builds=SPEC)}\nBuilds part of spec S-165.")
    specs = {} if status is None else {SPEC: status}
    return read(node(body), reads=triage_rules.Answers(specs=specs))


def test_s165_4_a_build_issue_of_an_approved_or_built_spec_reads_as_before_a_draft_ones_doesnt() -> None:
    assert build("approved") == ("NEW", "")
    assert build("built") == ("NEW", "")
    assert build("draft") == ("BLOCKED", NOTE)
    assert build(None) == ("BLOCKED", NOTE)


def plan_item(state: str | None) -> tuple[str, str]:
    pair = pairs.pair(plan_marks.ITEM, "o/r", plan="#5", work="W-1")
    body = filed(f"{item_marks.pair('o/r', serves=('G-15',))}\n{pair}\nThe item.")
    return read(node(body), reads=triage_rules.Answers(plans={} if state is None else {5: state}))


def test_s165_4_a_plan_item_under_an_accepted_or_filed_plan_reads_as_before() -> None:
    assert plan_item("PLAN_ACCEPTED") == ("NEW", "")
    assert plan_item("PLAN_FILED") == ("NEW", "")
    assert plan_item("PLAN_OPEN") == ("BLOCKED", NOTE)
    assert plan_item(None) == ("BLOCKED", NOTE)


def headed(*labels: str, since: dt.date | None = SINCE) -> tuple[str, str]:
    child = node(filed())
    child["parent"] = {
        "number": 3,
        "state": "OPEN",
        "closedAt": None,
        "repository": {"nameWithOwner": "o/r"},
        "milestone": None,
    }
    head = node("The head.", by="amy", number=3, labels=labels)
    head["subIssues"] = forward([{"number": 7, "state": "OPEN", "repository": {"nameWithOwner": "o/r"}}])
    return read(child, head, since=since)


def test_s165_4_a_sub_issue_of_a_head_labelled_project_and_focus_reads_as_before() -> None:
    assert headed("project", "focus") == headed("project", "focus", since=None)
    assert headed("project") == ("BLOCKED", f"{headed('project', since=None)[1]}; {NOTE}")


def test_s165_4_an_issue_an_open_issue_of_another_repo_waits_on_reads_as_before() -> None:
    assert read(node(filed(), blocking=[("x/lib", 4, "OPEN")])) == ("NEW", "")
    assert read(node(filed(), blocking=[("x/lib", 4, "CLOSED")])) == ("BLOCKED", NOTE)
    assert read(node(filed(), blocking=[("o/r", 4, "OPEN")])) == ("BLOCKED", NOTE)


@pytest.mark.parametrize(
    "label",
    [
        "opportunity",
        "goal-plan",
        "goal-proposal",
        "project",
        "shipmill-upgrade",
        "shipmill-direction",
        "shipmill-pool-review",
        "shipmill-hold",
        "incident",
        "upstream",
        "human",
        "role:design",
    ],
)
def test_s165_4_each_exempt_label_reads_as_before(label: str) -> None:
    facts = item_facts.issue_facts(node(filed(), labels=(label,)), REPO, BOT)
    assert not item_rules.self_found(facts, setup(), ctx())
    assert item_rules.self_found(item_facts.issue_facts(node(filed(), labels=("bug",)), REPO, BOT), setup(), ctx())


# -- S-165-5: the maintainer's acceptance ---------------------------------------------------------


def accept(by: str = "amy", minute: int = 0, who: str = BOT) -> dict[str, Any]:
    """The comment `decision note --accept` posts"""
    return said(questions.note("build it", by=by, accept=True), who, minute=minute)


def test_s165_5_an_acceptance_in_the_maintainers_name_reads_as_before() -> None:
    assert read(node(filed(), accept())) == ("NEW", "")
    assert read(node(filed(), accept("Amy"))) == ("NEW", "")  # a login compares case-blind
    assert read(node(filed(), IMPLEMENT, accept(minute=1)))[0] == "NEEDS_PR"


def test_s165_5_an_acceptance_in_another_name_or_by_another_writer_leaves_it_held() -> None:
    assert read(node(filed(), accept("bob"))) == ("BLOCKED", NOTE)
    by_hand = item_facts.issue_facts(node(filed(), accept(who="amy")), REPO, BOT)  # the App alone writes one
    assert not item_rules.accepted(by_hand, setup())
    app_as_maintainer = item_rules.Setup(bot_login=BOT, roles={"maintainer": ((BOT,), ())}, self_found_since=SINCE)
    facts = item_facts.issue_facts(node(filed(), accept(BOT)), REPO, BOT)
    assert not item_rules.accepted(facts, app_as_maintainer)


def test_s165_5_the_newest_decision_note_counts() -> None:
    declined = said(questions.note("not now", by="amy"), minute=5)
    assert read(node(filed(), accept(), declined)) == ("BLOCKED", NOTE)
    assert read(node(filed(), declined, accept(minute=9))) == ("NEW", "")
    assert read(node(filed(), accept(), said(NOTED, minute=5))) == ("NEW", "")  # another comment takes nothing back


def test_s165_5_a_reaction_a_comment_a_plain_note_or_a_reading_leaves_it_held() -> None:
    plus_one = node(filed())
    plus_one["reactions"] = {"nodes": [{"user": {"login": "amy"}}]}
    assert read(plus_one) == ("BLOCKED", NOTE)
    comment = said("+1, go ahead", "amy")
    decided = said(questions.decided("build", T0 + dt.timedelta(days=1), "--x", to="amy"))
    note = said(questions.note("build it", by="amy"))
    reading = said(threads.reading(None, "2026-12-15T07:00:00Z", repo="o/r"))
    for one in (comment, decided, note, reading):
        assert read(node(filed(), one))[1].endswith(NOTE)


def test_s165_5_the_cache_reads_the_same_state(tmp_path: Path) -> None:
    facts = item_facts.issue_facts(node(filed(), accept(), blocking=[("x/lib", 4, "OPEN")]), REPO, BOT)
    kept = round_trip(tmp_path / "shipmill", facts)
    assert kept.blocking == (reference.ItemRef("x/lib", 4),) and item_rules.accepted(kept, setup())
    assert kept == facts


# -- S-165-6: the start predicate's found clause -------------------------------------------------


CLEARS = "the maintainer's acceptance, `decision note 7 --by <login> --accept`"


def start_of(*nodes: dict[str, Any]) -> dict[str, Any] | None:
    known = facts_of(*nodes)
    first = next(iter(known.values()))
    return rules().start(first, items_state.Derivation(known, NOW, {}))


def test_s165_6_a_self_found_candidate_carries_a_found_hold_and_start_holds_returns_found_last() -> None:
    record = start_of(node(filed(), IMPLEMENT))
    assert record is not None and record["unheld"] == "NEEDS_PR"
    assert record["holds"][-1] == {
        "kind": "found",
        "on": "o/r#7",
        "state": "open",
        "until": None,
        "vetoed": None,
        "pr": None,
    }
    ((number, parsed),) = parse_start({"7": record})
    found = start.holds(start.Candidate(number, parsed), start.Facts("o/r", held=(90,)), NOW)
    assert start.clauses(found) == (Clause.HOLD, Clause.FOUND)
    last = found[-1]
    assert (last.clause, last.holder, last.clears) == (Clause.FOUND, "maintainer", CLEARS)
    assert last.reason == NOTE == start.SELF_FOUND


def test_s165_6_an_accepted_candidate_carries_no_found_hold() -> None:
    record = start_of(node(filed(), IMPLEMENT, accept(minute=1)))
    assert record == {"unheld": "NEEDS_PR", "holds": []}  # a candidate nothing holds


def test_s165_6_the_walk_hands_no_row_for_it() -> None:
    record = Start("NEEDS_PR", (Hold(Kind.FOUND, "o/r#7", HoldState.OPEN),))
    found = walked(blocked_row((7, record)))
    assert found.item is None and found.taken is None
    assert held_clauses(found) == {7: (Clause.FOUND,)}
    assert not any(key.endswith("#7") for key in found.handed.hands)


def test_s165_6_items_show_names_the_clause_and_its_holder() -> None:
    record = Start("NEEDS_PR", (Hold(Kind.FOUND, "o/r#7", HoldState.OPEN),))
    subject = start.IssueTake(
        reference.ItemRef("o/r", 7), True, "BLOCKED", candidate=start.Candidate(7, record), facts=start.Facts("o/r")
    )
    took = start.take(subject, NOW)
    assert took.answer is graph.Answer.NO
    ((because),) = took.because
    assert (because.clause, because.who, because.on) == ("found", holder.Holder.MAINTAINER, None)
    assert because.clears == CLEARS


# -- S-165-8: the query ---------------------------------------------------------------------------

# the base's query texts (dc5927af9), which the triage read sends as they were without the key
BASE = {
    "QUERY": "739c636df614d1ccee053b1e079f0925222391b67fd82bc6afd4d6c0555f2c6d",
    "TEXT_QUERY": "6f577a66508c87de89f346790c526ef9a21fe1eef4bfeaa46d785569d860a4c7",
    "OPEN_PAGE": "4a406d320936256bcb2f04076febec4f100cff27c067175402b0cf4a688442dc",
    "TEXT_OPEN_PAGE": "158167624820e943662bcec419aef0fc7a33d9a8545dc326d89f05e7c7b4b63a",
    "first_label": "a5889357473f7da98097931f9956bf4917717c0664ea6378891f2bd3f122ad1a",
    "numbered_first": "00fad43a701c8389b521737cd3f2fe8fa0c5a72fed583f07f78945e08de255ff",
    "numbered_later": "669a4490ae6703d0c2532c8994b181c989afcd9c107d6d5987bbfce8dd595765",
    "numbered_text": "ed7df84ecd1f0bb4b4835ec5aa2f915a6d52ed128b990924e96632040ca1ca02",
}


def test_s165_8_the_triage_reads_queries_are_byte_for_byte_the_bases() -> None:
    texts = {
        "QUERY": triage_queries.QUERY,
        "TEXT_QUERY": triage_queries.TEXT_QUERY,
        "OPEN_PAGE": triage_queries.OPEN_PAGE,
        "TEXT_OPEN_PAGE": triage_queries.TEXT_OPEN_PAGE,
        "first_label": triage_queries.first_query(True, ["bug"]),
        "numbered_first": triage_queries.numbered_query(True, [3, 5], True),
        "numbered_later": triage_queries.numbered_query(True, [7], False),
        "numbered_text": triage_queries.numbered_query(False, [7], False),
    }
    assert {k: hashlib.sha256(v.encode()).hexdigest() for k, v in texts.items()} == BASE


def test_s165_8_what_they_block_is_asked_only_of_the_apps_issues_since_the_date() -> None:
    nodes = [
        node(filed(), number=7),
        node(filed(), number=8, created=BEFORE),
        node("A person's.", number=9, by="amy"),
        node(filed(), number=10, created="2026-12-12T00:00:00Z"),
    ]
    assert triage_context.self_found_candidates(nodes, BOT, SINCE) == [7, 10]
    assert triage_context.self_found_candidates(nodes, BOT, None) == []
    assert triage_context.self_found_candidates(nodes, None, SINCE) == []
    asked = triage_queries.blocking_query([7, 10])
    assert re.findall(r"a(\d+): issue\(number: \d+\)", asked) == ["7", "10"]
    assert asked.count("blocking(") == 2 and "reactions(" not in asked


# -- the triage read itself, on a fake hub: S-165-7, S-165-8, S-165-14 ----------------------------


class Hub:
    """A fake hub: the triage read's queries answered as test_triage_patch's forge answers them,
    and the candidates' query from the issues each blocks, kept apart from its node, which the open
    issues' query never asks them of; every query text is logged"""

    def __init__(self, tmp_path: Path, *nodes: dict[str, Any]) -> None:
        self.root = tmp_path
        self.issues = {int(n["number"]): {**n, "state": "OPEN", "closedAt": None} for n in nodes}
        for n in self.issues.values():
            n.pop("blocking", None)
        self.blocking: dict[int, list[dict[str, Any]]] = {}
        self.queries: list[str] = []
        self.kinds: list[dict[str, Any]] = []
        self.snapshot = tmp_path / "snapshot.json"

    def forge(self) -> dict[str, Any]:
        return {
            "issues": {str(n): i for n, i in self.issues.items()},
            "pulls": {},
            "tags": [["v1.0.0", "2026-12-01T00:00:00Z"]],
            "milestones": [],
            "decided": [],
        }

    def answer(self, args: list[str]) -> str:
        query = next((a.split("=", 1)[1] for a in args if a.startswith("query=")), "")
        self.queries.append(query)
        asked = [int(n) for n in re.findall(r"a(\d+): issue\(number: \d+\)", query)]
        if asked:  # the candidates' query of their own
            self.kinds.append({"kind": "blocking", "numbers": asked})
            data = {f"a{n}": {"blocking": {"nodes": self.blocking.get(n, [])}} for n in asked}
            return json.dumps({"data": {"repository": data}})
        return gh_answer(json.loads(json.dumps(self.forge())), self.kinds, args)

    def comment(self, number: int, *said: dict[str, Any], at: str) -> None:
        """Comments posted on an issue, which move its updatedAt"""
        kept = self.issues[number]["comments"]["nodes"]
        new = [{"databaseId": 800 + len(kept) + i, **one} for i, one in enumerate(said)]
        self.issues[number].update(comments={"nodes": [*kept, *new]}, updatedAt=at)

    def run(self, *flags: str, since: bool = True, patch: bool = False) -> dict[int, dict[str, Any]]:
        self.queries, self.kinds = [], []
        words = ["o/r", "--json", "--bot-login", BOT, "--role", "maintainer=amy", *flags]
        words += ["--self-found-since", SINCE.isoformat()] if since else []
        words += ["--patch", str(self.snapshot)] if patch else []
        proc = triage_run(self.root, gh_answering(self.answer), *words)
        assert proc.returncode in (0, 1), proc.stderr
        rows = [json.loads(line) for line in proc.stdout.splitlines()]
        return {int(r["number"]): r for r in rows if "number" in r}


def test_s165_8_without_the_key_the_read_sends_its_queries_as_before(tmp_path: Path) -> None:
    hub = Hub(tmp_path, node(filed()))
    rows = hub.run(since=False)
    assert rows[7]["state"] == "NEW"
    assert not any("reactions(" in q or "blocking(" in q for q in hub.queries)
    assert triage_queries.QUERY in hub.queries


def test_s165_7_an_issue_the_gate_filed_stays_held_through_the_apps_writes_until_the_maintainer_accepts_it(
    tmp_path: Path,
) -> None:
    hub = Hub(tmp_path, node(filed(), number=7), node("A person's report.", number=9, by="amy"))
    rows = hub.run()
    assert (rows[7]["state"], rows[7]["note"]) == ("BLOCKED", NOTE)
    assert "start" not in rows[7]  # untriaged: no candidate, so no build session starts on it
    assert rows[9]["state"] == "NEW"  # a person's issue reads as before
    assert {"kind": "blocking", "numbers": [7]} in hub.kinds  # asked of the App's issue alone
    # the session's later writes as the App: a verdict, a comment, an edit adding an item pair, a
    # reading, a decided comment, a decision note, and a blocked-by link removed
    edited = filed(f"{item_marks.pair('o/r', serves=('G-15',))}\nFound a fault in the walk.")
    hub.issues[7].update(
        body=edited,
        lastEditedAt="2026-12-15T09:00:00Z",
        blockedBy=forward([]),
        comments={
            "nodes": [
                *hub.issues[7]["comments"]["nodes"],
                {"databaseId": 801, **IMPLEMENT},
                {"databaseId": 802, **said(NOTED)},
                {"databaseId": 803, **said(threads.reading(None, "2026-12-15T07:00:00Z", repo="o/r"))},
                {"databaseId": 804, **said(questions.decided("build", T0 + dt.timedelta(days=1), "--x", to="amy"))},
                {"databaseId": 805, **said(questions.note("build it", by="amy"))},
            ]
        },
    )
    rows = hub.run()
    assert rows[7]["state"] == "BLOCKED" and rows[7]["note"].endswith(NOTE)
    hub.comment(7, accept(minute=9), at="2026-12-15T10:00:00Z")
    rows = hub.run()
    assert rows[7]["state"] in ("UNBLOCKED", "NEW", "NEEDS_PR")
    assert NOTE not in rows[7]["note"]


def test_s165_14_a_patched_read_reads_an_acceptance_as_any_comment(tmp_path: Path) -> None:
    hub = Hub(tmp_path, node(filed(), IMPLEMENT, number=7))
    first = hub.run(patch=True)  # the first tier 6 read is in full
    assert (first[7]["state"], first[7]["note"]) == ("BLOCKED", NOTE)
    again = hub.run(patch=True)  # nothing changed: the patched read sends its usual queries alone
    assert again[7]["state"] == "BLOCKED"
    assert hub.kinds == [{"kind": "changed", "numbers": []}, {"kind": "numbered", "numbers": []}]
    assert triage_queries.CHANGED_QUERY in hub.queries  # asking nothing of the kept held reading
    moved = (dt.datetime.now(dt.UTC) + dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hub.comment(7, accept(minute=9), at=moved)
    freed = hub.run(patch=True)
    assert freed[7]["state"] == "NEEDS_PR"
    assert {"kind": "numbered", "numbers": [7]} in hub.kinds
    assert not any("reactions(" in q for q in hub.queries)


# the inputs digest a release before D-262 kept for the hub below: START_READ was 2
BEFORE_D_262 = "bd557a3b8fd0a43d"


def test_s165_14_a_reading_kept_before_d_262_is_read_again_though_its_issue_is_unchanged(tmp_path: Path) -> None:
    hub = Hub(tmp_path, node(filed(), IMPLEMENT, number=7))
    hub.run(patch=True)
    held = json.loads(hub.snapshot.read_text(encoding="utf-8"))
    assert held["inputs"] != BEFORE_D_262
    moved = (dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hub.comment(7, accept(minute=9), at=moved)
    # the older release read the issue after the acceptance and, knowing no such key, kept it held
    held["triage"]["7"]["updated"] = moved
    hub.snapshot.write_text(json.dumps({**held, "inputs": BEFORE_D_262}), encoding="utf-8")
    assert hub.run(patch=True)[7]["state"] == "NEEDS_PR"
    # and a reading this release kept is not read again: the same row under its own digest stays
    hub.snapshot.write_text(json.dumps(held), encoding="utf-8")
    assert hub.run(patch=True)[7]["state"] == "BLOCKED"


# -- the gate passes the config's date --------------------------------------------------------------


def test_s165_3_the_gate_passes_the_configs_date_to_its_triage_read(tmp_path: Path) -> None:
    def since(agents: str) -> dt.date | None:
        w = watch.configured(watch.whole(f"[agents]\n{agents}"), tmp_path)
        found: dt.date | None = watch.triage_asked(w).setup.self_found_since
        return found

    assert since("app_id = 1\nself_found_held_since = 2026-12-12\n") == SINCE
    assert since("app_id = 1\n") is None
    assert watch.triage_asked(watch.watch(tmp_path)).setup.self_found_since is None  # no config
