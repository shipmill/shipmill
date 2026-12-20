"""Spec 160 part 2: a person's prose is read once and its reading recorded (S-160-10 to S-160-12,
S-160-14 to S-160-17). The rule is the model's and still dormant: the third pull request wires
it into the triage read, the gate and pr_gate.py (S-160-13)."""

import datetime as dt
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import pytest

from shipmill import UVX, cli, marker_text, operations, readings
from shipmill.asking import Verdict, VerdictRequest, verdict_body
from shipmill.errors import ReleaseError
from shipmill.model import (
    MARKER_MALFORMED,
    MARKS,
    READ_KIND,
    READ_VERSION,
    UNREAD,
    Association,
    Author,
    Change,
    Commented,
    CommentEdited,
    CommentRef,
    Holder,
    ItemRef,
    Known,
    Marker,
    TextFacts,
    Unread,
    bound,
    handed,
    prose_rule,
    read_marks,
)
from shipmill.operations import Code, Refused

from . import writes as wt

ROOT = Path(__file__).resolve().parents[1]
REPO = "o/r"
APP = "shipmill-app[bot]"
UTC = dt.UTC
T0 = dt.datetime(2026, 12, 15, 9, 12, 44, tzinfo=UTC)
MAINTAINER = Author("alice", Association.OWNER)
OUTSIDER = Author("eve", Association.NONE)
OTHER_BOT = Author("dependabot[bot]", Association.NONE, bot=True)
APP_AUTHOR = Author(APP, Association.NONE, bot=True)


def stamp(at: dt.datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def agent_pair() -> str:
    return "\n".join(marker_text.render(Marker.of("agent", REPO)))


class Hub:
    """A fake item: its texts, the App's writes applied to them"""

    def __init__(
        self, texts: Iterable[readings.Text], app: str | None = APP, viewer: str = APP, people: tuple[str, ...] = ()
    ) -> None:
        self.items = list(texts)
        self._app = app
        self._viewer = viewer
        self.people = people
        self.writes: list[tuple[str, int, str]] = []
        self._next = 9000

    @property
    def repo(self) -> str:
        return REPO

    def viewer(self) -> str:
        return self._viewer

    def app(self) -> str | None:
        return self._app

    def texts(self, number: int) -> Sequence[readings.Text]:
        return tuple(self.items)

    def assignees(self, number: int) -> tuple[str, ...]:
        return self.people

    def create(self, number: int, body: str) -> Commented:
        self._next += 1
        self.writes.append(("create", self._next, body))
        author = APP_AUTHOR if self._app else Author(self._viewer, Association.OWNER)
        self.items.append(readings.Text(CommentRef(self._next), author, T0 + dt.timedelta(hours=1), None, body))
        return wt.posted(f"https://github.com/{REPO}/issues/{number}#issuecomment-{self._next}", body, author)

    def edit(self, number: int, comment: int, body: str) -> CommentEdited:
        self.writes.append(("edit", comment, body))
        self.items = [
            readings.Text(t.of, t.author, t.at, T0 + dt.timedelta(hours=2), body) if t.of.id == comment else t
            for t in self.items
        ]
        return wt.edited(f"https://github.com/{REPO}/issues/{number}#issuecomment-{comment}", body)


def text(
    of: int | None, author: Author = MAINTAINER, body: str = "prose", edited: dt.datetime | None = None
) -> readings.Text:
    return readings.Text(CommentRef(of), author, T0, edited, body)


def record(hub: Hub, of: str, edited: dt.datetime, *keys: str, dry_run: bool = False) -> operations.Done:
    return readings.record(readings.RecordRequest(1, of, stamp(edited), keys, dry_run), hub, lambda _line: None)


def facts_of(hub: Hub) -> tuple[TextFacts, ...]:
    app = hub.app()
    return readings.facts(hub.texts(1), REPO, app, None if app is not None else hub.viewer())


def read_lines(body: str) -> list[str]:
    return [line for line in body.splitlines() if line.startswith("<!-- shipmill:read ")]


# S-160-10: one read pair in the item's one readings comment, by the App


def test_s160_10_record_writes_one_read_pair_and_its_visible_line_into_the_readings_comment() -> None:
    hub = Hub([text(None), text(101, body="waits on #12 until the next release")])
    done = record(hub, "101", T0, "holds=#12", "release=yes")
    assert [w[0] for w in hub.writes] == ["create"]
    body = hub.writes[0][2]
    lines = body.splitlines()
    assert lines[:2] == list(marker_text.render(Marker.of("readings", REPO)))
    assert read_lines(body) == [
        f"<!-- shipmill:read of=101 edited={stamp(T0)} v={READ_VERSION} holds=#12 release=yes -->"
    ]
    pair = lines.index(read_lines(body)[0])
    assert (
        lines[pair - 1]
        == "Read as (comment 101, edited 2026-12-15 09:12, readings v1): holds on #12; until the next stable release."
    )
    assert body.rstrip("\n").endswith(agent_pair())
    assert done.touched == (ItemRef(REPO, 1),) and not done.dry_run
    parsed = marker_text.parse(body, APP_AUTHOR, T0, REPO, app=APP)
    assert [m.kind for m in parsed if isinstance(m, Marker)] == ["readings", "read", "agent"]


def test_s160_10_record_replaces_the_line_of_the_same_text_and_keeps_the_others() -> None:
    hub = Hub([text(None), text(101), text(102)])
    record(hub, "101", T0, "veto=yes")
    record(hub, "102", T0, "done=yes")
    record(hub, "101", T0)
    assert [w[0] for w in hub.writes] == ["create", "edit", "edit"]
    body = hub.writes[-1][2]
    assert read_lines(body) == [
        f"<!-- shipmill:read of=102 edited={stamp(T0)} v=1 done=yes -->",
        f"<!-- shipmill:read of=101 edited={stamp(T0)} v=1 -->",
    ]
    assert "nothing shipmill acts on." in body


def test_s160_10_record_drops_the_lines_of_texts_that_are_gone() -> None:
    hub = Hub([text(None), text(101), text(102)])
    record(hub, "101", T0, "veto=yes")
    record(hub, "102", T0)
    hub.items = [t for t in hub.items if t.of.id != 101]  # its author deleted it
    done = record(hub, "body", T0, "check=yes")
    body = hub.writes[-1][2]
    assert [re.search(r"of=(\S+)", line)[1] for line in read_lines(body)] == ["102", "body"]  # type: ignore[index]
    assert dict(done.extra)["dropped"] == 1


@pytest.mark.parametrize(
    "keys",
    [
        ("colour=red",),  # no key the registry allows for read
        ("holds=12",),  # a value its type refuses
        ("v=2",),  # written by the command alone
        ("veto=yes", "veto=yes"),
        ("veto",),
        ("answer=maybe",),
    ],
)
def test_s160_10_record_refuses_a_key_the_registry_does_not_allow_for_read(keys: tuple[str, ...]) -> None:
    hub = Hub([text(None), text(101)])
    with pytest.raises(Refused) as refused:
        record(hub, "101", T0, *keys)
    assert refused.value.refusals[0].code is Code.BAD_ARGUMENTS
    assert refused.value.refusals[0].source == "S-160-10"
    assert hub.writes == []


def test_s160_10_record_refuses_a_text_that_is_not_there_or_is_shipmills_own_or_was_edited_since() -> None:
    own = "Status.\n" + "\n".join(marker_text.render(Marker.of("status", REPO))) + "\n" + agent_pair()
    hub = Hub([text(None), text(101, edited=T0 + dt.timedelta(minutes=5)), text(102, APP_AUTHOR, own)])
    for of, edited, code in (
        ("999", T0, Code.BAD_ARGUMENTS),
        ("102", T0, Code.BAD_ARGUMENTS),
        ("101", T0, Code.TEXT_EDITED),
    ):
        with pytest.raises(Refused) as refused:
            record(hub, of, edited)
        assert refused.value.refusals[0].code is code
    assert hub.writes == []
    record(hub, "101", T0 + dt.timedelta(minutes=5))  # its lastEditedAt binds it
    assert len(hub.writes) == 1


def test_s160_10_a_dry_run_prints_the_comment_and_writes_nothing() -> None:
    hub = Hub([text(None), text(101)])
    done = record(hub, "101", T0, "holds=#3,#4", dry_run=True)
    assert hub.writes == [] and done.touched == () and done.dry_run
    assert read_lines(done.lines[0]) == [f"<!-- shipmill:read of=101 edited={stamp(T0)} v=1 holds=#3,#4 -->"]


def test_s160_10_a_readings_list_past_a_comment_continues_in_the_next() -> None:
    marks = [Marker.of(READ_KIND, REPO, of=str(n), edited=stamp(T0), v=1) for n in range(1, 40)]
    bodies = readings.bodies(marks, REPO, limit=2000)
    assert len(bodies) > 1 and all(len(body) <= 2000 for body in bodies)
    found = [
        m for body in bodies for m in marker_text.parse(body, APP_AUTHOR, T0, REPO, app=APP) if isinstance(m, Marker)
    ]
    assert [m.values["of"] for m in found if m.kind == READ_KIND] == [CommentRef(n) for n in range(1, 40)]


class Source:
    def __init__(self) -> None:
        self.forgotten: list[ItemRef] = []

    def read(
        self, refs: Sequence[ItemRef], *, max_age: dt.timedelta, list_age: dt.timedelta | None = None
    ) -> Mapping[ItemRef, Known | Unread]:
        return {}

    def listed_at(self, repo: str) -> dt.datetime | None:
        return None

    def forget(self, refs: Iterable[ItemRef]) -> None:
        self.forgotten.extend(refs)

    def apply(self, changes: Sequence[Change]) -> frozenset[ItemRef]:
        return frozenset()


def test_s160_10_record_settles_the_items_cache_row_through_the_shared_path() -> None:
    hub = Hub([text(None), text(101)])
    source = Source()
    operations.settle(record(hub, "101", T0), source)
    assert source.forgotten == [ItemRef(REPO, 1)]
    assert "readings record" in cli.OPERATIONS


# S-160-11: an owed text with no bound reading holds the item UNREAD, by the agent


def test_s160_11_a_trusted_persons_text_with_no_reading_makes_the_item_unread() -> None:
    hub = Hub([text(None, OUTSIDER), text(101), text(102, Author("bob", Association.MEMBER))])
    reading = prose_rule(facts_of(hub), None)
    assert reading is not None
    assert (reading.state, reading.held_by) == (UNREAD, Holder.AGENT)
    assert reading.note == "unread: @alice's comment 101 of 2026-12-15; @bob's comment 102 of 2026-12-15"


def test_s160_11_a_reading_of_another_edited_time_leaves_the_text_unread() -> None:
    hub = Hub([text(None, OUTSIDER), text(101)])
    record(hub, "101", T0)
    assert prose_rule(facts_of(hub), None) is None
    hub.items = [
        readings.Text(t.of, t.author, t.at, T0 + dt.timedelta(days=1), t.body) if t.of.id == 101 else t
        for t in hub.items
    ]
    reading = prose_rule(facts_of(hub), None)
    assert reading is not None and reading.state == UNREAD
    assert reading.note == "unread: @alice's comment 101 of 2026-12-16"


def test_s160_11_an_outsiders_another_bots_and_shipmills_own_texts_are_owed_nothing() -> None:
    own = "Status.\n" + "\n".join(marker_text.render(Marker.of("status", REPO))) + "\n" + agent_pair()
    hub = Hub([text(None, OUTSIDER), text(101, OTHER_BOT), text(102, APP_AUTHOR, own), text(103, OUTSIDER)])
    assert prose_rule(facts_of(hub), None) is None


def test_s160_11_the_bot_login_without_the_agent_marker_is_the_maintainers_own_account() -> None:
    person = Author("roman", Association.NONE)
    hub = Hub([text(None, OUTSIDER), text(101, person)], app=None, viewer="roman")
    reading = prose_rule(facts_of(hub), "roman")
    assert reading is not None and reading.note == "unread: @roman's comment 101 of 2026-12-15"
    assert prose_rule(facts_of(hub), None) is None  # with no --bot-login, a NONE association is an outsider's


def test_s160_11_a_readings_comment_by_another_author_where_the_app_is_set_binds_nothing() -> None:
    forged = Hub([text(None, OUTSIDER), text(101)], app=None, viewer="mallory")
    record(forged, "101", T0)  # written as a person, not the App
    hub = Hub(forged.items)
    reading = prose_rule(facts_of(hub), None)
    assert reading is not None and reading.state == UNREAD


def test_s160_11_an_outsiders_readings_comment_where_no_app_is_set_binds_nothing() -> None:
    forged = "\n".join(marker_text.render(Marker.of(READ_KIND, REPO, of="101", edited=stamp(T0), v=READ_VERSION)))
    body = "\n".join([*marker_text.render(Marker.of("readings", REPO)), forged, agent_pair()]) + "\n"
    hub = Hub([text(None, OUTSIDER), text(101), text(500, OUTSIDER, body)], app=None, viewer="roman")
    reading = prose_rule(facts_of(hub), "roman")
    assert reading is not None and reading.note == "unread: @alice's comment 101 of 2026-12-15"
    record(hub, "101", T0)
    assert [w[:2] for w in hub.writes] == [("create", 9001)]  # the outsider's comment 500 is never edited


def test_s160_11_an_outsiders_malformed_marker_where_no_app_is_set_is_a_persons_text() -> None:
    body = "<!-- shipmill:read  of=101 -->\n" + agent_pair()
    hub = Hub([text(None, OUTSIDER), text(500, OUTSIDER, body)], app=None, viewer="roman")
    assert prose_rule(facts_of(hub), "roman") is None


def test_s160_11_a_trusted_authors_readings_comment_where_no_app_is_set_binds() -> None:
    hub = Hub([text(None, OUTSIDER), text(101)], app=None, viewer="roman")
    record(hub, "101", T0)
    shared = Hub(hub.items, app=None, viewer="alice")
    assert prose_rule(facts_of(shared), "alice") is None


# S-160-12: an older v is owed again, and a reading whose text is gone counts for nothing


def readings_comment(*marks: Marker) -> str:
    return readings.bodies(marks, REPO)[0]


def test_s160_12_a_reading_of_an_older_version_is_owed_again() -> None:
    old = Marker.of(READ_KIND, REPO, of="101", edited=stamp(T0), v=READ_VERSION - 1)
    hub = Hub([text(None, OUTSIDER), text(101), text(900, APP_AUTHOR, readings_comment(old))])
    reading = prose_rule(facts_of(hub), None)
    assert reading is not None and reading.state == UNREAD
    newer = Marker.of(READ_KIND, REPO, of="101", edited=stamp(T0), v=READ_VERSION + 1)
    hub = Hub([text(None, OUTSIDER), text(101), text(900, APP_AUTHOR, readings_comment(newer))])
    assert prose_rule(facts_of(hub), None) is None


def test_s160_12_a_reading_whose_comment_is_gone_counts_for_nothing() -> None:
    gone = Marker.of(READ_KIND, REPO, of="555", edited=stamp(T0), v=1, veto=True)
    hub = Hub([text(None, OUTSIDER), text(101), text(900, APP_AUTHOR, readings_comment(gone))])
    texts = facts_of(hub)
    assert all(bound(t, read_marks(texts)) is None for t in texts)
    reading = prose_rule(texts, None)
    assert reading is not None and reading.note == "unread: @alice's comment 101 of 2026-12-15"


# S-160-14: a malformed line of shipmill's own holds the item MARKER_MALFORMED


def test_s160_14_a_malformed_line_of_shipmills_own_names_its_line_and_why_and_counts_as_absent() -> None:
    reading_pair = marker_text.render(Marker.of(READ_KIND, REPO, of="101", edited=stamp(T0), v=1))
    body = "\n".join(
        [
            *marker_text.render(Marker.of("readings", REPO)),
            "Read as: holds on #13.",  # the visible line differs from the keys under it
            reading_pair[1].replace(" -->", " holds=#12 -->"),
            agent_pair(),
        ]
    )
    hub = Hub([text(None, OUTSIDER), text(101), text(900, APP_AUTHOR, body)])
    texts = facts_of(hub)
    assert read_marks(texts) == ()  # the malformed marker counts as absent
    reading = prose_rule(texts, None)
    assert reading is not None
    assert (reading.state, reading.held_by) == (MARKER_MALFORMED, Holder.AGENT)
    assert reading.note is not None and reading.note.startswith(
        "marker malformed: comment 900 line 4: its visible line says"
    )


def test_s160_14_a_person_can_not_make_an_item_malformed() -> None:
    hub = Hub([text(None, OUTSIDER), text(101, OUTSIDER, "<!-- shipmill:read of=1 -->")])
    assert prose_rule(facts_of(hub), None) is None


# S-160-15: a second reading replaces the first, and the state follows it


def test_s160_15_a_second_reading_replaces_the_first_and_the_rule_follows_it() -> None:
    hub = Hub([text(None, OUTSIDER), text(101)])
    record(hub, "101", T0, "holds=#12")
    first = bound(facts_of(hub)[1], read_marks(facts_of(hub)))
    assert first is not None and first.values["holds"] == (ItemRef(REPO, 12),)
    record(hub, "101", T0, "veto=yes")
    texts = facts_of(hub)
    assert len(read_marks(texts)) == 1
    second = bound(texts[1], read_marks(texts))
    assert second is not None and "holds" not in second.values and second.values["veto"] is True
    assert prose_rule(texts, None) is None


# S-160-16: readings show prints each owed text with its reading's keys or unread


def test_s160_16_show_prints_each_owed_text_with_its_keys_or_unread_and_json_carries_the_same() -> None:
    hub = Hub([text(None), text(101), text(102, OUTSIDER), text(103, Author("bob", Association.COLLABORATOR))])
    record(hub, "101", T0, "holds=#12,#13", "until=2026-12-31")
    owed = readings.show(1, hub)
    assert [one.line for one in owed] == [
        "@alice's body of 2026-12-15: unread",
        "@alice's comment 101 of 2026-12-15: Read as (comment 101, edited 2026-12-15 09:12, readings v1): "
        "holds on #12, #13; until 2026-12-31.",
        "@bob's comment 103 of 2026-12-15: unread",
    ]
    rows = json.loads(json.dumps(readings.as_json(owed)))
    assert rows == [
        {"of": "body", "author": "alice", "edited": stamp(T0), "state": "unread", "reading": None},
        {
            "of": "101",
            "author": "alice",
            "edited": stamp(T0),
            "state": "read",
            "reading": {"holds": ["#12", "#13"], "until": "2026-12-31"},
        },
        {"of": "103", "author": "bob", "edited": stamp(T0), "state": "unread", "reading": None},
    ]


# Spec 160 section 1 (#3034): an issue's assignee's comment after the newest hand-off is owed a
# reading, trusted or not, and an untrusted assignee's reading counts for done=yes alone

ANA = Author("ana", Association.NONE)


def handed_item(*comments: readings.Text) -> Hub:
    """An issue assigned to @ana, handed to her by the App at T0 + 1h, then comments"""
    pair = "\n".join(marker_text.render(Marker.of("handoff", REPO, step="reload the server")))
    handoff = readings.Text(CommentRef(100), APP_AUTHOR, T0 + dt.timedelta(hours=1), None, f"{pair}\n{agent_pair()}")
    return Hub([text(None, OUTSIDER), handoff, *comments], people=("ana",))


def said(of: int, author: Author, hours: int) -> readings.Text:
    return readings.Text(CommentRef(of), author, T0 + dt.timedelta(hours=hours), None, "done")


def test_s160_11_an_untrusted_assignees_comment_after_the_hand_off_is_owed_a_reading() -> None:
    hub = handed_item(said(101, ANA, 0), said(102, ANA, 2), said(103, OUTSIDER, 2))
    texts = facts_of(hub)
    given = handed(texts, hub.people)
    assert given is not None and given.at == T0 + dt.timedelta(hours=1)
    reading = prose_rule(texts, None, given)
    # her comment before the hand-off, and another outsider's after it, are owed nothing
    assert reading is not None and reading.note == "unread: @ana's comment 102 of 2026-12-15"
    assert prose_rule(texts, None) is None  # no assignee rule without the hand-off
    assert [one.line for one in readings.show(1, hub)] == ["@ana's comment 102 of 2026-12-15: unread"]
    assert handed(texts, ()) is None and handed(facts_of(Hub([text(101, ANA)])), ("ana",)) is None


def test_s160_11_an_untrusted_assignees_reading_counts_for_done_alone() -> None:
    hub = handed_item(said(102, ANA, 2), said(103, MAINTAINER, 2))
    stamped = T0 + dt.timedelta(hours=2)
    record(hub, "102", stamped, "done=yes", "veto=yes", "holds=#12", "why=finished")
    record(hub, "103", stamped, "veto=yes")
    texts = facts_of(hub)
    assert prose_rule(texts, None, handed(texts, hub.people)) is None
    marks = read_marks(texts)
    ana, alice = bound(texts[2], marks), bound(texts[3], marks)
    assert ana is not None and dict(ana.values) == {
        "of": CommentRef(102),
        "edited": stamped,
        "v": READ_VERSION,
        "done": True,
    }
    assert alice is not None and alice.values["veto"] is True  # a trusted author's reading counts whole
    shown = {one.text.of.id: one.as_dict()["reading"] for one in readings.show(1, hub)}
    assert shown == {102: {"done": "yes"}, 103: {"veto": "yes"}}


def test_s160_16_a_text_read_from_github_keeps_its_author_association_and_times() -> None:
    node = {
        "databaseId": 7,
        "body": "veto",
        "createdAt": "2026-12-15T09:12:44Z",
        "lastEditedAt": None,
        "author": {"__typename": "Bot", "login": "renovate"},
        "authorAssociation": "NONE",
    }
    found = readings.text_of(node, 7)
    assert (found.of, found.author, found.at, found.edited) == (
        CommentRef(7),
        Author("renovate[bot]", Association.NONE, bot=True),
        T0,
        None,
    )
    with pytest.raises(ReleaseError):
        readings.text_of({**node, "authorAssociation": "STRANGER"}, 7)
    with pytest.raises(ReleaseError):
        readings.text_of({**node, "createdAt": None}, 7)


# S-160-17: the skills read every unread text once, and a verdict carries its marker


SKILLS = ("github-issue-triage", "github-pr-triage", "product-intake")


@pytest.mark.parametrize("skill", SKILLS)
def test_s160_17_each_triage_and_intake_skill_reads_every_unread_text_once(skill: str) -> None:
    text_ = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "Read every unread text once" in text_
    assert "shipmill readings show <n>" in text_
    assert "shipmill readings record <n> --of <id|body> --edited <time>" in text_
    assert UVX in text_  # the skill names the pinned form its bare commands run as (spec 031)
    assert "read-once.md" in text_


def test_s160_17_read_once_names_the_keys_of_section_3s_table_each_one_the_registry_allows() -> None:
    doc = (ROOT / "skills/github-issue-triage/references/read-once.md").read_text(encoding="utf-8")
    table = doc.split("## The keys", 1)[1].split("\n## ", 1)[0]
    named = {key for span in re.findall(r"`([^`]+)`", table) for key in re.findall(r"(?:^|\s)([a-z_]+)=(?!=)", span)}
    allowed = {key.name for key in MARKS[READ_KIND].keys} - {"of", "edited", "v"}
    assert named == allowed


def test_s160_17_read_once_shows_a_verdict_pair_the_codec_reads_as_written() -> None:
    doc = (ROOT / "skills/github-issue-triage/references/read-once.md").read_text(encoding="utf-8")
    block = doc.split("## The triage verdict's marker", 1)[1].split("```", 2)[1].strip("\n")
    body = block + "\n" + agent_pair()
    parsed = marker_text.parse(body, APP_AUTHOR, T0, REPO, app=APP)
    assert [m.kind for m in parsed if isinstance(m, Marker)] == ["verdict", "agent"]


def test_s160_17_an_implement_verdict_carries_the_verdict_marker_beside_its_triage_text() -> None:
    request = VerdictRequest(5, Verdict.IMPLEMENT, "- Serves: G-2\n- Order: test first", serves=("G-2", "G-3"))
    body = verdict_body(request, REPO) + agent_pair()
    assert body.splitlines()[2] == "Triage: **implement**. Serves: G-2, G-3."  # under the verdict pair
    found = [m for m in marker_text.parse(body, APP_AUTHOR, T0, REPO, app=APP) if isinstance(m, Marker)]
    verdict = next(m for m in found if m.kind == "verdict")
    assert verdict.values["word"].text == "implement"  # type: ignore[union-attr]
    assert [str(goal) for goal in verdict.values["serves"]] == ["G-2", "G-3"]  # type: ignore[union-attr]
    assert not [m for m in marker_text.parse(body, APP_AUTHOR, T0, REPO, app=APP) if not isinstance(m, Marker)]
