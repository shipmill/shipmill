"""#2923, spec 158: the triage read's cross-issue context (cycles, spec 041; the build issues veto
holds read, spec 067; held and started projects, spec 106 and #1802; grouped requests, #1643; the
states and close times of holds on other items; a parent's state, close and milestone) reads the
facts of the items it needs through a `model.ItemSource`, no body's or comment's text, and gives
what the nodes' text gives, before and after a round trip through the item cache's row. An open
issue whose facts are refused still takes part, by its text"""

import json
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_facts
from shipmill.domain import reference
from shipmill.domain.items import item as items_item
from shipmill.domain.items import item_marks, item_rules, item_text, kind, triage_context, triage_text
from shipmill.domain.items import source as items_source
from shipmill.domain.items.item_text import Ref
from shipmill.domain.marks.agent_marker import marked
from shipmill.forge import triage_facts, triage_queries, triage_reads

from . import items, threads, triage_rules, verdicts
from .test_s158_triage_facts import BOT, REPO, T0, author, issue, round_trip, said
from .test_s158_triage_person import NODES as PERSON_NODES
from .test_triage_state import forward

TRIAGED = verdicts.verdict("implement", ". A bug in the parser")
CHECK_BODY = items.checked("Run the release and see the page.")  # as project check files it
CHECK_TITLE = "Check: the page shows the plan"
REFUSED_LOGIN = "eve/acme"  # model.LOGIN refuses it: the issue's facts are refused, it reads its text
CLOSED_AT = "2026-11-28T10:00:00Z"


def node(
    number: int,
    *comments: dict[str, Any],
    labels: tuple[str, ...] = (),
    body: str = "",
    title: str | None = None,
    subs: Sequence[dict[str, Any]] | None = (),
    blocked: Sequence[dict[str, Any]] = (),
    prs: Sequence[dict[str, Any]] = (),
    refused: bool = False,
) -> dict[str, Any]:
    """An open issue of o/r as the triage read's query returns it; ``subs`` None for one read
    without sub-issues (a forge that refused them); ``refused``, with an outsider's comment whose
    login the model refuses"""
    tail = (said("+1", REFUSED_LOGIN, "NONE", 30),) if refused else ()
    # created as the read asks: the body's facts hold its item pair
    item = issue(*comments, *tail, labels=labels, body=body, number=number, created="2026-12-01T09:00:00Z")
    item["title"] = title or f"issue {number}"
    item["blockedBy"] = forward(list(blocked))
    item["timelineItems"] = forward(list(prs))
    if subs is None:
        del item["subIssues"]
    else:
        item["subIssues"] = forward(list(subs))
    return item


def related(
    number: int, state: str = "OPEN", closed: str | None = None, repo: str = "o/r", title: str = "", body: str = ""
) -> dict[str, Any]:
    """A blockedBy or subIssues node, with the title and body that tell a check issue"""
    return {
        "number": number,
        "state": state,
        "stateReason": "COMPLETED" if state == "CLOSED" else None,
        "closedAt": closed,
        "repository": {"nameWithOwner": repo},
        "title": title or f"issue {number}",
        "body": body,
        "createdAt": "2026-11-01T00:00:00Z",
    }


def as_sub(item: dict[str, Any]) -> dict[str, Any]:
    """An open issue of the read as another's sub-issue node gives it"""
    return related(int(item["number"]), title=item["title"], body=item["body"])


PART_OF_7 = items.part("#7")


def part_of(pr: int, state: str, merged_at: str | None = None) -> dict[str, Any]:
    """A same-repo pull request linked to head #7 by `Part of #7` in shipmill's own body (spec 160)"""
    return {
        "willCloseTarget": False,
        "isCrossRepository": False,
        "source": {"number": pr, "state": state, "title": "Build it", "body": PART_OF_7, "mergedAt": merged_at},
    }


def facts_of(issues: Sequence[dict[str, Any]], folder: Path | None) -> dict[int, items_item.ItemFacts | None]:
    """Each open issue's facts as the triage read reads them, through the cache's row when ``folder``"""
    found: dict[int, items_item.ItemFacts | None] = {}
    for item in issues:
        facts = triage_facts.readable_facts(item, REPO)
        found[int(item["number"])] = facts if facts is None or folder is None else round_trip(folder, facts)
    return found


def sources(issues: Sequence[dict[str, Any]], tmp_path: Path) -> list[triage_facts.ReadItems]:
    """The read's ItemSource over the issues' facts, as read and through the cache"""
    return [triage_facts.ReadItems(issues, facts_of(issues, f), REPO, T0) for f in (None, tmp_path / "shipmill")]


# Cycles (spec 041): every path of cycles' links
def triaged(number: int, **kwargs: Any) -> dict[str, Any]:
    return node(number, said(TRIAGED, minute=0), **kwargs)


CYCLES: dict[str, tuple[list[dict[str, Any]], set[int]]] = {
    "two holding each other": ([triaged(3, blocked=(related(5),)), triaged(5, blocked=(related(3),))], set()),
    "a loop of three, one waiting on it": (
        [
            triaged(3, blocked=(related(5),)),
            triaged(5, blocked=(related(9),)),
            triaged(9, blocked=(related(3),)),
            triaged(11, blocked=(related(3),)),
        ],
        set(),
    ),
    "a person's item on the loop": (
        [node(3, labels=("human",), blocked=(related(5),)), triaged(5, blocked=(related(3),))],
        set(),
    ),
    "an untriaged issue breaks it": ([node(3, blocked=(related(5),)), triaged(5, blocked=(related(3),))], set()),
    "a skipped issue breaks it": ([triaged(3, blocked=(related(5),)), triaged(5, blocked=(related(3),))], {5}),
    "the forge's relations, cased as GitHub spells them": (
        [triaged(3, blocked=(related(5, repo="O/R"),)), triaged(5, subs=(related(3),))],
        set(),
    ),
    "another repo's issue is no link": (
        [triaged(3, blocked=(related(5, repo="x/y"),)), triaged(5, blocked=(related(3),))],
        set(),
    ),
    "an issue naming itself": ([triaged(3, blocked=(related(3),))], set()),
    "a closed hold is no open issue": ([triaged(3, blocked=(related(5),))], set()),
    "a waits-on comment with no label closes it": (  # #3388, S-160-23
        [
            node(3, said(TRIAGED, minute=0), said(threads.waits_on("o/r#5", "it lands first", repo="o/r"), minute=1)),
            triaged(5, blocked=(related(3),)),
        ],
        set(),
    ),
    "a refused issue on the loop": (
        [triaged(3, blocked=(related(5),)), triaged(5, blocked=(related(3),), refused=True)],
        set(),
    ),
}


PAIR = [("o", "r", 3), ("o", "r", 5), ("o", "r", 3)]
RING = [("o", "r", 3), ("o", "r", 5), ("o", "r", 9), ("o", "r", 3)]
LOOPS = {  # each fixture with a loop, by the issues on it; every other one has none
    "two holding each other": dict.fromkeys((3, 5), PAIR),
    "a loop of three, one waiting on it": dict.fromkeys((3, 5, 9), RING),
    "a person's item on the loop": dict.fromkeys((3, 5), PAIR),
    "the forge's relations, cased as GitHub spells them": dict.fromkeys((3, 5), PAIR),
    "a waits-on comment with no label closes it": dict.fromkeys((3, 5), PAIR),
    "a refused issue on the loop": dict.fromkeys((3, 5), PAIR),
}


@pytest.mark.parametrize("name", sorted(CYCLES))
def test_cycles_read_from_the_facts(tmp_path: Path, name: str) -> None:
    issues, skipped = CYCLES[name]
    for source in sources(issues, tmp_path):
        assert triage_context.cycles_facts(issues, REPO, "Triage:", skipped, source, BOT) == LOOPS.get(name, {})


def test_the_cycle_fixtures_name_their_loops_and_hold_a_refused_issue() -> None:
    assert LOOPS.keys() <= CYCLES.keys()
    issues, _ = CYCLES["a refused issue on the loop"]
    assert triage_facts.readable_facts(issues[1], REPO) is None


# Spec 067: the build issues whose spec's approval at notify holds them, by the `item builds=` pair
# that opens each body (spec 160); a pair further down, or the prose line alone, builds nothing
BUILDS = [
    node(3, body=items.build("docs/specs/067-veto-window.md", "the window")),
    node(4, body=marked("Builds part of spec S-067, `docs/specs/067-veto-window.md`: prose alone")),
    node(5, body=marked(f"Fixes a thing\n\n{items.pair(builds='docs/specs/067-veto-window.md')}")),
    node(6, body=items.build("docs/specs/130-start.md", "another spec")),
    node(8, body=items.build("docs/specs/067-veto-window.md", "refused"), refused=True),
]


def test_the_build_issues_specs_read_from_the_facts_as_from_the_text(tmp_path: Path) -> None:
    text = {int(i["number"]): triage_text.build_spec(i) for i in BUILDS}
    assert text == {
        3: "docs/specs/067-veto-window.md",
        4: None,
        5: None,
        6: "docs/specs/130-start.md",
        8: "docs/specs/067-veto-window.md",
    }
    for source in sources(BUILDS, tmp_path):
        assert triage_context.builds_facts(BUILDS, REPO, source) == text


def test_veto_holds_reads_the_spec_holds_of_each_build_issues_spec() -> None:
    def run(query: str, variables: dict[str, Any]) -> dict[str, Any]:
        raise AssertionError("no build issue, no read of the decided pull requests")

    assert triage_rules.veto_holds("o/r", [BUILDS[1]], BOT, T0, run) == {}


# #1643: the requests an open opportunity's `item evidence=` pair names (spec 160)
EVIDENCE = items.opportunity(("#3", "o/r#4", "x/y#5", "#6", "#20"), rest="See #40.")
GROUPED = [
    node(20, labels=("opportunity",), body=EVIDENCE),
    node(21, labels=("Opportunity",), body=items.opportunity(("#3",), rest="## Next\n- #9")),
    node(22, body=EVIDENCE),
    node(23, labels=("opportunity",), body=items.opportunity(("#11",)), refused=True),
]


def test_grouped_requests_read_from_the_facts(tmp_path: Path) -> None:
    for source in sources(GROUPED, tmp_path):
        assert triage_context.grouped_in_facts(GROUPED, REPO, source) == {3: [20, 21], 4: [20], 6: [20], 11: [23]}


def test_an_opportunitys_evidence_is_its_facts() -> None:
    facts = item_facts.issue_facts(GROUPED[0], REPO)
    assert item_marks.evidence_of(facts) == tuple(
        reference.ItemRef.parse(r) for r in ("o/r#3", "o/r#4", "x/y#5", "o/r#6")
    ), "each once, itself none"


# Spec 106, #1802: held and started projects
def project(
    *,
    held: bool = False,
    check: bool = True,
    parts: Sequence[int] = (8,),
    closed: Sequence[int] = (9,),
    inner: Sequence[int] = (60,),
    prs: Sequence[dict[str, Any]] = (),
    comments: Sequence[dict[str, Any]] = (),
    refused: Sequence[int] = (),
    subs_read: bool = True,
    foreign: bool = True,
    done_inner: bool = True,
) -> list[dict[str, Any]]:
    """A project's head #7, its check issue #50 (with its own parts ``inner`` and, when ``done_inner``, #61 closed), its
    open parts and closed ones, and another repo's sub-issue o/x#3; each open issue of the read
    as its parent's sub-issue node gives it"""
    open_parts = [node(n, refused=n in refused) for n in parts]
    inner_parts = [node(n, refused=n in refused) for n in inner]
    check_issue = node(
        50,
        title=CHECK_TITLE,
        body=CHECK_BODY,
        subs=[*map(as_sub, inner_parts), *([related(61, "CLOSED", CLOSED_AT)] if done_inner else [])],
        refused=50 in refused,
    )
    check_issue.update(author=author(BOT, True), authorAssociation="NONE")  # filed by the App: its pair counts (D-62)
    subs = [
        *([as_sub(check_issue)] if check else []),
        *map(as_sub, open_parts),
        *(related(n, "CLOSED", CLOSED_AT) for n in closed),
        *([related(3, repo="o/x")] if foreign else []),
    ]
    labels = ("project", "held") if held else ("project",)
    head = node(7, *comments, labels=labels, subs=subs if subs_read else None, prs=prs, refused=7 in refused)
    return [head, *([check_issue] if check else []), *open_parts, *inner_parts]


REVERTED = {
    "body": threads.reverted(80, 81),
    "createdAt": "2026-11-29T10:00:00Z",
    "author": {"__typename": "Bot", "login": BOT.removesuffix("[bot]")},
    "authorAssociation": "NONE",
}
PROJECTS: dict[str, list[dict[str, Any]]] = {
    "a head with no check issue": project(check=False),
    "a head labelled held": project(held=True),
    "a head labelled held, its check issue refused": project(held=True, refused=(50,)),
    "a head labelled held, a part refused": project(held=True, refused=(8, 60)),
    "a refused head labelled held": project(held=True, refused=(7,)),
    "a head read without sub-issues": project(check=False, subs_read=False),
    "a started project, its parts open": project(),
    "a started project, its parts closed": project(parts=(), inner=()),
    "a started project, no part, a part-of PR merged": project(
        parts=(), closed=(), inner=(), foreign=False, prs=(part_of(80, "MERGED", CLOSED_AT),)
    ),
    "a started project, no part, a PR open": project(
        parts=(), closed=(), inner=(), foreign=False, prs=(part_of(80, "MERGED", CLOSED_AT), part_of(81, "OPEN"))
    ),
    "a started project, its merged PR reverted": project(
        parts=(),
        closed=(),
        inner=(),
        foreign=False,
        prs=(part_of(80, "MERGED", CLOSED_AT),),
        comments=(REVERTED,),
        done_inner=False,
    ),
    "a started project, a refused part": project(refused=(8,)),
    "a started project, its check issue refused": project(parts=(), refused=(50,)),
}
STATES: tuple[dict[item_text.Ref, str], ...] = ({}, {("o", "r", 81): "CLOSED_UNMERGED"})


def started_shown(started: dict[int, item_rules.Started]) -> dict[int, tuple[object, ...]]:
    """Started as a reading compares it: its ends by their latest, the one parent_check reads"""
    return {n: (s.head, s.check, s.done, max(s.ends, default=None), s.progress) for n, s in started.items()}


HELD = dict.fromkeys((7, 50, 8, 60), "project #7 held")
HOLDS = {  # each fixture with a held head, by the issues it holds; every other one holds none
    "a head with no check issue": dict.fromkeys((7, 8), "project #7 held"),
    "a head labelled held": HELD,
    "a head labelled held, its check issue refused": HELD,
    "a head labelled held, a part refused": HELD,
    "a refused head labelled held": HELD,
}
STARTS = {  # each fixture with a started project: whether its work is done, when its last part ended, its progress
    "a started project, its parts open": (False, CLOSED_AT, "(3 of 5 parts open)"),
    # another repo's open sub-issue is a part still open
    "a started project, its parts closed": (False, CLOSED_AT, "(1 of 3 parts open)"),
    # the check issue's closed #61
    "a started project, no part, a part-of PR merged": (True, CLOSED_AT, "(0 of 1 parts open)"),
    "a started project, no part, a PR open": (False, CLOSED_AT, "(0 of 1 parts open)"),
    "a started project, a refused part": (False, CLOSED_AT, "(3 of 5 parts open)"),
    "a started project, its check issue refused": (False, CLOSED_AT, "(2 of 4 parts open)"),
}
REVERT = "a started project, its merged PR reverted"
MERGED = (True, CLOSED_AT, "(no part filed, 1 PR merged)")


def started_as(name: str, bot: str | None, states: dict[Ref, str]) -> tuple[object, ...] | None:
    """What the started project of a fixture reads; a merged PR is no work while the revert the bot
    opened stands (spec 079)"""
    if name != REVERT:
        return STARTS.get(name)
    return (False, None, "(no part filed, 0 PR merged)") if bot == BOT and not states else MERGED


@pytest.mark.parametrize("name", sorted(PROJECTS))
def test_projects_read_from_the_facts(tmp_path: Path, name: str) -> None:
    issues = PROJECTS[name]
    for source in sources(issues, tmp_path):
        for bot in (None, BOT):
            projects = triage_context.projects_of(issues, REPO, bot, source)
            assert item_rules.held_rule(projects) == HOLDS.get(name, {}), bot
            for states in STATES:
                read = started_as(name, bot, states)
                expected = {} if read is None else dict.fromkeys((7, 50), (7, 50, *read))
                assert started_shown(item_rules.started_rule(projects, REPO, states)) == expected


def started_check(*comments: dict[str, Any], labels: tuple[str, ...] = ()) -> tuple[dict[str, Any], item_rules.Started]:
    """A started project's check issue, its parts closed, with ``comments`` and ``labels``"""
    issues = project(parts=(), inner=(), foreign=False)
    check = issues[1]
    waiting = issue(*comments, labels=labels, number=50)
    check["comments"], check["labels"] = waiting["comments"], waiting["labels"]
    return check, triage_rules.started_projects(issues, REPO, BOT, {})[50]


@pytest.mark.parametrize("labels", [(), ("text-wait",)])
@pytest.mark.parametrize(
    ("wait", "state", "found"),
    [
        (threads.waits_on("o/r#5", "it lands first", repo="o/r"), "OPEN", ("BLOCKED", "o/r#5:open project #7")),
        (
            threads.waits_on("o/r#5", "it lands first", repo="o/r"),
            "CLOSED",
            ("VERIFY_DUE", "project #7: run its ## Check"),
        ),
        (threads.waits_on("o/r#5", turn=True, repo="o/r"), "OPEN", ("VERIFY_DUE", "project #7: run its ## Check")),
    ],
)
def test_3388_a_project_checks_wait_holds_it_with_and_without_the_label(
    labels: tuple[str, ...], wait: str, state: str, found: tuple[str, str]
) -> None:
    """S-160-23: the App's waits-on comment alone is the wait, from the text and from the facts"""
    check, started = started_check(said(wait, minute=1), labels=labels)
    states = {("o", "r", 5): state}
    facts = item_facts.issue_facts(check, REPO, bot_login=BOT)
    children = {ref: ("CLOSED", CLOSED_AT) for ref in facts.children}
    seen = item_rules.holds_facts(facts, BOT, children)
    assert item_rules.project_check(check, started, states, REPO, BOT, T0) == found
    assert item_rules.project_check_rule(facts, started, states, seen, BOT, T0) == found


@pytest.mark.parametrize("labels", [("upstream",), ("upstream", "text-wait")])
def test_3388_an_upstream_reports_wait_on_another_repo_owns_it_with_and_without_the_label(
    labels: tuple[str, ...],
) -> None:
    wait = said(threads.waits_on("x/y#5", "it lands first", repo="o/r"), minute=1)
    for comments, unowned in (((wait,), False), ((), True)):
        report = node(3, *comments, labels=labels) | {"assignees": {"nodes": []}}
        facts = item_facts.issue_facts(report, REPO, bot_login=BOT)
        assert triage_text.unowned(report, REPO, None, BOT) is unowned
        assert item_rules.unowned_facts(facts, None, BOT) is unowned


def test_3387_a_part_no_reader_could_read_is_open() -> None:
    """A project's check waits on a part whose facts aren't held, as a plain parent's does"""
    issues = project(parts=(8,), inner=(), foreign=False)
    known = {}
    for item in (issues[0], issues[1]):
        facts = item_facts.issue_facts(item, REPO, bot_login=BOT)
        known[facts.ref] = facts
    for number in (9, 61):  # closed parts the reader holds; #8 it doesn't
        ref = reference.ItemRef("o/r", number)
        known[ref] = items_item.ItemFacts(
            ref,
            kind.Kind.ISSUE,
            open=False,
            updated_at=CLOSED_AT,
            closed_at=CLOSED_AT,
            closed_as=items_item.Closed.COMPLETED,
        )
    source = item_rules.KnownItems(known, T0)
    heads = {n: item_rules.project_facts(known[reference.ItemRef("o/r", n)], {}, BOT, source) for n in (7, 50)}
    started = item_rules.started_rule(heads, REPO)
    assert (started[50].done, started[50].progress) == (False, "(1 of 3 parts open)")


def test_the_project_fixtures_hold_every_named_reading_and_refused_parts() -> None:
    assert HOLDS.keys() | STARTS.keys() | {REVERT} == PROJECTS.keys() - {"a head read without sub-issues"}
    for name in ("a head labelled held, a part refused", "a started project, a refused part"):
        assert any(triage_facts.readable_facts(i, REPO) is None for i in PROJECTS[name]), name


# Holds on other items: their states and close times, from the facts a states read gives
NOT_PLANNED = {"__typename": "Issue", "state": "CLOSED", "stateReason": "NOT_PLANNED", "closedAt": CLOSED_AT}
STATE_NODES: dict[tuple[str, str, int], dict[str, Any] | None] = {
    ("o", "r", 4): {"__typename": "Issue", "state": "CLOSED", "stateReason": "COMPLETED", "closedAt": CLOSED_AT},
    ("o", "r", 5): {"__typename": "Issue", "state": "OPEN", "stateReason": None, "closedAt": None},
    ("o", "r", 6): NOT_PLANNED,
    ("o", "r", 8): {"__typename": "PullRequest", "state": "OPEN", "closedAt": None},
    ("o", "r", 10): {"__typename": "PullRequest", "state": "MERGED", "closedAt": CLOSED_AT},
    ("o", "r", 11): {"__typename": "PullRequest", "state": "CLOSED", "closedAt": CLOSED_AT},
    ("o", "r", 12): None,
    ("x", "lib", 6): {"__typename": "Issue", "state": "OPEN", "stateReason": None, "closedAt": None},
    ("o", "r", 30): {**NOT_PLANNED, "stateReason": "COMPLETED", "labels": {"nodes": [{"name": "Planned"}]}},
    ("o", "r", 31): {**NOT_PLANNED, "labels": {"nodes": [{"name": "wontfix"}]}},
    ("o", "r", 32): {"__typename": "Issue", "state": "OPEN", "stateReason": None, "closedAt": None},
}
ALIAS = re.compile(r'r(\d+): repository\(owner: "([^"]+)", name: "([^"]+)"\) \{ issueOrPullRequest\(number: (\d+)\)')


def answer(query: str) -> dict[str, Any]:
    """GitHub's answer to a states_query, each alias's node as STATE_NODES holds it, labels only
    where the query asks for them"""
    data: dict[str, Any] = {}
    for alias in re.finditer(r"r\d+: repository.*?\} \} \}", query):
        found = ALIAS.match(alias[0])
        assert found is not None, alias[0]
        number, owner, name, item = found.groups()
        held = STATE_NODES.get(item_text.fold((owner, name, int(item))))
        if held is not None and "labels(" not in alias[0]:
            held = {k: v for k, v in held.items() if k != "labels"}
        data[f"r{number}"] = {"issueOrPullRequest": held}
    return data


def gh(argv: list[str]) -> subprocess.CompletedProcess[str]:
    query = argv[-1].removeprefix("query=")
    return subprocess.CompletedProcess(argv, 0, json.dumps({"data": answer(query)}), "")


REFS = {r for r in STATE_NODES} | {("O", "R", 5), ("o", "r", 7)}
LABELLED = frozenset({("o", "r", 30), ("o", "r", 31), ("o", "r", 32), ("o", "r", 4)})


def test_holds_states_and_close_times_read_from_the_facts_as_from_the_answer() -> None:
    ordered = sorted(REFS)
    states, closes = triage_reads.read_states(answer(triage_queries.states_query(ordered, LABELLED)), ordered)
    found = triage_context.upstream_facts(set(REFS), LABELLED, triage_facts.StateReads(LABELLED, gh))
    issues = {ref for ref, node in STATE_NODES.items() if node is not None and node["__typename"] == "Issue"}
    assert found[:2] == (states, closes)
    assert {item_text.fold(ref) for ref in found[2]} == issues
    assert states[("o", "r", 6)] == "NOT_PLANNED" and states[("o", "r", 11)] == "CLOSED_UNMERGED"
    assert states[("o", "r", 12)] == states[("o", "r", 7)] == "UNKNOWN"
    assert found[3] == {("o", "r", 30)}
    assert triage_context.upstream_facts(set(), LABELLED, triage_facts.StateReads(LABELLED, gh)) == (
        {},
        {},
        frozenset(),
        frozenset(),
    )


# #2922's note: a parent's state, close time and milestone from the parent's own facts
@pytest.mark.parametrize("name", sorted(PERSON_NODES))
def test_a_parent_reads_from_its_own_facts_as_from_the_read(tmp_path: Path, name: str) -> None:
    item = PERSON_NODES[name]
    for source in sources([item], tmp_path):
        facts = triage_facts.readable_facts(item, REPO)
        assert facts is not None
        assert item_rules.parent_facts(facts, source, item) == item_rules.parent_read(item)


def test_the_parent_fixtures_reach_an_open_and_a_closed_parent_with_a_milestone() -> None:
    read = {item_rules.parent_read(n) for n in PERSON_NODES.values()}
    assert {p.state for p in read if p is not None} >= {"OPEN", "CLOSED"}
    assert any(p is not None and p.milestone is not None for p in read)
    assert None in read


def test_a_refused_open_parent_reads_as_the_issues_read_gave_it() -> None:
    parent = node(3, refused=True)
    child = node(7, labels=("human",))
    child["parent"] = {
        "number": 3,
        "state": "OPEN",
        "closedAt": None,
        "repository": {"nameWithOwner": "o/r"},
        "milestone": {"title": "1.5.0"},
    }
    facts = triage_facts.readable_facts(child, REPO)
    assert facts is not None and triage_facts.readable_facts(parent, REPO) is None
    source = triage_facts.ReadItems([parent, child], {3: None, 7: facts}, REPO, T0)
    assert item_rules.parent_facts(facts, source, child) == item_text.Parent("OPEN", None, "1.5.0")


def test_a_closed_check_issue_keeps_its_title_when_it_is_also_a_blocker_and_a_parent(tmp_path: Path) -> None:
    check = related(50, "CLOSED", CLOSED_AT, title=CHECK_TITLE, body=CHECK_BODY)
    blocked = node(9, blocked=({k: v for k, v in check.items() if k not in ("title", "body")},))
    blocked["parent"] = {**check, "milestone": None}
    head = node(7, labels=("project",), subs=(check, related(8)))
    issues = [blocked, head, node(8)]
    for source in sources(issues, tmp_path):
        assert (
            item_rules.held_rule(triage_context.projects_of(issues, REPO, BOT, source)) == {}
        )  # its check issue: not held


def test_a_closed_parent_keeps_its_milestone_when_it_is_also_a_blocker(tmp_path: Path) -> None:
    """#2937's review: the blocker's node, read without a milestone, doesn't hide the parent's"""
    child = node(10)
    child["parent"] = {
        "number": 5,
        "state": "CLOSED",
        "closedAt": CLOSED_AT,
        "repository": {"nameWithOwner": "o/r"},
        "milestone": {"title": "2.0"},
    }
    blocked = node(11, blocked=(related(5, "CLOSED", CLOSED_AT),))
    issues = [blocked, child]
    text = item_rules.person_text(child, REPO, BOT)
    assert text.missed == "parent #5 is in milestone 2.0, this is in no milestone"
    for source in sources(issues, tmp_path):
        facts = triage_facts.readable_facts(child, REPO)
        assert facts is not None
        assert item_rules.parent_facts(facts, source, child) == item_rules.parent_read(child)
        assert item_text.person_facts(facts, BOT, item_rules.parent_facts(facts, source, child)) == text


def test_the_read_answers_unread_for_a_refused_issue_and_one_outside_it() -> None:
    refused = node(5, refused=True)
    source = triage_facts.ReadItems([refused], {5: None}, REPO, T0)
    found = source.read([reference.ItemRef("o/r", 5), reference.ItemRef("o/r", 6)], max_age=item_rules.CONTEXT_AGE)
    assert found == {
        reference.ItemRef("o/r", 5): items_source.Unread(
            reference.ItemRef("o/r", 5), "its facts are refused, it reads its text"
        ),
        reference.ItemRef("o/r", 6): items_source.Unread(reference.ItemRef("o/r", 6), "not in the read"),
    }
