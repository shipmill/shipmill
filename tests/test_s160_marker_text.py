"""Spec 160 part 1: the marker registry `model.MARKS` and its text codec `marker_text`"""

import ast
import datetime as dt
import itertools
import re
from pathlib import Path

import pytest

from shipmill import cli, marker_text
from shipmill.errors import ReleaseError
from shipmill.model import (
    MARKS,
    Association,
    Author,
    CommentRef,
    GoalRef,
    ItemRef,
    KeyRule,
    KeyType,
    Malformed,
    Marker,
    MarkKey,
    MarkKind,
    MarkScalar,
    MarkValue,
    Writer,
)
from shipmill.operations import Code, Refused

ROOT = Path(__file__).resolve().parents[1]
REPO = "acme/widgets"
APP = "shipmill-acme[bot]"
BOT = Author(APP, Association.NONE, bot=True)
PERSON = Author("alice", Association.OWNER)
AT = dt.datetime(2026, 12, 15, 9, 12, tzinfo=dt.UTC)
AGENT = "Written by shipmill.\n<!-- shipmill:agent -->"


def own(*lines: str) -> str:
    """A text of shipmill's own: the lines, then the agent marker under its visible line"""
    return "\n".join((*lines, AGENT))


def parsed(text: str, author: Author = BOT, app: str | None = APP) -> tuple[Marker | Malformed, ...]:
    return marker_text.parse(text, author, AT, REPO, app=app)


def first(text: str) -> Marker | Malformed:
    return parsed(text)[0]


def pair(marker: Marker) -> str:
    return "\n".join(marker_text.render(marker))


# S-160-1: the grammar


def test_s160_1_parse_reads_every_kind_into_typed_values() -> None:
    marker = first(
        own(
            "Some visible text a session wrote, never read.",
            "Decision by `@alice` on comment 3141592653: option 2, basis round.",
            "<!-- shipmill:relay by=alice question=3141592653 option=2 basis=round -->",
        )
    )
    assert isinstance(marker, Marker)
    assert marker.kind == "relay"
    assert marker.values == {
        "by": marker.values["by"],
        "question": CommentRef(3141592653),
        "option": 2,
        "basis": marker.values["basis"],
    }
    assert str(marker.values["by"]) == "alice"
    assert str(marker.values["basis"]) == "round"
    assert marker.spot is not None
    assert (marker.spot.line, marker.spot.head, marker.spot.author, marker.spot.at) == (3, False, BOT, AT)


def test_s160_1_refs_times_dates_lists_and_escapes_are_typed() -> None:
    plan = first(own("Plan for G-3, revision 2: W-1, W-2.", "<!-- shipmill:plan goal=G-3 rev=2 work=W-1,W-2 -->"))
    assert isinstance(plan, Marker)
    assert plan.values["goal"] == GoalRef.parse("G-3")
    assert tuple(map(str, plan.values["work"])) == ("W-1", "W-2")  # type: ignore[arg-type]
    held = first(own("other/repo#4 was reverted by #9.", "<!-- shipmill:reverted pull=other/repo#4 by=#9 -->"))
    assert isinstance(held, Marker)
    assert held.values == {"pull": ItemRef("other/repo", 4), "by": ItemRef(REPO, 9)}
    decided = first(
        own(
            "Decided in zone scope, open to a veto until 2026-12-16 10:00.",
            "<!-- shipmill:decided zone=scope until=2026-12-16T10:00:00Z -->",
        )
    )
    assert isinstance(decided, Marker)
    assert decided.values["until"] == dt.datetime(2026, 12, 16, 10, tzinfo=dt.UTC)
    red = first(own("Base branch release/one two is red.", "<!-- shipmill:base-red branch=release/one%20two -->"))
    assert isinstance(red, Marker)
    assert str(red.values["branch"]) == "release/one two"


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("<!-- shipmill:waits-on #12 -->", "positional token '#12'"),
        ("<!-- shipmill:head 0123456789abcdef0123456789abcdef01234567 -->", "positional token"),
        ("<!-- shipmill:review verdict=merge verdict=refuse -->", "key verdict given twice"),
        ("<!-- shipmill:findings confirmed=1 rejected=0 -->", "misses its required keys minor"),
        ("<!-- shipmill:findings confirmed=one rejected=0 minor=0 -->", "key confirmed"),
        ("<!-- shipmill:review verdict=approve -->", "key verdict"),
        ("<!-- shipmill:base-red branch=a%41b -->", "holds a character the grammar escapes"),
        ("<!-- shipmill:base-red branch=a>b -->", "holds a character the grammar escapes"),
        ("<!-- shipmill:base-red  branch=main -->", "more than one space"),
        ("<!-- shipmill:base-red branch=one two -->", "positional token 'two'"),
        ("see <!-- shipmill:waits-on item=#12 -->", "text before the marker"),
        ("<!-- shipmill:waits-on item=#12 --> and more", "text after the marker"),
        ("<!-- shipmill:waits-on item=#12", "no closing -->"),
        ("<!-- shipmill-upgrade: config-x 0.300.0 -->", "no shipmill: spelling"),
        ("<!-- shipmill:available: pre-release v1.0.0rc1 -->", "a shipmill:<kind>: spelling"),
        ("<!-- shipmill:tag=v1.0.0 -->", "is no kind"),
        ("<!-- shipmill:waits-on item=#12,#13 -->", "holds one value, got a list"),
        ("<!-- shipmill:handoff check=no -->", "key check"),
        ("<!-- shipmill:Waits item=#1 -->", "is no kind"),
        # part 3d (#2960): check's rules, incident's one_of and the narrowed and new key types
        ("<!-- shipmill:check state=after -->", "with state=after holds after"),
        ("<!-- shipmill:check state=failed who=bob -->", "holds who only with state=waiting"),
        ("<!-- shipmill:incident env=production state=failing -->", "exactly one of tag, commit"),
        ("<!-- shipmill:incident env=production tag=v1.4.0 to=v1.3.2 state=burning -->", "key state"),
        ("<!-- shipmill:pool-state open=0f3a9c2e direction=none -->", "is no digest"),
        ("<!-- shipmill:writer session=gate:2026-12-15 -->", "is no session"),
        ("<!-- shipmill:veto-handled -->", "misses its required keys zone"),
        # part 3e (#2960): item's part_of and a typed project or opportunity answer's read keys
        ("<!-- shipmill:item part_of=#12,#13 -->", "holds one value, got a list"),
        ("<!-- shipmill:read of=body edited=2026-12-15T09:12:44Z v=1 answer=quit -->", "key answer"),
        (
            "<!-- shipmill:read of=body edited=2026-12-15T09:12:44Z v=1 answer=decline goal=G-2 -->",
            "holds goal only with answer=accept",
        ),
        (
            "<!-- shipmill:read of=body edited=2026-12-15T09:12:44Z v=1 new_goal=yes -->",
            "holds new_goal only with answer=accept",
        ),
        ("<!-- shipmill:read of=body edited=2026-12-15T09:12:44Z v=1 answer=accept goal=N-2 -->", "key goal"),
        ("<!-- shipmill:read of=body edited=2026-12-15T09:12:44Z v=1 answer=stop why=a b -->", "positional token 'b'"),
    ],
)
def test_s160_1_a_line_breaking_the_grammar_is_malformed(line: str, why: str) -> None:
    found = parsed(own("Some visible line.", line))
    assert len(found) == 2  # the line and the agent marker
    broken = found[0]
    assert isinstance(broken, Malformed), broken
    assert broken.line == 2
    assert why in broken.why
    assert isinstance(found[1], Marker)


def test_s160_1_a_malformed_line_names_no_text_and_the_rest_still_reads() -> None:
    found = parsed(
        own("Waits on #12.", "<!-- shipmill:waits-on item=#12 -->", "Words.", "<!-- shipmill:waits-on #13 -->")
    )
    assert [type(f).__name__ for f in found] == ["Marker", "Malformed", "Marker"]
    assert isinstance(found[1], Malformed) and found[1].line == 4


# S-160-1 (and S-160-2 once items show reads marks, #2960): a newer shipmill's kind or key


def test_s160_1_an_unknown_kind_or_key_is_unknown_not_malformed() -> None:
    found = parsed(
        own(
            "Something newer.",
            "<!-- shipmill:newer-kind size=3 -->",
            "Waits on #12, as a newer shipmill says it.",
            "<!-- shipmill:waits-on item=#12 since=2026-12-01 -->",
        )
    )
    newer, waits = found[0], found[1]
    assert isinstance(newer, Marker) and isinstance(waits, Marker)
    assert not newer.known and newer.unknown == ("size",) and newer.values == {}
    assert newer.shown == "unknown marker kind newer-kind"
    assert waits.known and waits.unknown == ("since",)
    assert waits.values == {"item": ItemRef(REPO, 12)}
    assert waits.shown == "Waits on #12. (unknown keys: since)"


def test_s160_1_an_unknown_kind_still_needs_its_visible_line() -> None:
    broken = first(own("<!-- shipmill:newer-kind size=3 -->"))
    assert isinstance(broken, Malformed) and "no visible line" in broken.why


# S-160-3: render refuses what the registry doesn't allow, and parse takes back what it writes


def _samples(key: MarkKey) -> list[MarkScalar]:
    match key.type:
        case KeyType.REF:
            return [ItemRef(REPO, 12), ItemRef("other/repo", 4)]
        case KeyType.INT:
            return [0, 7, 123456]
        case KeyType.TIME:
            return [dt.datetime(2026, 12, 15, 9, 12, 44, tzinfo=dt.UTC), dt.datetime(2030, 1, 1, tzinfo=dt.UTC)]
        case KeyType.DATE:
            return [dt.date(2026, 12, 15)]
        case KeyType.GOAL:
            return [GoalRef.parse("G-1"), GoalRef.parse("G-23")]
        case KeyType.COMMENT:
            return [CommentRef(3141592653), CommentRef(None)]
        case KeyType.YES:
            return [True]
        case KeyType.WORD:
            return [key.read(word, REPO) for word in key.words]
        case _:
            texts = {
                KeyType.SHA: ["0123456789abcdef0123456789abcdef01234567"],
                KeyType.LOGIN: ["alice", "app-x[bot]", "Legacy--Name-", "eve_acme"],
                KeyType.SESSION: ["38b11b3f-bd68-4e7b-b7dc-8709f310f1dc", "Gate-2026-12-15"],
                KeyType.DIGEST: ["0f3a9c2e", "deadbeef"],
                KeyType.NONGOAL: ["N-2"],
                KeyType.DIRECTION: ["G-4", "N-1"],
                KeyType.WORK: ["W-1", "W-12"],
                KeyType.PATH: ["docs/specs/160-marker-grammar.md", "dir with space/a,b%c>d", "v1.0.0"],
                KeyType.NAME: ["accepted-spec", "prod.eu", "-", "v0.335.1+local"],
                KeyType.TEXT: ["ship it now", "out of budget, 100% > [the plan]", "x"],
            }[key.type]
            return [key.read(text, REPO) for text in texts]


def _value(key: MarkKey, n: int) -> MarkValue:
    samples = _samples(key)
    if key.many:
        return tuple(samples[: 1 + n % len(samples)]) if len(samples) > 1 else (samples[0],)
    return samples[n % len(samples)]


@pytest.mark.parametrize("name", sorted(MARKS))
def test_s160_3_parse_gives_back_what_render_writes(name: str) -> None:
    kind = MARKS[name]
    rounds = max([len(_samples(key)) for key in kind.keys] or [1])
    for n, subset in itertools.product(range(rounds), ("required", "all")):
        # a kind's one_of keys hold exactly one: the first of them, each round, beside the required
        values = {
            k.name: _value(k, n) for k in kind.keys if (subset == "all" or k.required) and k.name not in kind.one_of[1:]
        }
        if kind.one_of:
            first_of = kind.key(kind.one_of[0])
            assert first_of is not None
            values[first_of.name] = _value(first_of, n)
        # and its rules: a key a word needs is added, one another word alone allows is left out
        for rule in kind.rules:
            holds = str(values.get(rule.key)) == rule.word
            for needed in rule.needs if holds else ():
                key = kind.key(needed)
                assert key is not None
                values[needed] = _value(key, n)
            for alone in () if holds else rule.only:
                values.pop(alone, None)
        marker = Marker(name, values, REPO)
        text = own("Free words a session chose.", pair(marker))
        found = first(text)
        assert isinstance(found, Marker), (pair(marker), found)
        assert (found.kind, dict(found.values), found.unknown) == (name, values, ())


@pytest.mark.parametrize(
    ("kind", "values", "why"),
    [
        ("no-such-kind", {}, "no marker kind"),
        ("waits-on", {"item": "#1", "since": "2026-12-01"}, "has no key since"),
        ("review", {"verdict": "approve"}, "is one of merge, refuse"),
        ("findings", {"confirmed": -1, "rejected": 0, "minor": 0}, "0 or more"),
        ("findings", {"confirmed": 1, "rejected": 0}, "misses its required keys minor"),
        ("handoff", {"check": False}, "only as yes"),
        ("plan", {"goal": "G-1", "rev": 1, "work": ()}, "non-empty"),
        ("plan", {"goal": "G-1", "rev": 1, "work": ("W-1", "W-1")}, "twice"),
        ("plan", {"goal": "G-1", "rev": 1, "work": ("W-1", "#3")}, "is no work"),
        ("goal-overdue", {"goal": "G-1"}, "exactly one of by, release"),
        ("goal-overdue", {"goal": "G-1", "by": "2026-12-31", "release": True}, "exactly one of by, release"),
        ("pool-run", {"at": dt.datetime(2026, 12, 15, 9, 12, 1, 5, tzinfo=dt.UTC)}, "to the second"),
        ("pool-run", {"at": dt.datetime(2026, 12, 15, 9, 12)}, "in UTC"),
        ("base-red", {"branch": "two\nlines"}, "is no path"),
        ("writer", {"session": "has space"}, "is no session"),
        ("tag", {"name": "a\xa0b"}, "is no path"),
        ("tag", {"name": "a\x85b"}, "is no path"),
        ("tag", {"name": "a\u2028b"}, "is no path"),
        ("tag", {"name": "a\u2029b"}, "is no path"),
        ("tag", {"name": "a\tb"}, "is no path"),
        ("tag", {"name": "x <!-- shipmill:agent -->y"}, "is no path"),
        ("base-red", {"branch": "<!--"}, "is no path"),
        ("check", {"state": "after"}, "with state=after holds after"),
        ("check", {"state": "failed", "who": "bob"}, "holds who only with state=waiting"),
        ("check", {"state": "after", "after": "2026-12-16T00:00:00Z", "who": "bob"}, "only with state=waiting"),
        ("incident", {"env": "production", "state": "failing"}, "exactly one of tag, commit"),
        (
            "incident",
            {"env": "production", "tag": "v1.4.0", "commit": "0" * 40, "state": "failing"},
            "exactly one of tag, commit",
        ),
        ("incident", {"env": "production", "tag": "v1.4.0", "state": "burning"}, "is one of failing"),
        ("incident", {"env": "production", "tag": "v1.4.0", "state": "failing", "cause": "drift"}, "is one of"),
        ("incident", {"env": "production", "commit": "0" * 40, "to_commit": "v1.3.2", "state": "failing"}, "no sha"),
        ("pool-state", {"open": "0F3A9C2E"}, "is no digest"),
        ("pool-state", {"open": "0f3a9c2", "direction": "0f3a9c2e"}, "is no digest"),
        ("writer", {"session": "gate:2026-12-15"}, "is no session"),
        ("writer", {"session": "a" * 65}, "is no session"),
        ("permission", {"key": "issues", "access": "admin"}, "is one of read, write"),
        ("rule-proposal", {"pulls": (1,), "place": "docs"}, "is one of lint, type, import, test, prose"),
        ("veto-handled", {}, "misses its required keys zone"),
        ("project-stopped", {}, "misses its required keys reason"),
        ("available", {"lane": "stable", "tag": "v1.0.0"}, "no marker kind"),
        ("item", {"part_of": "twelve"}, "is no owner/name#N reference"),
        ("item", {"part_of": "G-3"}, "is no owner/name#N reference"),  # S-161-27: no goal in a ref key
        ("item", {"part_of": "acme/app G-3"}, "is no owner/name#N reference"),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "quit"},
            "is one of accept, decline, hold, edit, propose, continue, stop",
        ),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "stop", "goal": "G-2"},
            "holds goal only with answer=accept",
        ),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "decline", "new_goal": True},
            "holds new_goal only with answer=accept",
        ),
        ("read", {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "accept", "goal": "N-1"}, "goal"),
    ],
)
def test_s160_3_render_refuses_what_the_registry_does_not_allow(kind: str, values: dict[str, object], why: str) -> None:
    with pytest.raises(ReleaseError, match=why):
        marker_text.render(Marker.of(kind, REPO, **values))


@pytest.mark.parametrize(
    ("values", "visible"),
    [
        ({"state": "after", "after": "2026-12-16T00:00:00Z"}, "Check after 2026-12-16 00:00."),
        ({"state": "waiting", "who": "bob"}, "Check waiting on `@bob`."),
        ({"state": "waiting"}, "Check waiting."),
        ({"state": "failed"}, "Check failed."),
    ],
)
def test_s160_3_a_kinds_rules_let_each_word_take_its_keys(values: dict[str, object], visible: str) -> None:
    marker = Marker.of("check", REPO, **values)
    shown, line = marker_text.render(marker)
    assert shown == visible
    found = first(own(shown, line))
    assert isinstance(found, Marker) and dict(found.values) == dict(marker.values)


def test_s160_3_a_kinds_rule_names_a_word_of_its_word_keys_and_optional_keys() -> None:
    state = MarkKey("state", KeyType.WORD, True, words=("after", "failed"))
    after = MarkKey("after", KeyType.TIME)
    for rule, why in (
        (KeyRule("state", "late", needs=("after",)), "no word of its word keys"),
        (KeyRule("after", "after", needs=("state",)), "no word of its word keys"),
        (KeyRule("state", "after", needs=("state",)), "not optional in it"),
        (KeyRule("state", "after", only=("who",)), "not optional in it"),
    ):
        with pytest.raises(ReleaseError, match=why):
            MarkKind("probe", (state, after), (Writer.SESSION,), "A probe", "Probe {state}[ {after}].", rules=(rule,))
    with pytest.raises(ReleaseError, match="needs or allows a key"):
        KeyRule("state", "after")


def test_s160_3_the_new_key_types_read_back() -> None:
    state = first(
        own(
            "Pool state: open 0f3a9c2e.",
            "<!-- shipmill:pool-state open=0f3a9c2e -->",
            "Written by session Gate-38b11b3f.",
            "<!-- shipmill:writer session=Gate-38b11b3f -->",
        )
    )
    assert isinstance(state, Marker) and str(state.values["open"]) == "0f3a9c2e" and "direction" not in state.values
    rolled = Marker.of("incident", REPO, env="production", commit="1" * 40, to_commit="0" * 40, state="rolled-back")
    shown, line = marker_text.render(rolled)
    assert shown == f"Incident in production at {'1' * 40}, to {'0' * 40}, state rolled-back."
    found = first(own(shown, line))
    assert isinstance(found, Marker) and dict(found.values) == dict(rolled.values)


@pytest.mark.parametrize(
    ("kind", "values", "visible"),
    [
        ("item", {"part_of": "#12"}, "Filed by shipmill; part of #12."),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "stop", "why": "out of budget"},
            "plan answer stop; why: out of budget",
        ),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "continue"},
            "plan answer continue",
        ),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "accept", "goal": "G-2"},
            "plan answer accept; under G-2",
        ),
        (
            "read",
            {"of": "body", "edited": "2026-12-15T09:12:44Z", "v": 1, "answer": "accept", "new_goal": True},
            "plan answer accept; under a new goal",
        ),
        (
            "read",
            {
                "of": "body",
                "edited": "2026-12-15T09:12:44Z",
                "v": 1,
                "answer": "decline",
                "why": "not ours; see N-1",
                "reason": "N-1",
            },
            "why: not ours; see N-1",
        ),
    ],
)
def test_s160_3_part_3es_keys_read_back(kind: str, values: dict[str, object], visible: str) -> None:
    # part 3e (#2960): shipmill's own `Part of #N`, and a project's or opportunity's typed answer
    marker = Marker.of(kind, REPO, **values)
    shown, line = marker_text.render(marker)
    assert visible in shown
    found = first(own(shown, line))
    assert isinstance(found, Marker) and dict(found.values) == dict(marker.values)


def test_s160_3_render_refuses_a_parsed_marker_of_unknown_keys() -> None:
    newer = first(own("Waits on #12.", "<!-- shipmill:waits-on item=#12 since=2026-12-01 -->"))
    assert isinstance(newer, Marker)
    with pytest.raises(ReleaseError, match="has no keys since"):
        marker_text.render(newer)


def test_s160_3_a_marker_is_always_spelled_alike() -> None:
    marker = Marker.of("incident", REPO, state="failing", tag="v1.4.0", env="production")
    assert marker_text.render(marker) == (
        "Incident in production at v1.4.0, state failing.",
        "<!-- shipmill:incident env=production tag=v1.4.0 state=failing -->",
    )


# S-160-4: the registry holds section 2's table and only grows

# Section 2's table, as the build first wrote it: kind -> key -> (type, required, list, words).
# Never edit an entry: a key keeps its meaning forever, so a new meaning is a new key or kind.
# The one exception is the keys before the first writer (spec 160 section 2): part 3 amended
# `needs-decision`, `decided`, `relay`, `decision-note`, `verdict`, `item`, the plan kinds,
# part 3d's kinds and part 3e's `item part_of` and `read` answer keys in place (#2973, #2960)
# before any release wrote them, and retired `available`, which no writer has written since D-69
TABLE: dict[str, dict[str, tuple[str, bool, bool, str]]] = {
    "agent": {},
    "needs-decision": {
        "zone": ("name", False, False, ""),
        "to": ("login", True, False, ""),
        "head": ("sha", False, False, ""),
        "recheck": ("direction", False, False, ""),
        "asks": ("word", False, False, "approve"),
        "spec": ("path", False, False, ""),
        "answer": ("word", False, False, "recommended other"),
    },
    "relay-refused": {"reason": ("word", True, False, "format zone")},
    "decided": {
        "zone": ("name", True, False, ""),
        "until": ("time", True, False, ""),
        "head": ("sha", False, False, ""),
    },
    "withdrawn": {"question": ("comment", False, False, "")},
    "answers": {"question": ("comment", True, False, "")},
    "relay": {
        "by": ("login", True, False, ""),
        "question": ("comment", False, False, ""),
        "option": ("int", False, False, ""),
        "own": ("yes", False, False, ""),
        "veto": ("yes", False, False, ""),
        "basis": ("word", False, False, "item round standing"),
        "refused": ("word", False, False, "format zone"),
        "answer": ("word", False, False, "accept decline hold edit continue stop"),
        "works": ("work", False, True, ""),
        "except": ("work", False, True, ""),
        "until": ("date", False, False, ""),
        "item": ("ref", False, False, ""),
        "release": ("yes", False, False, ""),
        "reason": ("text", False, False, ""),
        "goal": ("goal", False, False, ""),
        "new_goal": ("yes", False, False, ""),
    },
    "decision-note": {
        "by": ("login", True, False, ""),
        "choice": ("text", True, False, ""),
        "until": ("text", False, False, ""),
    },
    "handoff": {
        "check": ("yes", False, False, ""),
        "step": ("text", False, False, ""),
        "waits": ("ref", False, True, ""),
    },
    "status": {},
    "still-waits": {},
    "verified": {},
    "close-confirmed": {},
    "reverted": {"pull": ("ref", True, False, ""), "by": ("ref", True, False, "")},
    "check": {
        "state": ("word", True, False, "failed waiting after"),
        "after": ("time", False, False, ""),
        "who": ("login", False, False, ""),
    },
    "veto-handled": {"zone": ("name", True, False, "")},
    "waits-on": {"item": ("ref", True, False, ""), "turn": ("yes", False, False, "")},
    "review": {"verdict": ("word", True, False, "merge refuse")},
    "findings": {
        "confirmed": ("int", True, False, ""),
        "rejected": ("int", True, False, ""),
        "minor": ("int", True, False, ""),
    },
    "writer": {"session": ("session", True, False, "")},
    "base-red": {"branch": ("path", True, False, "")},
    "propose": {"lane": ("name", False, False, ""), "deploy": ("name", False, False, "")},
    "tag": {"name": ("path", True, False, "")},
    "incident": {
        "env": ("name", True, False, ""),
        "tag": ("path", False, False, ""),
        "commit": ("sha", False, False, ""),
        "to": ("path", False, False, ""),
        "state": ("word", True, False, "failing proposed rolled-back stopped healthy"),
        "cause": ("word", False, False, "health compare"),
        "to_commit": ("sha", False, False, ""),
    },
    "project-stopped": {"reason": ("text", True, False, "")},
    "intake-held": {},
    "plan": {"goal": ("goal", True, False, ""), "rev": ("int", True, False, ""), "work": ("work", True, True, "")},
    "plan-item": {"plan": ("ref", True, False, ""), "work": ("work", True, False, "")},
    "plan-revised": {"rev": ("int", True, False, "")},
    "plan-replaced": {"by": ("ref", True, False, "")},
    "plan-recheck": {},
    "plan-outcome": {"goal_check": ("word", False, False, "holds fails unknown")},
    "goal-overdue": {
        "goal": ("goal", True, False, ""),
        "by": ("date", False, False, ""),
        "release": ("yes", False, False, ""),
    },
    "rule-proposal": {"pulls": ("int", True, True, ""), "place": ("word", True, False, "lint type import test prose")},
    "pool-review": {},
    "pool-run": {"at": ("time", True, False, "")},
    "pool-state": {"open": ("digest", True, False, ""), "direction": ("digest", False, False, "")},
    "upgrade": {"id": ("name", True, False, ""), "version": ("path", True, False, "")},
    "direction": {},
    "permission": {"key": ("name", True, False, ""), "access": ("word", True, False, "read write")},
    "verdict": {
        "word": (
            "word",
            True,
            False,
            "implement opportunity feature clarify needs-decision plan postponed wont-fix duplicate upstream",
        ),
        "serves": ("goal", False, True, ""),
        "lead": ("goal", False, True, ""),
        "plan": ("yes", False, False, ""),
        "hits": ("nongoal", False, False, ""),
        "grouped": ("ref", False, True, ""),
        "revisit": ("path", False, True, ""),
        "kept": ("text", False, False, ""),
    },
    "item": {
        "builds": ("path", False, False, ""),
        "spec_for": ("ref", False, False, ""),
        "serves": ("goal", False, True, ""),
        "evidence": ("ref", False, True, ""),
        "check": ("yes", False, False, ""),
        "repairs": ("path", False, False, ""),
        "part_of": ("ref", False, False, ""),
        "depends": ("ref", False, True, ""),
    },
    # section 3's reading, and part 3e's keys for a typed project or opportunity answer (#2960)
    "readings": {},
    "read": {
        "of": ("comment", True, False, ""),
        "edited": ("time", True, False, ""),
        "v": ("int", True, False, ""),
        "holds": ("ref", False, True, ""),
        "until": ("date", False, False, ""),
        "release": ("yes", False, False, ""),
        "veto": ("yes", False, False, ""),
        "done": ("yes", False, False, ""),
        "question": ("comment", False, False, ""),
        "option": ("int", False, False, ""),
        "own": ("yes", False, False, ""),
        "answer": ("word", False, False, "accept decline hold edit propose continue stop"),
        "works": ("work", False, True, ""),
        "except": ("work", False, True, ""),
        "reason": ("nongoal", False, False, ""),
        "item": ("ref", False, False, ""),
        "answer_by": ("date", False, False, ""),
        "depends": ("ref", False, True, ""),
        "part_of": ("ref", False, False, ""),
        "check": ("yes", False, False, ""),
        "serves": ("goal", False, True, ""),
        "spec_for": ("ref", False, False, ""),
        "repairs": ("path", False, False, ""),
        "goal": ("goal", False, False, ""),
        "new_goal": ("yes", False, False, ""),
        "why": ("text", False, False, ""),
    },
}


def test_s160_4_every_kind_and_key_of_the_table_is_in_the_registry_unchanged() -> None:
    for name, keys in TABLE.items():
        assert name in MARKS, f"kind {name} left the registry"
        kind = MARKS[name]
        for key_name, (type_, required, many, words) in keys.items():
            key = kind.key(key_name)
            assert key is not None, f"{name}.{key_name} left the registry"
            assert (key.type.value, key.required, key.many, " ".join(key.words)) == (type_, required, many, words), (
                f"{name}.{key_name} changed: a key keeps its meaning forever"
            )


def test_s160_4_the_registry_only_grows() -> None:
    for name, kind in MARKS.items():
        added = [k for k in kind.keys if k.name not in TABLE.get(name, {})]
        if name in TABLE:
            assert not [k.name for k in added if k.required], f"{name} gained a required key"


# S-160-6: a person's text holds no marker


def test_s160_6_a_grammar_line_in_a_person_comment_is_no_marker() -> None:
    line = "Waits on #12.\n<!-- shipmill:waits-on item=#12 -->"
    assert parsed(line, author=PERSON) == ()  # no agent marker: a person's prose
    assert parsed(own(line), author=PERSON) == ()  # the agent marker, but the App is set and another wrote it
    assert parsed(own(line), app=APP.upper()) == parsed(own(line))  # a login is one in any case
    found = parsed(own(line), author=PERSON, app=None)  # no App: the agent marker alone tells (D-62)
    assert [m.kind for m in found if isinstance(m, Marker)] == ["waits-on", "agent"]


def test_s160_6_the_agent_marker_must_stand_on_its_own_line() -> None:
    text = "Waits on #12.\n<!-- shipmill:waits-on item=#12 -->\nquoting `<!-- shipmill:agent -->`"
    assert parsed(text) == ()
    assert marker_text.opening(text, REPO) == ()


def test_s160_6_opening_reads_the_pairs_that_open_a_text_as_parse_does_with_no_spot() -> None:
    text = own(
        "",
        "Waits on #13.",
        "<!-- shipmill:waits-on item=#12 -->",
        "Waits on #12.",
        "<!-- shipmill:waits-on item=#12 -->",
        "Prose under the pairs.",
        "Waits on #14.",
        "<!-- shipmill:waits-on item=#14 -->",
    )
    found = marker_text.opening(text, REPO)
    full = parsed(text)
    assert len(found) == 2 and len(full) == 4  # the pair past the prose is not an opening pair
    assert isinstance(found[0], Malformed) and found[0] == full[0]  # the same grammar, the same refusal
    mark, read = found[1], full[1]
    assert isinstance(mark, Marker) and isinstance(read, Marker)
    assert mark.spot is None and read.spot is not None
    assert (mark.kind, dict(mark.values), mark.repo) == (read.kind, dict(read.values), read.repo)


def test_s160_6_opening_leaves_out_a_pair_a_text_quotes() -> None:
    pair = "Waits on #12.\n<!-- shipmill:waits-on item=#12 -->"
    assert marker_text.opening(own("The fixture reads:", "", "```", pair, "```"), REPO) == ()
    assert marker_text.opening(own("```", pair, "```"), REPO) == ()  # a fence opens it, not the pair


def test_s160_6_opening_checks_no_author_but_needs_the_agent_marker() -> None:
    line = "Waits on #12.\n<!-- shipmill:waits-on item=#12 -->"
    assert marker_text.opening(line, REPO) == ()  # no agent marker: a person's prose
    assert parsed(own(line), author=PERSON) == ()  # parse checks the App wrote it ...
    kinds = [m.kind for m in marker_text.opening(own(line), REPO) if isinstance(m, Marker)]
    assert kinds == ["waits-on", "agent"]  # ... opening leaves that to its caller


# S-160-8: the visible line


def test_s160_8_render_puts_the_visible_line_above_the_marker() -> None:
    visible, line = marker_text.render(Marker.of("waits-on", REPO, item="#12"))
    assert (visible, line) == ("Waits on #12.", "<!-- shipmill:waits-on item=#12 -->")
    visible, line = marker_text.render(Marker.of("relay", REPO, by="alice", question="body", own=True))
    assert visible == "Decision by `@alice` on the body: their own answer."
    assert line == "<!-- shipmill:relay by=alice question=body own=yes -->"


def test_s160_8_a_marker_whose_visible_line_differs_is_malformed() -> None:
    found = parsed(own("Waits on #13.", "<!-- shipmill:waits-on item=#12 -->"))
    assert isinstance(found[0], Malformed)
    assert "Waits on #13." in found[0].why and "Waits on #12." in found[0].why
    assert [m for m in found if isinstance(m, Marker) and m.kind == "waits-on"] == []


def test_s160_8_a_marker_with_no_visible_line_is_malformed() -> None:
    for text in (
        "<!-- shipmill:waits-on item=#12 -->\n" + AGENT,
        own("Waits on #12.", "", "<!-- shipmill:waits-on item=#12 -->"),
        own("<!-- shipmill:status -->"),
    ):
        broken = parsed(text)[0]
        assert isinstance(broken, Malformed) and "no visible line" in broken.why, text


def test_s160_8_a_pair_that_opens_the_text_is_its_head() -> None:
    found = parsed(
        own("", "Status.", "<!-- shipmill:status -->", "Waits on #12.", "<!-- shipmill:waits-on item=#12 -->")
    )
    heads = [(m.kind, m.spot.head) for m in found if isinstance(m, Marker) and m.spot is not None]
    assert heads == [("status", True), ("waits-on", False), ("agent", False)]


# S-160-9: the registry declares everything, the codec nothing, and the Foundation lists it


def test_s160_9_every_kind_declares_keys_writers_meaning_and_template() -> None:
    for kind in MARKS.values():
        assert kind.writers and kind.meaning and kind.template
        assert all(isinstance(key, MarkKey) for key in kind.keys)


def test_s160_9_the_codec_holds_no_kind_key_or_template() -> None:
    source = (ROOT / "src/shipmill/marker_text.py").read_text(encoding="utf-8")
    names = set(MARKS) | {key.name for kind in MARKS.values() for key in kind.keys}
    words = {word for kind in MARKS.values() for key in kind.keys for word in key.words}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert node.value not in names | words, f"marker_text.py names {node.value!r}, a registry entry"
            assert not any(len(t) > 8 and t in node.value for t in (k.template for k in MARKS.values()))


def markers_list() -> str:
    """The Foundation's Markers table, rendered from model.MARKS"""
    rows = ["| Kind | Keys | Writers | Meaning |", "|---|---|---|---|"]
    for kind in MARKS.values():
        # a word list's `|` is escaped, or GitHub's table splits the cell on it inside the code span
        keys = " ".join(f"`{key.spelled.replace('|', chr(92) + '|')}`" for key in kind.keys) or "none"
        writers = ", ".join(writer.value for writer in kind.writers)
        rows.append(f"| `{kind.name}` | {keys} | {writers} | {kind.meaning} |")
    return "\n".join(rows)


def test_s160_9_the_foundation_lists_exactly_the_registry() -> None:
    doc = (ROOT / "docs/foundation.md").read_text(encoding="utf-8")
    section = doc.split("\n## Markers\n", 1)[1].split("\n## ", 1)[0]
    table = "\n".join(line for line in section.splitlines() if line.startswith("|"))
    assert table == markers_list(), "docs/foundation.md's Markers list differs from model.MARKS:\n" + markers_list()


def test_s160_9_each_row_of_the_foundations_markers_list_has_its_four_cells() -> None:
    doc = (ROOT / "docs/foundation.md").read_text(encoding="utf-8")
    section = doc.split("\n## Markers\n", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("|")]
    assert rows
    for row in rows:
        cells = re.split(r"(?<!\\)\|", row.strip())[1:-1]  # GFM splits on every unescaped |
        assert len(cells) == 4, f"a Markers row splits into {len(cells)} cells: {row}"


# S-160-9 (part 3d, #2960): the kinds a session writes from the skills' templates are the session's,
# so `shipmill marker render` prints their pairs; the kinds an operation alone writes stay refused


@pytest.mark.parametrize(
    "argv",
    [
        ["still-waits"],
        ["verified"],
        ["close-confirmed"],
        ["handoff", "check=yes", "step=run the migration", "waits=#12,#13"],
        ["check", "state=waiting", "who=bob"],
        ["veto-handled", "zone=security"],
        ["base-red", "branch=main"],
        ["rule-proposal", "pulls=41,57", "place=lint"],
        ["direction"],
        ["project-stopped", "reason=out of budget"],
        ["intake-held"],
    ],
)
def test_s160_9_marker_render_prints_the_kinds_a_session_writes(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["marker", "render", *argv, "-R", REPO]) == 0
    visible, line = capsys.readouterr().out.splitlines()
    found = first(own(visible, line))
    assert isinstance(found, Marker) and found.kind == argv[0]


@pytest.mark.parametrize(
    "argv",
    [
        ["upgrade", "id=config-x", "version=0.300.0"],
        ["status"],
        ["waits-on", "item=#12"],
        ["incident", "env=production", "tag=v1.4.0", "state=failing"],
        ["pool-state", "open=0f3a9c2e"],
    ],
)
def test_s160_9_marker_render_refuses_the_kinds_an_operation_alone_writes(argv: list[str]) -> None:
    with pytest.raises(Refused) as refused:
        cli.main(["marker", "render", *argv, "-R", REPO])
    assert refused.value.refusals[0].code is Code.BAD_ARGUMENTS
    assert "never by a session" in refused.value.refusals[0].message
