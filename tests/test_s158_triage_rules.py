"""#2924, spec 158: model.derive gives the triage read's states. `triage.TriageRules` is
model.Rules over this version's triage state rule (`triage.read_state`, which the triage read's
run calls too), and derives from the facts of the items a reader holds what the run reads from
GitHub: each open issue's state, note and holder, the same, before and after a round trip
through the item cache's row (S-158-6, S-158-22)"""

import datetime as dt
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_cache, model
from shipmill.errors import ReleaseError
from shipmill.state import triage

from . import questions, verdicts
from . import test_s158_item_cache as cached
from . import test_s158_triage_checks as checks
from . import test_s158_triage_context as context
from . import test_s158_triage_facts as gate
from . import test_s158_triage_holds as holds
from . import test_s158_triage_person as person
from .test_s158_triage_facts import BOT, REPO, T0, author, issue, round_trip, said
from .test_triage_state import backward, first_page, tag

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "github-issue-triage" / "scripts" / "triage_state.py"
RETRY = dt.timedelta(hours=4)
UTC = dt.UTC
ROLE_FLAGS = ("--role", "maintainer=amy", "--role", "design=dee,@o/designers")
ROLES: triage.Roles = {"maintainer": (("amy",), ()), "design": (("dee",), ("@o/designers",))}

# A stand-in gh on PATH: the first query's page, each states_query alias's node, and the merged
# decided pull requests, from one file
FAKE_GH = """#!{python}
import json, os, re, sys
query = next(a[len("query="):] for a in sys.argv[1:] if a.startswith("query="))
fake = json.loads(open(os.environ["FAKE_GH_DATA"], encoding="utf-8").read())
alias = re.compile(
    r'r(\\d+): repository\\(owner: "([^"]+)", name: "([^"]+)"\\) \\{{ issueOrPullRequest\\(number: (\\d+)\\)'
)
found = alias.findall(query)
states = fake["states"]
if found:
    data = {{f"r{{i}}": {{"issueOrPullRequest": states.get(f"{{o}}/{{n}}#{{k}}".lower())}} for i, o, n, k in found}}
elif "decided: pullRequests" in query:
    page = {{"pageInfo": {{"hasNextPage": False, "endCursor": None}}, "nodes": fake["decided"]}}
    data = {{"repository": {{"decided": page}}}}
else:
    data = {{"repository": fake["first"]}}
print(json.dumps({{"data": data}}))
"""


@dataclass(frozen=True)
class Group:
    """One read: its open issues' nodes, the states_query node of each other item its holds name
    (None for one GitHub gives no node for), the merged decided pull requests, its tags, and the
    triage read's flags beside --json, --no-cache and --bot-login"""

    nodes: list[dict[str, Any]]
    states: Mapping[str, dict[str, Any] | None] = field(default_factory=dict)
    decided: Sequence[dict[str, Any]] = ()
    tags: Sequence[dict[str, Any]] = ()
    flags: tuple[str, ...] = ()


def issue_node(state: str = "OPEN", closed: str | None = None, reason: str = "COMPLETED") -> dict[str, Any]:
    """A states_query node of an issue"""
    return {
        "__typename": "Issue",
        "state": state,
        "stateReason": reason if state == "CLOSED" else None,
        "closedAt": closed,
    }


def pull_node(state: str = "OPEN", closed: str | None = None) -> dict[str, Any]:
    """A states_query node of a pull request"""
    return {"__typename": "PullRequest", "state": state, "closedAt": closed}


def keyed(states: Mapping[triage.Ref, dict[str, Any] | None]) -> dict[str, dict[str, Any] | None]:
    return {f"{o}/{n}#{k}".lower(): node for (o, n, k), node in states.items()}


HOLD_STATES = keyed(
    {
        ("o", "r", 4): issue_node("CLOSED", holds.CLOSED_LATE),
        ("o", "r", 5): issue_node(),
        ("x", "lib", 6): issue_node(),
        ("o", "r", 7): issue_node(),
        ("o", "r", 8): pull_node(),
        ("o", "r", 9): issue_node(),
    }
)
PERSON_STATES = keyed({("o", "r", 8): issue_node(), ("o", "r", 9): issue_node()})
CONTEXT_STATES = keyed(context.STATE_NODES)
REVERT_STATES = (
    keyed({("o", "r", 80): pull_node("MERGED", context.CLOSED_AT), ("o", "r", 81): pull_node()}),
    keyed(
        {
            ("o", "r", 80): pull_node("MERGED", context.CLOSED_AT),
            ("o", "r", 81): pull_node("CLOSED", "2026-11-30T10:00:00Z"),
        }
    ),
)
STABLE_TAG = tag(checks.STABLE[1], checks.STABLE[0].strftime("%Y-%m-%dT%H:%M:%SZ"))


def readable(nodes: Sequence[dict[str, Any]]) -> bool:
    """Whether the model takes every open issue's facts: derive reads no issue by its text"""
    return all(triage.readable_facts(n, REPO) is not None for n in nodes)


def iso(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def veto_window(now: dt.datetime) -> list[dict[str, Any]]:
    """A spec pull request merged an hour ago, approved at notify, its window two days long"""
    mark = questions.decided("accepted-spec", now + dt.timedelta(days=2), "Approved")
    return [
        {
            "number": 90,
            "mergedAt": iso(now - dt.timedelta(hours=1)),
            "updatedAt": iso(now - dt.timedelta(hours=1)),
            "files": {
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [{"path": "docs/specs/067-veto-window.md"}],
            },
            "comments": {
                "nodes": [
                    {
                        "body": mark,
                        "createdAt": iso(now - dt.timedelta(hours=1)),
                        "author": author(BOT, bot=True),
                        "authorAssociation": "NONE",
                    }
                ]
            },
        }
    ]


def opportunity(n: int) -> str:
    """A request's opportunity verdict, its pair naming the opportunity #n it was grouped into"""
    return verdicts.grouped(f"#{n}", None, ", the import story.")


PARKED = issue(said(verdicts.verdict("clarify", ". Which parser?"), minute=0), number=40)
PARKED["updatedAt"] = "2026-11-01T08:00:00Z"
UNOWNED = issue(said(verdicts.verdict("upstream"), minute=0), labels=("upstream",), number=41)
OWNED = issue(said(verdicts.verdict("upstream"), minute=0), labels=("upstream",), number=42)
OWNED["assignees"] = {"nodes": [{"login": "bob"}]}


def groups() -> dict[str, Group]:
    """Every fixture the per-slice tests hold, each as one read; the reads with an issue whose
    facts the model refuses are left out, as derive holds no facts for it"""
    now = dt.datetime.now(UTC)
    found: dict[str, Group] = {}
    for name, node in gate.NODES.items():
        found[f"gate: {name}"] = Group([node])
        found[f"gate, trusted only: {name}"] = Group([node], flags=("--trusted-only",))
    for name, node in holds.NODES.items():
        found[f"holds: {name}"] = Group([node], HOLD_STATES)
    for name, node in checks.NODES.items():
        found[f"checks: {name}"] = Group([node])
        found[f"checks, a stable tag since: {name}"] = Group([node], tags=(STABLE_TAG,))
    for name, node in person.NODES.items():
        found[f"person: {name}"] = Group([node], PERSON_STATES)
        found[f"person, with roles: {name}"] = Group([node], PERSON_STATES, flags=ROLE_FLAGS)
    for name, (nodes, _) in context.CYCLES.items():
        found[f"cycles: {name}"] = Group(nodes, CONTEXT_STATES)
    for name, nodes in context.PROJECTS.items():
        for i, states in enumerate(REVERT_STATES):
            found[f"projects {i}: {name}"] = Group(nodes, states)
    found["grouped requests"] = Group(context.GROUPED[:3], CONTEXT_STATES)
    found["build issues in a veto window"] = Group(context.BUILDS[:4], decided=veto_window(now))
    found["build issues past a closed window"] = Group(
        context.BUILDS[:4], decided=veto_window(now - 3 * dt.timedelta(days=1))
    )
    found["requests grouped into opportunities"] = Group(
        [
            issue(said(opportunity(30)), number=33),
            issue(said(opportunity(31)), number=34),
            issue(said(opportunity(32)), number=35),
            issue(said(verdicts.verdict("opportunity", ". On hold: waits on #30")), number=36),
            issue(said(opportunity(30), "eve", "NONE"), number=37),
            issue(said(opportunity(38)), number=38),
        ],
        CONTEXT_STATES,
    )
    found["parked past parked_days"] = Group([PARKED], flags=("--parked-days", "1"))
    found["upstream reports, owned and not"] = Group([UNOWNED, OWNED])
    return {name: g for name, g in found.items() if readable(g.nodes)}


GROUPS = groups()


def run_read(tmp_path: Path, group: Group) -> dict[int, dict[str, Any]]:
    """The triage read's --json rows of the group's open issues, by number"""
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    gh = fakes / "gh"
    gh.write_text(FAKE_GH.format(python=sys.executable), encoding="utf-8")
    gh.chmod(0o700)
    data = tmp_path / "gh.json"
    first = first_page(group.nodes, tags=backward(list(group.tags)) if group.tags else None)
    # GitHub gives each open issue of the read as open when a hold names it
    states = {**{f"o/r#{n['number']}": issue_node() for n in group.nodes}, **group.states}
    data.write_text(json.dumps({"first": first, "states": states, "decided": list(group.decided)}), encoding="utf-8")
    env = {"PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]), "FAKE_GH_DATA": str(data)}
    cmd = [sys.executable, str(SCRIPT), "o/r", "--json", "--no-cache", "--bot-login", BOT, *group.flags]
    # a checkout without docs/product.md: spec 111's reads stay off
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=tmp_path, encoding="utf-8")
    assert proc.returncode in (0, 1), proc.stderr
    rows = [json.loads(line) for line in proc.stdout.splitlines()]
    return {int(r["number"]): r for r in rows if "number" in r}


def held_facts(group: Group, now: dt.datetime, folder: Path | None) -> list[model.ItemFacts]:
    """The facts a reader holds of the group's items, each through the item cache's row in
    ``folder`` (as read with None): each open issue's own, each item the forge relates to one as
    its node gave it, and each other item its holds name as GitHub's states_query gives it"""
    opened = {int(n["number"]): triage.issue_facts(n, REPO, bot_login=BOT) for n in group.nodes}
    source = triage.ReadItems(group.nodes, dict(opened), REPO, now)
    known: dict[model.ItemRef, model.ItemFacts] = {f.ref: f for f in opened.values()}
    related = [r for f in opened.values() for r in (*f.blocked_by, *f.children, *([f.parent] if f.parent else []))]
    for ref, answer in source.read(related, max_age=triage.HOLD_AGE).items():
        if isinstance(answer, model.Known) and ref not in known:
            known[ref] = answer.facts
    for key, node in group.states.items():
        repo, _, number = key.partition("#")
        ref = model.ItemRef(repo, int(number))
        facts = None if node is None else triage.state_facts(ref, node)
        if facts is not None and ref not in known:
            known[ref] = facts
    return [f if folder is None else round_trip(folder, f) for f in known.values()]


def rules(group: Group) -> triage.TriageRules:
    """The rules the group's flags give, its repo reads from what the read holds"""
    flags = list(group.flags)
    stable = triage.latest_stable(list(group.tags)) if group.tags else None
    setup = triage.Setup(
        bot_login=BOT,
        trusted_only="--trusted-only" in flags,
        roles=ROLES if "--role" in flags else None,
        parked_days=int(flags[flags.index("--parked-days") + 1]) if "--parked-days" in flags else 0,
    )
    return triage.TriageRules(setup, triage.Releases(stable, None, group.decided), RETRY)


# The notes that quote an issue's text, which its facts never hold: a MALFORMED_DEPENDS line and an
# unreadable Revisit on line. derive names the line by its number and quotes nothing; the state and
# holder are the same
def same_note(state: str, run: str, derived: str | None) -> bool:
    if state == "MALFORMED_DEPENDS":
        return derived is not None and all(part.startswith("line ") for part in derived.split(" | ")[:1])
    if run.startswith("revisit line unreadable: "):
        return derived == "revisit line unreadable: "
    return run == derived


@pytest.mark.parametrize("name", sorted(GROUPS))
def test_s158_6_derive_gives_the_triage_reads_states(tmp_path: Path, name: str) -> None:
    group = GROUPS[name]
    rows = run_read(tmp_path, group)
    now = dt.datetime.now(UTC)
    held = held_facts(group, now, tmp_path / "shipmill")
    _, triaged = model.derive(held, model.GateRecord(), now, rules(group))
    assert set(rows) == {int(n["number"]) for n in group.nodes}
    for number, row in rows.items():
        found = triaged[model.ItemRef("o/r", number)]
        assert (found.state, found.held_by.value) == (row["state"], row["holder"]), (number, row, found)
        assert same_note(row["state"], row["note"], found.note), (number, row["note"], found.note)
        assert (found.row, found.tier) == (triage.STATE_ROWS[row["state"]].row, row["tier"])


def test_the_groups_reach_the_states_the_rule_gives(tmp_path: Path) -> None:
    """The fixtures reach every state the open issues' rule decides from these reads"""
    now = dt.datetime.now(UTC)
    reached: set[str] = set()
    for i, group in enumerate(GROUPS.values()):
        _, triaged = model.derive(held_facts(group, now, tmp_path / str(i)), model.GateRecord(), now, rules(group))
        reached |= {t.state for r, t in triaged.items() if r.number in {int(n["number"]) for n in group.nodes}}
    assert reached >= {
        "NEW", "NEEDS_PR", "IN_PROGRESS", "BLOCKED", "UNBLOCKED", "TRIAGED", "POSTPONED", "REVISIT",
        "CYCLE", "UNREAD", "NEEDS_DECISION", "DECIDED", "VETOED",
        "UNTRUSTED", "UPSTREAM", "UPSTREAM_UNOWNED", "WITH_PERSON", "VERIFY_DUE", "CHECK_FAILED",
        "NO_ASSIGNEE", "ASSIGN_DUE", "HANDOFF_DUE", "PARKED_DUE", "OPPORTUNITY_CLOSED", "STALE_HANDOFF",
    }  # fmt: skip
    assert not reached & {"MALFORMED_DEPENDS", "UNFILLED"}  # spec 160 (#2960): no Depends on line reads them
    # S-160-23: the owner's hold sentence with no reading is UNREAD, no longer HOLD_UNLINKED


def test_s158_6_the_rule_reads_no_github_and_no_node() -> None:
    """TriageRules reads the facts it is given and the repo reads it is handed, nothing else: an
    issue held on an item it holds no facts for reads that hold UNKNOWN, as a read GitHub gave
    no state for"""
    now = dt.datetime(2026, 12, 15, 12, tzinfo=UTC)
    node = holds.held(body="Depends on #5", depends=("#5",))
    facts = triage.issue_facts(node, REPO, bot_login=BOT)
    _, triaged = model.derive(
        [facts], model.GateRecord(), now, triage.TriageRules(triage.Setup(bot_login=BOT), triage.Releases(), RETRY)
    )
    blocked = triage.STATE_ROWS["BLOCKED"]
    held_by = model.Holder(blocked.holder)
    assert triaged[facts.ref] == model.Triaged("BLOCKED", "o/r#5:unknown", held_by, blocked.row, blocked.tier)


def test_a_verdicts_direction_and_grouping_are_its_facts() -> None:
    """#2924: a triage comment's first line's goals, its Won't fix hit and the items of its repo it
    was grouped into are facts of its remark, with no text"""
    body = "Triage: **won't fix**: it hits N-3\n\nServes: G-4. Grouped into #12, then grouped into x/y#9"
    verdict = triage.verdict_facts(body, "Triage:", REPO)
    assert (verdict.lead, verdict.hits, verdict.grouped) == ((), "N-3", (model.ItemRef("o/r", 12),))
    led = triage.verdict_facts("Triage: **implement**. Serves: G-2, G-5", "Triage:", REPO)
    assert (led.lead, led.serves) == ((model.GoalRef.parse("G-2"), model.GoalRef.parse("G-5")),) * 2
    with pytest.raises(ReleaseError, match="non-goal"):
        model.TriageVerdict(None, hits="G-1")


DIRECTION = json.dumps({"goals": [{"id": "G-2"}, {"id": "G-3", "state": "dropped"}], "non_goals": [{"id": "N-1"}]})
DIRECTED = [
    "Triage: **implement**. Serves: G-2",
    "Triage: **implement**. Serves: G-3",
    "Triage: **implement**. Serves: G-9",
    "Triage: **implement**.\n\nServes: G-9",
    "Triage: **won't fix**: it hits N-1",
    "Triage: **won't fix**: it hits N-4",
    "Triage: **opportunity**. Serves: G-9",
]


@pytest.mark.parametrize("body", DIRECTED)
@pytest.mark.parametrize("who", ["amy", "eve"])
def test_spec_111s_direction_reads_the_facts_as_the_text(tmp_path: Path, body: str, who: str) -> None:
    node = issue(said(body, who, "OWNER" if who == "amy" else "NONE"))
    facts = round_trip(tmp_path / "shipmill", triage.issue_facts(node, REPO))
    ids = triage.DirectionIds(lambda: DIRECTION)
    for state in (("NEEDS_PR", ""), ("TRIAGED", "x"), ("BLOCKED", "y")):
        text = triage.direction_revisit(node, state, "Triage:", BOT, ids)
        assert triage.direction_rule_facts(facts, state, BOT, ids) == text


@pytest.mark.parametrize("name", ["parked", "opportunity", "fresh"])
def test_spec_092s_parking_reads_the_facts_as_the_text(tmp_path: Path, name: str) -> None:
    node = {
        "parked": PARKED,
        "opportunity": issue(said(opportunity(30)), number=43),
        "fresh": {**PARKED, "updatedAt": "2026-12-15T08:00:00Z"},
    }[name]
    facts = round_trip(tmp_path / "shipmill", triage.issue_facts(node, REPO))
    now = dt.datetime(2026, 12, 15, 12, tzinfo=UTC)
    for found in (("TRIAGED", ""), ("NEEDS_PR", "")):
        assert triage.parked_rule(facts, found, 7, now, BOT) == triage.parked_due(node, found, "Triage:", 7, now, BOT)


def s149_3() -> list[model.ItemFacts]:
    """S-149-3's fixture as facts: an issue its owner postponed, waiting on a blocker that waits on
    an open pull request"""
    owner = model.Author("amy", model.Association.OWNER)
    postpone = model.Remark(owner, T0, mark=model.CommentMark.TRIAGE, verdict=model.TriageVerdict("postponed"))
    return [
        cached.issue(4, waits_on=(cached.ref(5),), labels=model.Labels.of(["postponed"]), comments=(postpone,)),
        cached.issue(5, waits_on=(cached.ref(6),)),
        cached.pull(6),
    ]


def test_s158_22_the_round_trip_gives_equal_facts_and_the_same_readings(tmp_path: Path) -> None:
    now = dt.datetime.now(UTC)
    reads = {"S-149-3": (s149_3(), triage.TriageRules(triage.Setup(), triage.Releases(), RETRY))}
    reads |= {name: (held_facts(g, now, None), rules(g)) for name, g in GROUPS.items()}
    for i, (name, (read, rule)) in enumerate(reads.items()):
        tripped = [round_trip(tmp_path / str(i), f) for f in read]
        assert tripped == read, name
        assert model.derive(tripped, model.GateRecord(), now, rule) == model.derive(read, model.GateRecord(), now, rule)


@pytest.mark.parametrize(
    ("column", "value", "refused"),
    [
        ("key", "acme/widget", "holds the facts of"),
        ("kind", "bug", "kind|Kind|not a valid"),
        ("goal", "goal two", "no goal id"),
        ("project", "#3", "ItemRef|owner/name#N|reference"),
    ],
)
def test_s158_22_a_value_its_type_refuses_is_refused_on_read(column: str, value: str, refused: str) -> None:
    encoded = item_cache.encode(cached.issue(7, waits_on=(cached.ref(9),)), T0)
    row, links = encoded.row, encoded.links
    rows = [dict(zip(("src", "dst", "kind", "seq", "dst_ref"), link, strict=True)) for link in links]
    assert item_cache.decode(row, rows).facts.waits_on == (cached.ref(9),)
    with pytest.raises((ReleaseError, ValueError), match=refused):
        item_cache.decode({**row, column: value}, rows)


@pytest.mark.parametrize(("key", "value"), [("kind", "blocks"), ("dst", "acme/widget"), ("dst_ref", "#9")])
def test_s158_22_a_link_its_type_refuses_is_refused_on_read(key: str, value: str) -> None:
    encoded = item_cache.encode(cached.issue(7, waits_on=(cached.ref(9),)), T0)
    row, links = encoded.row, encoded.links
    rows = [{**dict(zip(("src", "dst", "kind", "seq", "dst_ref"), link, strict=True)), key: value} for link in links]
    with pytest.raises((ReleaseError, ValueError)):
        item_cache.decode(row, rows)


@pytest.mark.parametrize("label", ["", None, 7])
def test_s158_22_a_label_its_type_refuses_is_refused_on_read(label: object) -> None:
    row = item_cache.encode(cached.issue(7, labels=model.Labels.of(["bug"])), T0).row
    facts = str(row["facts"]).replace('"bug"', json.dumps(label), 1)
    with pytest.raises((ReleaseError, ValueError)):
        item_cache.decode({**row, "facts": facts}, [])


class Recorded:
    """A GraphQL runner answering the tags query and the decided pull requests, recording each"""

    def __init__(self, tags: Sequence[dict[str, Any]], decided: Sequence[dict[str, Any]] = ()) -> None:
        self.tags, self.decided = list(tags), list(decided)
        self.asked: list[str] = []

    def __call__(self, query: str, variables: dict[str, str | int]) -> dict[str, Any]:
        if "decided: pullRequests" in query:
            self.asked.append("decided")
            page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": self.decided}
            return {"data": {"repository": {"decided": page}}}
        self.asked.append("tags")
        return {"data": {"repository": {"tags": backward(self.tags)}}}


def no_execute(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"no command runs: {cmd}")


def test_rules_of_sets_the_rules_as_the_triage_reads_flags(tmp_path: Path) -> None:
    flags = ["--bot-login", BOT, "--trusted-only", *ROLE_FLAGS, "--parked-days", "3", "--home", "o/home"]
    found = triage.rules_of(flags, tmp_path, RETRY, Recorded([]), no_execute)
    assert found.setup == triage.Setup(bot_login=BOT, trusted_only=True, home="o/home", roles=ROLES, parked_days=3)
    assert found.retry == RETRY
    for wrong in (["--wip", "2"], ["--parked-days", "x"], ["--home", "nohome"], ["--role", "maintainer"]):
        with pytest.raises(ReleaseError, match="triage rules"):
            triage.rules_of(wrong, tmp_path, RETRY, Recorded([]), no_execute)


def test_live_reads_read_the_tags_and_decided_pulls_only_when_an_issue_needs_them(tmp_path: Path) -> None:
    now = dt.datetime.now(UTC)
    plain = triage.issue_facts(issue(said(verdicts.verdict("implement"))), REPO)
    run = Recorded([STABLE_TAG], veto_window(now))
    rules_set = triage.rules_of(["--bot-login", BOT], tmp_path, RETRY, run, no_execute)
    _, triaged = model.derive([plain], model.GateRecord(), now, rules_set)
    assert (triaged[plain.ref].state, run.asked) == ("NEEDS_PR", [])
    postponed = triage.issue_facts(checks.NODES["postponed by the owner"], REPO)
    build = triage.issue_facts(context.BUILDS[0], REPO)
    _, triaged = model.derive([postponed, build], model.GateRecord(), now, rules_set)
    assert triaged[postponed.ref].state == "REVISIT"  # postponed before the stable tag
    assert triaged[build.ref] == model.Triaged(
        "BLOCKED",
        f"veto window of #90 until {iso(now + dt.timedelta(days=2))}",
        model.Holder(triage.STATE_ROWS["BLOCKED"].holder),
        triage.STATE_ROWS["BLOCKED"].row,
        triage.STATE_ROWS["BLOCKED"].tier,
    )
    assert sorted(run.asked) == ["decided", "tags"]  # each once, though derive read two issues
