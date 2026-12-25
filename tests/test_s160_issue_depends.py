"""Spec 160 part 3e-2e (#2960): what an issue depends on beyond its blocked-by relation comes from
the record `shipmill link` writes where the forge can't hold the relation, never a `Depends on #N`
line (S-160-23): on shipmill's own issue the `item depends=` pair that opens its body, on a
person's issue the App's `waits-on` comment, posted through `shipmill wait`. `unlink` takes the
record off, the `text-wait` label follows it (S-126-8), and the list read (S-126-11) and doctor
(S-126-15) read it. `shipmill link --migrate` is gone (S-126-1 to S-126-7 dropped)"""

import datetime as dt
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_list, item_marks, item_rules, label_waits
from shipmill.doctor import label_wait_checks
from shipmill.domain.items import item_text, triage_text
from shipmill.item_list import Blocker, Listed, Source
from shipmill.model import ItemRef, Kind, Labels
from shipmill.state import triage

from . import chains_out, items, threads
from .conftest import FakeGitHub
from .test_chains_show import Forge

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


def test_s160_23_s041_23_the_apps_comment_records_the_hold_with_and_without_text_wait() -> None:
    """S-169-18: HOLD_UNLINKED reads the agent's newest hold against what records it, and the App's
    waits-on comment is itself the record, whether or not the issue carries the label"""
    labelled = {**issue("Needs the parser.", comments=(refused_wait("o/r#12"),)), "labels": {"nodes": []}}
    holds = item_rules.holds_text(labelled, ("o", "r"), BOT)
    assert holds.spoken == [("o", "r", 12)] and holds.body == [("o", "r", 12)]
    assert item_rules.unlinked_of(holds.spoken, ("o", "r"), holds.body, {}, {}, {("o", "r", 12)}) == []
    labelled["labels"] = {"nodes": [{"name": TEXT_WAIT}]}
    holds = item_rules.holds_text(labelled, ("o", "r"), BOT)
    assert holds.body == [("o", "r", 12)]
    assert item_rules.unlinked_of(holds.spoken, ("o", "r"), holds.body, {}, {}, {("o", "r", 12)}) == []


# -- `script chains show`: S-160-23


def test_s160_23_a_depends_on_line_is_no_hold_in_chains_show(capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(chains_out)
    forge.issue("o/r#5", body="Depends on o/r#4")
    forge.issue("o/r#4")
    forge.issue("o/r#6", body=items.body("Builds it.", depends=("o/r#4",)))
    chains_out.main(["show", "o/r#5", "o/r#6", "--json"], run=forge, contents=lambda _repo: None)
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


# -- #3037: link takes as recorded exactly what triage counts (F-1, F-3, F-5, F-7)

APP = "shipmill[bot]"  # the login of the Bot the test forge's App comments are by


def test_3037_f3_without_the_app_an_outsiders_waits_on_counts_nowhere() -> None:
    pasted = comment(threads.waits_on("o/r#12", "spoofed", repo=REPO), by="mallory", bot=False)
    pasted["authorAssociation"] = "CONTRIBUTOR"
    node = {**issue("Needs the parser.", comments=(pasted,)), "labels": {"nodes": [{"name": TEXT_WAIT}]}}
    for login in (None, "amy"):  # no --bot-login, and shipmill writing as a person
        assert depends(node, login) == []
        assert item_text.recorded_depends(node, ("o", "r"), login) == []
        assert (
            triage_text.cycle_links({**node, "labels": {"nodes": [{"name": "human"}]}}, ("o", "r"), "Triage:", login)
            == []
        )
    app = issue("Needs the parser.", comments=(refused_wait("o/r#12"),))
    assert depends(app, triage.ANY_APP) == ["o/r#12"]  # the App's, its login unknown


def test_3037_f7_an_items_newest_waits_on_pair_decides_and_a_turn_holds_nothing() -> None:
    held = refused_wait("o/r#12")
    turn = comment(threads.waits_on("o/r#12", turn=True, repo=REPO)) | {"createdAt": "2026-01-03T00:00:00Z"}
    assert depends(issue("Needs it.", comments=(held, turn))) == []
    assert depends(issue("Needs it.", comments=(turn, held))) == ["o/r#12"]
    other = refused_wait("o/r#13")
    assert depends(issue("Needs it.", comments=(held, other, turn))) == ["o/r#13"]
