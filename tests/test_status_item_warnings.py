"""Spec 104 (#1984): `status --item` prints a `warning:` line when the item's step, its trusted
body, or its own hold names an issue of its `blocks:` chain, a loop that can't move"""

import json
from pathlib import Path
from typing import Any

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.item_links import ItemRead, Reach, Step, chain_holds, newest_step, parse_item_read, references
from shipmill.item_status import Ref, explain
from shipmill.model import ItemRef
from shipmill.status import Facts, Issue
from tests.test_status_item import AUTHORED, NO_PULLS, NONE, Fake, handoff, row
from tests.test_status_picture import REPO, facts, host, repo_with_release

from . import items, threads

ITEM = ItemRef(REPO, 4)
# acme/rest#262 waits on the item, and acme/rest#263 on #262
CHAIN = [
    row(f"{REPO}#4", "READY"),
    row("acme/rest#262", "BLOCKED", f"{REPO}#4"),
    row("acme/rest#263", "BLOCKED", "acme/rest#262"),
]
LOOP_263 = (
    "  warning: the step names acme/rest#263, which waits on this item (acme/rest#263 -> acme/rest#262 -> this):"
    " if the step needs it first, neither can move"
)


def step(*waits: str) -> Step:
    """A trusted hand-off's step, its pair naming the items it waits on (`handoff waits=`, spec 160
    part 3d), each `#N` of the item's repo or `owner/name#N`"""
    return Step("Deploy it", "2026-11-17", tuple(ItemRef.parse(w, home=REPO) for w in waits))


def said(
    found: Facts,
    chain: list[dict[str, object]] | None,
    given: Step | None = None,
    needs: tuple[ItemRef, ...] = (),
    error: str | None = None,
) -> list[str]:
    """--item's lines after its conditions, read from the item's step, its body's reading and the walk"""
    holds = None if chain is None else chain_holds(json.dumps({"rows": chain}))
    reach = Reach(ItemRead(given, (), (), needs), holds, error)
    text = explain(found, Ref("4", 4, None), lambda _: NONE, None, reach).text()
    return [line for line in text.splitlines() if line.startswith(("  step:", "  warning:", "  blocks:"))]


def plan() -> Facts:
    return facts(issues=[Issue(4, "TRIAGED", verdict="plan")])


def test_s104_1_the_step_naming_a_waiter_warns_with_its_path_between_step_and_blocks() -> None:
    assert said(plan(), CHAIN, step("acme/rest#263")) == [
        "  step:    Deploy it (handoff, 2026-11-17)",
        LOOP_263,
        "  blocks:  acme/rest#262 (parked: waits on this) -> acme/rest#263 (parked: waits on #262)",
    ]


def test_s104_1_the_hand_offs_pair_names_what_the_step_waits_on() -> None:
    long = "x " * 150 + "then https://github.com/acme/rest/issues/263"  # past the step's 200 characters
    body = threads.handoff(threads.quote(long), step=long, waits=("acme/rest#263",), repo=REPO)
    read = newest_step([handoff(body)], None, REPO)
    assert read is not None and "/263" not in read.text and read.waits == (ItemRef("acme/rest", 263),)
    assert said(plan(), CHAIN, read)[1] == LOOP_263
    # spec 160 part 3d, D8: the step's prose names nothing the warning reads; only the pair's waits
    prose = newest_step([handoff(threads.handoff(threads.quote(long), step=long))], None, REPO)
    assert prose is not None and not any(line.startswith("  warning:") for line in said(plan(), CHAIN, prose))
    both = said(plan(), CHAIN, step("acme/rest#262", "acme/rest#263"))
    assert both[1:3] == [
        "  warning: the step names acme/rest#262, which waits on this item (acme/rest#262 -> this):"
        " if the step needs it first, neither can move",
        LOOP_263,  # nearest waiter first
    ]


def test_s104_1_a_step_naming_nothing_in_the_chain_or_an_unread_chain_warns_nothing() -> None:
    unrelated = step("#97", "acme/rest#9", "acme/os#263")
    assert not any(line.startswith("  warning:") for line in said(plan(), CHAIN, unrelated))
    unread = said(plan(), None, step("acme/rest#263"), error="error: gh: rate limited")
    assert unread == ["  step:    Deploy it (handoff, 2026-11-17)", "  blocks:  unread: error: gh: rate limited"]


def test_s104_1_the_path_is_the_shortest_then_the_first_by_reference() -> None:
    chain = [
        *CHAIN,
        row("acme/rest#300", "BLOCKED", f"{REPO}#4"),
        row("acme/rest#301", "BLOCKED", "acme/rest#263", "acme/rest#300"),
        row("acme/rest#302", "BLOCKED", "acme/rest#262", "acme/rest#300"),
    ]
    warned = [line for line in said(plan(), chain, step("acme/rest#301", "acme/rest#302")) if "warning" in line]
    assert warned == [
        "  warning: the step names acme/rest#301, which waits on this item (acme/rest#301 -> acme/rest#300 -> this):"
        " if the step needs it first, neither can move",
        "  warning: the step names acme/rest#302, which waits on this item (acme/rest#302 -> acme/rest#262 -> this):"
        " if the step needs it first, neither can move",
    ]


def test_s104_1_the_item_prints_the_warning_from_its_hand_off(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    shown = "Deploy the reader in the same window as acme/rest#263"
    body = threads.handoff(threads.quote(shown), step=shown, waits=("acme/rest#263",), repo=REPO)
    item: dict[str, object] = {"__typename": "Issue", "comments": {"nodes": [handoff(body)]}, **NO_PULLS}
    fake = Fake(item, CHAIN)
    assert main(["--repo", str(root), "status", "--item", "4"], state=fake, login=host) == 0
    assert capsys.readouterr().out.splitlines()[-3:] == [
        "  step:    Deploy the reader in the same window as acme/rest#263 (handoff, 2026-11-17)",
        LOOP_263,
        "  blocks:  acme/rest#262 (parked: waits on this) -> acme/rest#263 (parked: waits on #262)",
    ]
    graphql = [c for c in fake.seen if c[:3] == ["gh", "api", "graphql"] and "issueOrPullRequest" in c[4]]
    assert (
        len(graphql) == 1 and "body createdAt lastEditedAt authorAssociation author" in graphql[0][4]
    )  # no read of its own


def node(
    body: str, association: str, login: str = "amy", kind: str = "User", depends: tuple[str, ...] = ()
) -> dict[str, Any]:
    """The item's node, its body read as depends (each `#N` of the repo or `owner/name#N`) by
    the maintainer's own account (spec 160) where given"""
    found: dict[str, Any] = {
        "__typename": "Issue",
        "comments": {"nodes": []},
        **NO_PULLS,
        "body": body,
        "createdAt": threads.BODY_CREATED,
        "lastEditedAt": None,
        "authorAssociation": association,
        "author": {"__typename": kind, "login": login},
    }
    named = tuple(ItemRef.parse(d, home=REPO) for d in depends)
    return threads.read_body(found, "maria", repo=REPO, depends=named) if depends else found


def needs_of(given: dict[str, object], bot: str | None = None) -> tuple[ItemRef, ...]:
    return parse_item_read(json.dumps({"data": {"repository": {"issueOrPullRequest": given}}}), ITEM, bot).needs


@pytest.mark.parametrize("association", ["OWNER", "MEMBER", "COLLABORATOR"])
def test_s104_2_a_trusted_authors_body_naming_a_waiter_warns(association: str) -> None:
    prose = "Ship it after acme/rest#263 deploys."
    assert needs_of(node(prose, association)) == ()  # S-160-23: its prose names nothing
    needs = needs_of(node(prose, association, depends=("acme/rest#263",)))
    assert needs == (ItemRef("acme/rest", 263),)
    assert said(plan(), CHAIN, needs=needs)[0] == (
        "  warning: the body names acme/rest#263, which waits on this item (acme/rest#263 -> acme/rest#262 -> this):"
        " if the step needs it first, neither can move"
    )


@pytest.mark.parametrize("association", ["CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "NONE"])
def test_s104_2_another_authors_body_warns_nothing(association: str) -> None:
    assert needs_of(node("acme/rest#263", association)) == ()
    assert needs_of(node("acme/rest#263", association, depends=("acme/rest#263",))) == ()  # D-16
    assert said(plan(), CHAIN)[0].startswith("  blocks:")


def test_s104_2_shipmills_own_body_names_nothing() -> None:
    # spec 160: its dependencies are blocked-by relations, which the chain's holds read
    bot = node(items.body("Depends on acme/rest#263"), "NONE", "shipmill-acme", "Bot")
    assert needs_of(bot, "shipmill-acme[bot]") == () and needs_of(bot) == ()
    assert needs_of(node("acme/rest#263", "NONE") | {"author": None}, "shipmill-acme[bot]") == ()  # a deleted account
    with pytest.raises(ReleaseError, match="malformed body"):
        needs_of(node("x", "OWNER") | {"body": None})


def test_s104_2_the_items_own_hold_on_a_waiter_warns_that_neither_can_move() -> None:
    held = facts(issues=[Issue(4, "BLOCKED", "waits on acme/rest#263:open, acme/rest#9:open")])
    assert said(held, CHAIN, step("acme/rest#263"))[1] == (
        "  warning: this item waits on acme/rest#263, which waits on it (acme/rest#263 -> acme/rest#262 -> this):"
        " neither can move"
    )  # one line per waiter: the hold says more than the step


def test_s104_2_a_reference_to_the_item_itself_never_warns() -> None:
    itself = f"#4, {REPO}#4, https://github.com/{REPO}/issues/4 and ACME/WEB#4"
    assert references(itself, ITEM) == ()
    assert references("#5 and acme/rest#5 #5", ITEM) == (ItemRef(REPO, 5), ItemRef("acme/rest", 5))
    self_held = facts(issues=[Issue(4, "BLOCKED", f"waits on {REPO}#4:open")])
    named = step("#4", f"{REPO}#4")
    assert not any(line.startswith("  warning:") for line in said(self_held, CHAIN, named, needs=(ITEM,)))


def test_s104_2_the_walks_cycle_through_the_item_is_its_own_hold() -> None:
    """chains.py show reads the item CYCLE when it holds on a waiter: the item's hold too"""
    cycle = [row(f"{REPO}#4", "CYCLE", "acme/rest#5"), row("acme/rest#5", "CYCLE", f"{REPO}#4")]
    assert said(plan(), cycle) == [
        "  warning: this item waits on acme/rest#5, which waits on it (acme/rest#5 -> this): neither can move",
        "  blocks:  acme/rest#5 (to triage: waits on this)",
    ]


def test_s104_1_an_item_with_no_loop_keeps_its_lines_byte_identical(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = repo_with_release(tmp_path / "repo")
    item = {"__typename": "Issue", "comments": {"nodes": []}, **NO_PULLS, **AUTHORED, "body": "Depends on #3"}
    assert main(["--repo", str(root), "status", "--item", "4"], state=Fake(item, CHAIN), login=host) == 0
    out = capsys.readouterr().out
    assert "warning:" not in out
    assert (
        out.splitlines()[-1]
        == "  blocks:  acme/rest#262 (parked: waits on this) -> acme/rest#263 (parked: waits on #262)"
    )
