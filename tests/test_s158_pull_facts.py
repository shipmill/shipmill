"""#2920, spec 158: the part of the triage read's state rule that reads an issue's pull requests
(linked_prs, reverts, spec_prs, own_drafts, merge_times) reads its facts, `model.ItemFacts`, never
its text, and gives the states the node's text gives, before and after a round trip through the
item cache's row"""

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain import author as domain_author
from shipmill.domain import reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import command_marks, item, item_rules, kind
from shipmill.forge import item_facts
from shipmill.host.origin_head import state_folder
from shipmill.store.cache import Cache, NoReads
from shipmill.store.codec import encode

from . import items, threads, triage_rules, verdicts
from .test_s158_triage_checks import read_check
from .test_s158_triage_facts import BOT, LOCAL, REPO, T0, author, checkout, issue, round_trip, run_in_checkout, said
from .test_triage_state import forward

PULL_STATES = {
    "IN_PROGRESS",
    "AGENT_DRAFT",
    "AGENT_DRAFT_HELD",
    "NEEDS_PR",
    "DONE_NOT_CLOSED",
    "SPEC_REFUSED",
    "BLOCKED",
    "VERIFY_DUE",
    "UNBLOCKED",
    "HANDOFF_DUE",
    "WITH_PERSON",
    "STALE_HANDOFF",
}
TRIAGED = said(verdicts.verdict("implement", ". Fix it"), BOT, "NONE", 0)
NOW = T0 + dt.timedelta(days=3)


def at(minute: int) -> str:
    return (T0 + dt.timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr(
    number: int,
    state: str,
    body: str,
    *,
    by: str = "amy",
    association: str = "OWNER",
    draft: bool = False,
    labels: tuple[str, ...] = (),
    merged: int | None = None,
    closed: int | None = None,
    title: str = "Change",
) -> dict[str, Any]:
    """A pull request as the triage read's timeline gives a cross-reference's source"""
    return {
        "number": number,
        "state": state,
        "title": title,
        "body": body,
        "mergedAt": None if merged is None else at(merged),
        "closedAt": None if closed is None else at(closed),
        "authorAssociation": association,
        "isDraft": draft,
        "author": author(by, by.endswith("[bot]")),
        "labels": {"nodes": [{"name": n} for n in labels]},
    }


def cross(source: dict[str, Any], *, will: bool = False, other_repo: bool = False) -> dict[str, Any]:
    """A cross-reference, GitHub's closing reference set where it reads one: a keyword opening a
    line of the body (spec 160: triage reads the reference, never the keyword's text)"""
    keyword = re.search(r"(?im)^(close[sd]?|fix(e[sd])?|resolve[sd]?) #7\b", str(source["body"])) is not None
    return {"willCloseTarget": will or keyword, "isCrossRepository": other_repo, "source": source}


def by_hand(source: dict[str, Any]) -> dict[str, Any]:
    """A ConnectedEvent: its subject carries no title, body, close or association"""
    subject = {k: v for k, v in source.items() if k in ("number", "state", "mergedAt", "isDraft", "author", "labels")}
    return {"subject": subject}


def linked(*nodes: dict[str, Any], comments: tuple[dict[str, Any], ...] = (TRIAGED,), **kw: Any) -> dict[str, Any]:
    node = issue(*comments, **kw)
    node["timelineItems"] = forward(list(nodes))
    node["assignees"] = {"nodes": [{"login": "amy"}]}
    return node


REVERTED = said(threads.reverted(20, 21, "Reopened: #21 reverts #20"), BOT, "NONE", 5)
CHECK = "Fix it\n\n## Check\n\nRun it by hand"  # read as check=yes (read_check)
SPEC = items.spec_pull("#7")  # as `shipmill spec open` writes it
OWN_PART = items.part("#7")  # shipmill's own `item part_of=` pair; no `Part of` line links (spec 160 E1)
SPEC_PART = items.body("Spec for #7", spec_for="#7", part_of="#7")
HANDED = said(threads.handoff("> Run the migration"), BOT, "NONE", 1)

# Every path the issue's pull requests decide, each as the node's text reads it
NODES: dict[str, dict[str, Any]] = {
    "no pull request": linked(),
    "untriaged": linked(cross(pr(20, "OPEN", "Fixes #7")), comments=()),
    "an open closer": linked(cross(pr(20, "OPEN", "Fixes #7"))),
    "an open part": linked(cross(pr(20, "OPEN", OWN_PART, by=BOT, association="NONE"))),
    "a closer GitHub alone sees": linked(cross(pr(20, "OPEN", "Touches it"), will=True)),
    "a mention alone": linked(cross(pr(20, "OPEN", "Touches #7 too"))),
    "a keyword quoted mid-line": linked(cross(pr(20, "OPEN", "This `Fixes #7` is quoted"))),
    "another repo's closer": linked(cross(pr(20, "OPEN", "Fixes #7"), other_repo=True)),
    "linked by hand": linked(by_hand(pr(20, "OPEN", ""))),
    "linked by hand and as a part": linked(
        by_hand(pr(20, "MERGED", "", merged=2)), cross(pr(20, "MERGED", OWN_PART, merged=2))
    ),
    "a part, then a mention of it": linked(
        cross(pr(20, "OPEN", OWN_PART, by=BOT, association="NONE")), cross(pr(20, "OPEN", "See #7"))
    ),
    "the app's draft": linked(cross(pr(20, "OPEN", "Fixes #7", by=BOT, association="NONE", draft=True))),
    "the app's draft asking": linked(
        cross(pr(20, "OPEN", "Fixes #7", by=BOT, association="NONE", draft=True, labels=("Needs-Decision",)))
    ),
    "the app's draft and a person's": linked(
        cross(pr(20, "OPEN", "Fixes #7", by=BOT, association="NONE", draft=True)),
        cross(pr(21, "OPEN", OWN_PART, by=BOT, association="NONE")),
    ),
    "a person's draft": linked(cross(pr(20, "OPEN", "Fixes #7", draft=True))),
    "the app's draft linked by hand": linked(by_hand(pr(20, "OPEN", "", by=BOT, association="NONE", draft=True))),
    "the app's draft mentioning it": linked(
        cross(pr(20, "OPEN", "See #7", by=BOT, association="NONE", draft=True)), cross(pr(21, "OPEN", "Fixes #7"))
    ),
    "a merged closer": linked(cross(pr(20, "MERGED", "Fixes #7", merged=2, closed=2))),
    "a merged part": linked(cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=2, closed=2))),
    "a closer closed unmerged": linked(cross(pr(20, "CLOSED", "Fixes #7", closed=2))),
    "a standing revert": linked(cross(pr(20, "MERGED", "Fixes #7", merged=2, closed=2)), comments=(TRIAGED, REVERTED)),
    "a merged revert": linked(
        cross(pr(20, "MERGED", "Fixes #7", merged=2, closed=2)),
        cross(pr(21, "MERGED", "Fixes #7", merged=6, closed=6, title='Revert "Change"')),
        comments=(TRIAGED, REVERTED),
    ),
    "a revert marked by someone else": linked(
        cross(pr(20, "MERGED", "Fixes #7", merged=2, closed=2)),
        comments=(TRIAGED, {**REVERTED, "author": author("amy"), "authorAssociation": "OWNER"}),
    ),
    "a revert marked below the first line": linked(
        cross(pr(20, "MERGED", "Fixes #7", merged=2, closed=2)),
        comments=(TRIAGED, said("Reopened\n<!-- shipmill:reverted #20 by #21 -->", BOT, "NONE", 5)),
    ),
    "an open spec": linked(cross(pr(20, "OPEN", SPEC_PART))),
    "a merged spec": linked(cross(pr(20, "MERGED", SPEC, merged=2, closed=2))),
    "a refused spec": linked(cross(pr(20, "CLOSED", SPEC, closed=2))),
    "a refused spec decided again": linked(
        cross(pr(20, "CLOSED", SPEC, closed=2)),
        comments=(TRIAGED, said(verdicts.verdict("implement", ". Anew"), BOT, "NONE", 4)),
    ),
    "a spec by its own repo's name": linked(cross(pr(20, "OPEN", items.spec_pull("o/r#7")))),
    "a spec for another repo's issue": linked(
        cross(pr(20, "OPEN", items.body("Spec for acme/x#7", spec_for="acme/x#7", part_of="#7")))
    ),
    "a spec for another issue": linked(cross(pr(20, "OPEN", items.body("Spec for #8", spec_for="#8", part_of="#7")))),
    "a person's spec line": linked(cross(pr(20, "OPEN", "Spec for #7\n\nPart of #7"))),
    "an outsider's spec": linked(cross(pr(20, "CLOSED", SPEC, by="eve", association="NONE", closed=2))),
    "the app's spec": linked(cross(pr(20, "OPEN", SPEC, by=BOT, association="NONE"))),
    "an untriaged issue's spec": linked(cross(pr(20, "OPEN", SPEC_PART)), comments=()),
    "a check after its part merged": read_check(
        linked(cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=2, closed=2)), body=CHECK)
    ),
    "a check after its spec and part merged": read_check(
        linked(
            cross(pr(20, "MERGED", SPEC, merged=1, closed=1)),
            cross(pr(21, "MERGED", OWN_PART, by=BOT, association="NONE", merged=3, closed=3)),
            body=CHECK,
        )
    ),
    "a person's item with its part merged": linked(
        cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=2, closed=2)),
        comments=(),
        labels=("human",),
    ),
    "a person's item handed, its part merged after": linked(
        cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=2, closed=2)),
        comments=(HANDED,),
        labels=("human",),
    ),
    "a person's item handed after its part merged": linked(
        cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=0, closed=0)),
        comments=(HANDED,),
        labels=("human",),
    ),
    "a person's item handed, its part linked twice": linked(
        by_hand(pr(20, "MERGED", "", merged=2)),
        cross(pr(20, "MERGED", OWN_PART, by=BOT, association="NONE", merged=2, closed=2)),
        comments=(HANDED,),
        labels=("human",),
    ),
    "a person's item with an open closer": linked(cross(pr(20, "OPEN", "Fixes #7")), comments=(), labels=("human",)),
}
STATES = {("o", "r", 21): "OPEN"}
REFUSED_REVERT = {("o", "r", 21): "CLOSED_UNMERGED"}


def classify(node: dict[str, Any], bot: str | None, states: dict[Any, str], pulls: Any = None) -> tuple[str, str]:
    return triage_rules.classify_open(node, "Triage:", "postponed", {**states}, None, REPO, bot, now=NOW, pulls=pulls)


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_pull_requests_read_from_the_facts_as_the_text_reads_them(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    for bot in (None, BOT):  # D-62: whose body is shipmill's own turns on the App, so the read takes it
        facts = item_facts.issue_facts(node, REPO, bot_login=bot)
        kept = round_trip(tmp_path / "shipmill" / str(bot), facts)
        assert kept == facts
        read = item_rules.pulls_read(node, REPO, bot)
        assert item_rules.pulls_rule(facts, bot) == read, bot
        assert item_rules.pulls_rule(kept, bot) == read, bot
        assert item_rules.stack_base(item_rules.pulls_rule(kept, bot)) == item_rules.stack_base(read)
        for states in (STATES, REFUSED_REVERT):
            text = classify(node, bot, states)
            assert classify(node, bot, states, item_rules.pulls_rule(facts, bot)) == text, (bot, states)
            assert classify(node, bot, states, item_rules.pulls_rule(kept, bot)) == text, (bot, states)


def test_the_fixtures_reach_every_state_the_pull_requests_decide() -> None:
    found = {classify(node, bot, states)[0] for node in NODES.values() for bot in (None, BOT) for states in (STATES,)}
    assert found >= PULL_STATES
    assert classify(NODES["a standing revert"], BOT, STATES) == ("BLOCKED", "revert #21 of #20 open")
    assert classify(NODES["a refused spec"], BOT, STATES)[0] == "SPEC_REFUSED"
    assert classify(NODES["the app's draft asking"], BOT, STATES)[0] == "AGENT_DRAFT_HELD"
    assert classify(NODES["a person's item handed, its part merged after"], BOT, STATES) == (
        "STALE_HANDOFF",
        "#20 merged after the hand-off",
    )


def test_the_facts_carry_what_only_the_text_said_before() -> None:
    """Each pull request's link, spec line, author and draft, and a revert's marker"""
    spec = item_facts.issue_facts(NODES["an open spec"], REPO).pulls
    assert spec == (
        item.LinkedPull(
            20,
            item.PullState.OPEN,
            item.PullLink.PART,
            True,
            domain_author.Author("amy", domain_author.Association.OWNER),
        ),
    )
    hand = item_facts.issue_facts(NODES["linked by hand and as a part"], REPO).pulls[0]
    assert hand.link is item.PullLink.WHOLE and hand.merged_at == at(2) and hand.author is not None
    assert hand.author.association is domain_author.Association.OWNER  # the cross-reference's, not the hand link's NONE
    mention = item_facts.issue_facts(NODES["a mention alone"], REPO).pulls[0]
    assert mention.link is None and not mention.spec
    assert item_facts.issue_facts(NODES["another repo's closer"], REPO).pulls == ()
    draft = item_facts.issue_facts(NODES["the app's draft asking"], REPO).pulls[0]
    assert (
        draft.draft
        and "needs-decision" in draft.labels
        and draft.author == domain_author.Author(BOT, domain_author.Association.NONE, True)
    )
    comments = item_facts.issue_facts(NODES["a standing revert"], REPO).comments[:-1]  # less body_read
    marks = [command_marks.reverted_of(r.opening, "o/r") for r in comments]
    assert marks == [None, command_marks.RevertMark(20, 21)]
    below = item_facts.issue_facts(NODES["a revert marked below the first line"], REPO).comments[1]
    assert command_marks.reverted_of(below.opening, "o/r") is None


def test_the_facts_hold_no_text_of_a_pull_request(tmp_path: Path) -> None:
    node = linked(cross(pr(20, "OPEN", "Spec for #7\n\nPart of #7: the secret plan", title="Ship the secret")))
    row = encode(item_facts.issue_facts(node, REPO), T0).row
    stored = json.dumps(row)
    for text in ("secret", "Spec for", "Part of", "Reopened"):
        assert text not in stored
    reverted = encode(item_facts.issue_facts(NODES["a standing revert"], REPO), T0).row
    assert "Reopened" not in json.dumps(reverted)


def test_model_linked_pull_refuses_what_is_no_fact() -> None:
    with pytest.raises(ShipmillError):
        item.LinkedPull(0, item.PullState.OPEN)
    with pytest.raises(ShipmillError):
        item.LinkedPull(1, item.PullState.MERGED, merged_at="yesterday")
    with pytest.raises(ShipmillError):
        command_marks.RevertMark(20, 0)
    twice = (item.LinkedPull(1, item.PullState.OPEN), item.LinkedPull(1, item.PullState.OPEN))
    with pytest.raises(ShipmillError, match="each once"):
        item.ItemFacts(reference.ItemRef("o/r", 7), kind.Kind.ISSUE, pulls=twice)
    with pytest.raises(ShipmillError, match="only an issue"):
        item.ItemFacts(reference.ItemRef("o/r", 7), kind.Kind.PULL, pulls=twice[:1])


def test_the_triage_read_prints_the_states_its_rows_pull_requests_give(tmp_path: Path) -> None:
    """The triage read, as it prints its rows, reads the pull requests its run wrote to the item
    cache: each row read back gives the facts rule the text's pull requests, and the states print"""
    chosen = ("an open closer", "the app's draft", "the app's draft asking", "a merged closer", "no pull request")
    nodes = []
    for n, name in enumerate(chosen, start=1):
        node = json.loads(json.dumps(NODES[name]).replace("#7", f"#{n}"))
        nodes.append({**node, "number": n})
    top = checkout(tmp_path / "clone")
    proc = run_in_checkout(top, nodes, "--bot-login", BOT)
    assert proc.returncode in (0, 1), proc.stderr
    printed = {line["number"]: line["state"] for line in map(json.loads, proc.stdout.splitlines())}
    assert printed == {1: "IN_PROGRESS", 2: "AGENT_DRAFT", 3: "AGENT_DRAFT_HELD", 4: "DONE_NOT_CLOSED", 5: "NEEDS_PR"}
    folder = state_folder(top)
    assert folder is not None
    cache = Cache(folder, NoReads(), lambda: T0, listed_mounts=LOCAL)
    try:
        for node in nodes:
            known = cache.known(reference.ItemRef("o/r", node["number"]))
            assert known is not None
            assert item_rules.pulls_rule(known.facts, BOT) == item_rules.pulls_read(node, REPO, BOT)
    finally:
        cache.close()
