"""Spec 160 part 3e-2e (#2960): what an issue depends on beyond its blocked-by relation comes from
the record `chains.py link` writes where the forge can't hold the relation, never a `Depends on #N`
line (S-160-23): on shipmill's own issue the `item depends=` pair that opens its body, on a
person's issue the App's `waits-on` comment, posted through `shipmill wait`. `unlink` takes the
record off, the `text-wait` label follows it (S-126-8), and the list read (S-126-11) and doctor
(S-126-15) read it. `shipmill link --migrate` is gone (S-126-1 to S-126-7 dropped)"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from shipmill import cli, item_list, item_marks, item_rules, label_waits
from shipmill.doctor import label_wait_checks
from shipmill.item_list import Blocker, Listed, Source
from shipmill.model import ItemRef, Kind, Labels
from shipmill.state import triage

from . import items, threads
from .conftest import FakeGitHub
from .test_chains import Forge, link
from .test_chains import ch as ch  # noqa: F401  (the fixtures)
from .test_chains import forge as forge  # noqa: F401

REPO = "o/r"
BOT = "shipmill-o[bot]"
CREATED = "2026-01-01T00:00:00Z"
TEXT_WAIT = "text-wait"
REFUSED = "Issues must belong to the same owner"
AMY = ("amy", "User", "OWNER")
RESOURCE = re.compile(r'(r\d+): resource\(url: "https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)"\)')


def issue(
    body: str, *, by: str = "amy", bot: bool = False, comments: tuple[dict[str, Any], ...] = ()
) -> dict[str, Any]:
    """An open issue as item_depends reads it: its body by `by`, an OWNER unless the App"""
    return {
        "number": 7,
        "body": body,
        "createdAt": CREATED,
        "lastEditedAt": None,
        "author": {"__typename": "Bot" if bot else "User", "login": by},
        "authorAssociation": "NONE" if bot else "OWNER",
        "comments": {"nodes": list(comments)},
    }


def comment(body: str, *, by: str = "shipmill-o", bot: bool = True) -> dict[str, Any]:
    return {
        "databaseId": 501,
        "body": body,
        "createdAt": "2026-01-02T00:00:00Z",
        "lastEditedAt": None,
        "author": {"__typename": "Bot" if bot else "User", "login": by},
        "authorAssociation": "NONE" if bot else "OWNER",
    }


def refused_wait(item: str) -> dict[str, Any]:
    """The App's waits-on comment `chains.py link` posts through `shipmill wait`"""
    return comment(threads.waits_on(item, "the forge refused the blocked-by relation", repo=REPO))


def depends(node: dict[str, Any], bot_login: str | None = BOT) -> list[str]:
    return [f"{o}/{n}#{k}" for o, n, k in triage.item_depends(node, ("o", "r"), bot_login)]


def writers(forge: Forge) -> dict[str, Any]:
    return {
        "run": forge,
        "write": forge,
        "edit": forge.edit,
        "comment": forge.comment,
        "label": forge.write_label,
        "wait": forge.post_wait,
        "delete": forge.delete,
    }


# -- the reader: S-160-23


def test_s160_23_a_persons_depends_on_line_alone_holds_nothing() -> None:
    assert depends(issue("Needs the parser.\n\nDepends on #12")) == []
    # nor on shipmill's own body: a line under its pair is prose for people
    assert depends(issue(items.body("Depends on #12"), by="shipmill-o", bot=True)) == []


def test_s160_23_a_pair_pasted_into_a_persons_body_holds_nothing() -> None:
    pasted = items.body("Copied from a filed issue.", depends=("#12",))  # signed, the agent marker and all
    assert depends(issue(pasted)) == []  # D-62: the App's body alone where the App is set


def test_s160_23_shipmills_own_pair_holds() -> None:
    own = issue(items.body("Builds the parser.", depends=("#12", "x/y#3")), by="shipmill-o", bot=True)
    assert depends(own) == ["o/r#12", "x/y#3"]
    assert item_marks.depends(own["body"], REPO) == (ItemRef(REPO, 12), ItemRef("x/y", 3))


def test_s160_23_the_apps_waits_on_comment_holds_a_persons_issue() -> None:
    held = refused_wait("o/r#12")
    assert depends(issue("Needs the parser.", comments=(held,))) == ["o/r#12"]
    pasted = comment(held["body"], by="eve", bot=False)
    assert depends(issue("Needs the parser.", comments=(pasted,))) == []  # D-62: a person's pair holds nothing


def test_s160_23_s041_23_with_text_wait_the_apps_comment_records_the_hold() -> None:
    """HOLD_UNLINKED reads the agent's newest hold against what records it: the App's waits-on
    comment is the record where `chains.py link` added text-wait with it (the forge refused the
    relation); with no label it is a `shipmill wait` hold whose link never ran, still to link"""
    labelled = {**issue("Needs the parser.", comments=(refused_wait("o/r#12"),)), "labels": {"nodes": []}}
    holds = item_rules.holds_text(labelled, ("o", "r"), BOT)
    assert holds.spoken == [("o", "r", 12)] and holds.body == []
    assert triage.unlinked_of(holds.spoken, ("o", "r"), holds.body, {}, {}, {("o", "r", 12)}) == [("o", "r", 12)]
    labelled["labels"] = {"nodes": [{"name": TEXT_WAIT}]}
    holds = item_rules.holds_text(labelled, ("o", "r"), BOT)
    assert holds.body == [("o", "r", 12)]
    assert triage.unlinked_of(holds.spoken, ("o", "r"), holds.body, {}, {}, {("o", "r", 12)}) == []


# -- chains.py link and unlink: S-160-23, S-126-8, S-126-20


def test_s160_23_s126_8_a_refused_link_writes_the_pair_on_shipmills_own_issue(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", items.body("Builds the parser."))
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy", "PATCH", "+text-wait"]
    assert item_marks.depends(forge.body("o/r#5"), REPO) == (ItemRef("someone/else", 2),)
    assert "Builds the parser." in forge.body("o/r#5")
    out = capsys.readouterr().out
    assert f"text only: {REFUSED}" in out and "added label text-wait to o/r#5" in out

    forge.calls.clear()  # again: the pair holds it already, so nothing new is written
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy"]


def test_s160_23_s126_8_a_refused_link_posts_the_apps_waits_on_comment_on_a_persons_issue(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Needs the parser.\n\nDepends on someone/else#2")
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy", "wait", "+text-wait"]  # the body stays as its author wrote it
    assert forge.body("o/r#5") == "Needs the parser.\n\nDepends on someone/else#2"
    posted = [v for _, v in forge.calls if v.get("on") == "someone/else#2"]
    assert len(posted) == 1 and posted[0]["ref"] == "o/r#5" and REFUSED in posted[0]["why"]
    assert "a waits-on comment on someone/else#2" in capsys.readouterr().out

    forge.calls.clear()  # again: the App's comment holds it already
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2") == 0
    assert forge.writes() == ["addBlockedBy"]


def test_s160_23_shipmill_waits_own_link_posts_no_second_comment(ch: ModuleType, forge: Forge) -> None:
    """`shipmill wait` links with --by-wait: its own hold comment is the record"""
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Needs the parser.")
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2", "--by-wait") == 0
    assert forge.writes() == ["addBlockedBy", "+text-wait"]


def test_s126_20_a_relation_in_place_writes_no_record(ch: ModuleType, forge: Forge) -> None:
    a = forge.add("o/r#5", items.body("Builds the parser."))
    b = forge.add("o/r#4")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4") == 0
    assert (a, b) in forge.blocked
    assert forge.writes() == ["addBlockedBy"]  # no Depends on line, no pair: the relation is the link
    assert item_marks.depends(forge.body("o/r#5"), REPO) == ()


def test_s160_23_s126_8_unlink_takes_the_pair_off_and_text_wait_with_it(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    built = "docs/specs/001-parser.md"
    forge.add("o/r#5", items.body("Builds the parser.", builds=built, depends=("someone/else#2",)), labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
    assert ch.main(["unlink", "o/r#5", "--blocked-by", "someone/else#2"], **writers(forge)) == 0
    assert forge.writes() == ["PATCH", "comment", "-text-wait"]
    assert forge.body("o/r#5") == items.body("Builds the parser.", builds=built)
    assert "removed label text-wait from o/r#5" in capsys.readouterr().out


def test_s160_23_s126_8_unlink_deletes_the_apps_waits_on_comment(ch: ModuleType, forge: Forge) -> None:
    forge.add("o/r#5", "Needs the parser.", labels=(TEXT_WAIT,))
    forge.add("someone/else#2")
    forge.wait("o/r#5", "someone/else#2")
    forge.said("o/r#5", "Looks good to me.", login="eve", association="OWNER")
    assert ch.main(["unlink", "o/r#5", "--blocked-by", "someone/else#2"], **writers(forge)) == 0
    assert forge.writes() == ["delete", "comment", "-text-wait"]
    assert [n["body"] for n in forge.threads["o/r#5"]] == ["Looks good to me."]

    forge.calls.clear()  # nothing left: no write
    assert ch.main(["unlink", "o/r#5", "--blocked-by", "someone/else#2"], **writers(forge)) == 0
    assert forge.writes() == []


def test_s160_23_a_depends_on_line_is_no_hold_in_chains_show(
    ch: ModuleType, forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    forge.add("o/r#5", "Depends on o/r#4")
    forge.add("o/r#4")
    forge.add("o/r#6", items.body("Builds it.", depends=("o/r#4",)))
    ch.main(["show", "o/r#5", "o/r#6", "--json"], run=forge, contents=lambda _repo: None)
    rows = {row["ref"]: row for row in json.loads(capsys.readouterr().out)["rows"]}
    assert rows["o/r#5"]["holds"] == [] and rows["o/r#6"]["holds"] == ["o/r#4"]


# -- the list read: S-126-11, S-126-12; doctor: S-126-15


def test_s126_11_the_list_read_gives_a_line_blocker_for_each_record() -> None:
    nodes = {
        "o/r#4": issue(items.body("Builds it.", depends=("#2", "x/y#9")), by="shipmill-o", bot=True),
        "o/r#5": issue("Needs it.\n\nDepends on #3", comments=(refused_wait("x/y#8"),)),
    }
    states = {
        "x/y#9": {"state": "CLOSED", "closedAt": "2026-10-27T09:00:00Z"},
        "x/y#8": {"state": "OPEN", "closedAt": None},
    }

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        if "comments" in query:  # the records, each with its own number
            return {"data": {a: {**nodes[f"{r}#{n}"], "number": int(n)} for a, r, n in RESOURCE.findall(query)}}
        return {"data": {a: states.get(f"{r}#{n}") for a, r, n in RESOURCE.findall(query)}}

    at = dt.datetime(2026, 10, 27, 8, tzinfo=dt.UTC)
    labelled = [
        Listed(4, Kind.ISSUE, "a", at, Labels.of([TEXT_WAIT]), (Blocker(REPO, 2, False, None),)),
        Listed(5, Kind.ISSUE, "b", at, Labels.of([TEXT_WAIT])),
    ]
    found = item_list.with_lines(REPO, labelled, graphql)
    assert found[4].blockers == (
        Blocker(REPO, 2, False, None),  # the relation records #2: no line blocker for it
        Blocker("x/y", 9, True, dt.datetime(2026, 10, 27, 9, tzinfo=dt.UTC), Source.LINE),
    )
    assert found[5].blockers == (Blocker("x/y", 8, False, None, Source.LINE),)  # its Depends on line names none
    assert found[4].freed(at)  # S-126-12


def test_s126_15_doctor_reads_the_records_of_a_text_wait_issue() -> None:
    own = issue(items.body("Builds it.", depends=("#2", "#3")), by="shipmill-o", bot=True)
    recorded = {"nodes": [{"number": 2, "repository": {"nameWithOwner": REPO}}]}
    answer = {
        "data": {
            "repository": {
                "nameWithOwner": REPO,
                "waits": {
                    "totalCount": 2,
                    "nodes": [
                        {**own, "number": 4, "blockedBy": recorded},
                        {**issue("Depends on #6"), "number": 5, "blockedBy": {"nodes": []}},
                    ],
                },
                "blockedIssues": {"totalCount": 0, "nodes": []},
                "blockedPulls": {"totalCount": 0, "nodes": []},
            }
        }
    }
    found = label_waits.parse(answer)
    assert [(w.number, w.named) for w in found.waits] == [(4, (ItemRef(REPO, 2), ItemRef(REPO, 3))), (5, ())]
    assert found.waits[0].recorded == frozenset({(REPO, 2)})


# -- D-62 in every reader and in link/unlink: a person's pasted pair or waits-on holds nothing


def pasted_issue() -> dict[str, Any]:
    """amy's issue whose body she pasted a signed `item depends=#12` pair into, and a comment of
    hers carrying a signed waits-on pair, beside the App's own waits-on comment on x/y#8"""
    hers = comment(threads.waits_on("o/r#13", "pasted", repo=REPO), by="amy", bot=False)
    return issue(items.body("Copied.", depends=("#12",)), comments=(hers, refused_wait("x/y#8")))


def test_s160_23_any_app_counts_a_bots_texts_alone() -> None:
    assert depends(pasted_issue(), None) == ["o/r#12", "o/r#13", "x/y#8"]  # no App: the marker decides
    assert depends(pasted_issue(), BOT) == ["x/y#8"]
    assert depends(pasted_issue(), triage.ANY_APP) == ["x/y#8"]  # an App whose login is unknown
    own = issue(items.body("Builds it.", depends=("#12",)), by="shipmill-o", bot=True)
    assert depends(own, triage.ANY_APP) == ["o/r#12"]


def test_s160_23_the_list_read_and_doctor_read_with_the_triage_reads_login() -> None:
    node = {**pasted_issue(), "number": 5}

    def graphql(query: str, variables: Mapping[str, str]) -> dict[str, Any]:
        if "comments" in query:
            return {"data": {a: node for a, _, _ in RESOURCE.findall(query)}}
        return {"data": {a: {"state": "OPEN", "closedAt": None} for a, _, _ in RESOURCE.findall(query)}}

    at = dt.datetime(2026, 10, 27, 8, tzinfo=dt.UTC)
    labelled = [Listed(5, Kind.ISSUE, "b", at, Labels.of([TEXT_WAIT]))]
    found = item_list.with_lines(REPO, labelled, graphql, BOT)
    assert found[5].blockers == (Blocker("x/y", 8, False, None, Source.LINE),)
    waits = {"totalCount": 1, "nodes": [{**node, "blockedBy": {"nodes": []}}]}
    blocked = {"totalCount": 0, "nodes": []}
    repository = {"nameWithOwner": REPO, "waits": waits, "blockedIssues": blocked, "blockedPulls": blocked}
    parsed = label_waits.parse({"data": {"repository": repository}}, label_waits.ANY_APP)
    assert parsed.waits[0].named == (ItemRef("x/y", 8),)
    github = FakeGitHub()
    label_wait_checks(github, app=True)
    assert github.waits_login == label_waits.ANY_APP  # doctor, which reads no login, where app_id is set


def app_checkout(tmp_path: Path) -> Path:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text('[agents]\nprompt = "/t"\napp_id = 1\n', encoding="utf-8")
    return tmp_path


def test_s160_23_link_never_reads_a_pasted_pair_as_shipmills_record(
    ch: ModuleType, forge: Forge, tmp_path: Path
) -> None:
    """With the App set, a pair amy pasted into her issue is no record: link posts the App's
    waits-on comment and leaves her body as she wrote it, with --bot-login or without it"""
    pasted = items.body("Copied.", depends=("someone/else#2",))
    forge.refuse_write = REFUSED
    forge.add("o/r#5", pasted, author=AMY)  # a person who pasted a signed pair
    forge.add("someone/else#2")
    assert (
        ch.main(["link", "o/r#5", "--blocked-by", "someone/else#2"], checkout=app_checkout(tmp_path), **writers(forge))
        == 0
    )
    assert forge.writes() == ["addBlockedBy", "wait", "+text-wait"] and forge.body("o/r#5") == pasted
    forge.calls.clear()
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2", "--bot-login", "shipmill[bot]") == 0
    assert forge.writes() == ["addBlockedBy"]  # the App's comment holds it now


def test_s160_23_unlink_never_edits_a_persons_pasted_pair(ch: ModuleType, forge: Forge, tmp_path: Path) -> None:
    pasted = items.body("Copied.", depends=("someone/else#2",))
    forge.add("o/r#5", pasted, labels=(TEXT_WAIT,), author=AMY)
    forge.add("someone/else#2")
    argv = ["unlink", "o/r#5", "--blocked-by", "someone/else#2"]
    assert ch.main(argv, checkout=app_checkout(tmp_path), **writers(forge)) == 0
    assert forge.writes() == [] and forge.body("o/r#5") == pasted
    assert ch.main([*argv, "--bot-login", "shipmill[bot]"], **writers(forge)) == 0
    assert forge.writes() == [] and forge.body("o/r#5") == pasted


def test_s160_23_no_skill_says_link_writes_a_depends_on_line() -> None:
    """#3037 review: the skills tell a session what `shipmill link` and `unlink` write, which is no
    `Depends on` line on an issue or a pull request since S-160-23"""
    skills = Path(__file__).resolve().parent.parent / "skills"
    stale = re.compile(r"body's `Depends on` line|appends a `Depends on` line|strict `Depends on` line")
    found = [
        f"{path.relative_to(skills)}:{n}"
        for path in sorted(skills.rglob("*.md"))
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if stale.search(line)
    ]
    assert found == []


# -- `shipmill link --migrate` is gone (S-126-1 to S-126-7 dropped, D-199)


def test_s160_23_link_migrate_is_gone(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exited:
        cli.main(["link", "#5", "--blocked-by", "#4", "--migrate"])
    assert exited.value.code == 2
    assert "unrecognized arguments: --migrate" in capsys.readouterr().err


# -- #3037: link takes as recorded exactly what triage counts (F-1, F-3, F-5, F-7)

APP = "shipmill[bot]"  # the login of the Bot the test forge's App comments are by


def node_of(forge: Forge, ref: str) -> dict[str, Any]:
    """The issue as triage's item_depends reads it from the forge"""
    owner, name, number = re.split(r"[/#]", ref)
    return forge.pull(forge.issues[(owner, name, int(number))])


def test_3037_f1_with_the_app_a_persons_marked_body_gets_no_pair_and_triage_reads_the_wait(
    ch: ModuleType, forge: Forge
) -> None:
    """A person's body with the agent line is no body of shipmill's own while the App writes: link
    posts the App's waits-on comment, never a pair into their body, and triage reads the wait"""
    forge.refuse_write = REFUSED
    mine = items.body("Alice's notes, signed by a copy.")
    forge.add("o/r#5", mine, author=("alice", "User", "OWNER"))
    forge.add("someone/else#2")
    argv = ["link", "o/r#5", "--blocked-by", "someone/else#2"]
    assert ch.main(argv, **writers(forge), app=True) == 0
    assert forge.writes() == ["addBlockedBy", "wait", "+text-wait"]
    assert forge.body("o/r#5") == mine
    assert depends(node_of(forge, "o/r#5"), APP) == ["someone/else#2"]

    # the App's own issue, a Bot's body: the pair, which triage reads with the App too
    forge = Forge(ch)
    forge.refuse_write = REFUSED
    forge.add("o/r#6", items.body("Builds it."), author=("shipmill", "Bot", "NONE"))
    forge.add("someone/else#2")
    assert ch.main(["link", "o/r#6", "--blocked-by", "someone/else#2"], **writers(forge), app=True) == 0
    assert forge.writes() == ["addBlockedBy", "PATCH", "+text-wait"]
    assert depends(node_of(forge, "o/r#6"), APP) == ["someone/else#2"]


@pytest.mark.parametrize("app", [False, True])
def test_3037_f1_an_outsiders_pasted_waits_on_comment_never_stands_in_for_the_record(
    ch: ModuleType, forge: Forge, app: bool
) -> None:
    forge.refuse_write = REFUSED
    forge.add("o/r#5", "Needs the parser.")
    forge.add("someone/else#2")
    forge.said(
        "o/r#5", threads.waits_on("someone/else#2", "spoofed", repo=REPO), login="mallory", association="CONTRIBUTOR"
    )
    assert depends(node_of(forge, "o/r#5"), APP) == [] and depends(node_of(forge, "o/r#5"), None) == []
    assert ch.main(["link", "o/r#5", "--blocked-by", "someone/else#2"], **writers(forge), app=app) == 0
    assert forge.writes() == ["addBlockedBy", "wait", "+text-wait"]  # the App's own record, beside the paste
    assert depends(node_of(forge, "o/r#5"), APP) == ["someone/else#2"]


def test_3037_f3_without_the_app_an_outsiders_waits_on_counts_nowhere() -> None:
    pasted = comment(threads.waits_on("o/r#12", "spoofed", repo=REPO), by="mallory", bot=False)
    pasted["authorAssociation"] = "CONTRIBUTOR"
    node = {**issue("Needs the parser.", comments=(pasted,)), "labels": {"nodes": [{"name": TEXT_WAIT}]}}
    for login in (None, "amy"):  # no --bot-login, and shipmill writing as a person
        assert depends(node, login) == []
        assert triage.recorded_depends(node, ("o", "r"), login) == []
        assert (
            triage.cycle_links({**node, "labels": {"nodes": [{"name": "human"}]}}, ("o", "r"), "Triage:", login) == []
        )
    app = issue("Needs the parser.", comments=(refused_wait("o/r#12"),))
    assert depends(app, triage.ANY_APP) == ["o/r#12"]  # the App's, its login unknown


def test_3037_f5_shipmill_waits_link_writes_no_pair_beside_its_comment(ch: ModuleType, forge: Forge) -> None:
    """S-147-4: `shipmill wait`'s own comment is the one record, on shipmill's own issue too"""
    forge.refuse_write = REFUSED
    own = items.body("Builds the parser.")
    forge.add("o/r#5", own)
    forge.add("someone/else#2")
    assert link(ch, forge, "o/r#5", "--blocked-by", "someone/else#2", "--by-wait") == 0
    assert forge.writes() == ["addBlockedBy", "+text-wait"] and forge.body("o/r#5") == own


def test_3037_f7_an_items_newest_waits_on_pair_decides_and_a_turn_holds_nothing() -> None:
    held = refused_wait("o/r#12")
    turn = comment(threads.waits_on("o/r#12", turn=True, repo=REPO)) | {"createdAt": "2026-01-03T00:00:00Z"}
    assert depends(issue("Needs it.", comments=(held, turn))) == []
    assert depends(issue("Needs it.", comments=(turn, held))) == ["o/r#12"]
    other = refused_wait("o/r#13")
    assert depends(issue("Needs it.", comments=(held, other, turn))) == ["o/r#13"]
