"""Spec 160 part 3d (#2960, slice 3d-5): the pool review's `pool-review`, `pool-run` and
`pool-state` pairs, and the asks' `base-red` and `rule-proposal` pairs, written through
`marker_text.render` and read through `pool_marks` alone (S-160-7). A hand pair of
the pool's kinds is refused by `shipmill gh` (S-160-3, D2); the asks are the session's, which
`marker render` prints (D1). A legacy spelling is unread, so the duplicate a lookup then files once is accepted (D3).
GitHub is a fake and nothing reaches the network"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands._script_retro import proposals
from shipmill.commands.marker_render import render
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import red_base
from shipmill.domain.gate.red_base import OpenItem
from shipmill.domain.items import pool_record
from shipmill.domain.marks import codec, pool_marks, rule_proposal
from shipmill.domain.marks.agent_marker import marked
from shipmill.domain.marks.codec import Malformed
from shipmill.forge import pool_reads
from shipmill.forge.merge_reads import open_item
from shipmill.ops.refusal import Code, Refused

from . import asks
from .pool_world import (
    NOW,
    RECORD,
    REPO,
    Hub,
    dup_forge,
    run_review,
)
from .text_rules import checked

AT = dt.datetime(2026, 12, 13, 9, 0, tzinfo=dt.UTC)


def code_of(raised: pytest.ExceptionInfo[Refused]) -> Code:
    return raised.value.refusals[0].code


# -- the writers write the grammar, and the readers read it alone (S-160-7) ----------------------


def test_s160_7_the_record_opens_with_its_pair_and_reads_back() -> None:
    body = pool_record.body(RECORD, [], "shipmill")
    assert body.startswith("Pool review.\n<!-- shipmill:pool-review -->\n")
    assert pool_marks.is_record(marked(body))
    assert not pool_marks.is_record(body)  # unmarked: a person's prose holds no pair (D-62)
    assert not pool_marks.is_record(marked("<!-- shipmill:pool-review -->\nThe pool review's open proposals"))
    assert not pool_marks.is_record(marked(f"Quoted:\n\n{body}"))  # a pair further down says nothing


def test_s160_7_a_run_comment_opens_with_its_time_and_digests_and_reads_back() -> None:
    text = pool_record.run_comment(AT.replace(second=41), "0f3a9c2e", "1b2c3d4e", 2, ["- a line"])
    assert text.splitlines()[:4] == [
        "Pool run at 2026-12-13 09:00.",
        "<!-- shipmill:pool-run at=2026-12-13T09:00:00Z -->",  # the run's minute, its seconds 00 (D14)
        "Pool state: open 0f3a9c2e, direction 1b2c3d4e.",
        "<!-- shipmill:pool-state open=0f3a9c2e direction=1b2c3d4e -->",
    ]
    assert pool_marks.run(marked(text)) == pool_marks.Run(AT, "0f3a9c2e", "1b2c3d4e")
    # a repo with no direction leaves the key out, in place of `none` (D14)
    plain = pool_record.run_comment(AT, "0f3a9c2e", None, 0, [])
    assert "<!-- shipmill:pool-state open=0f3a9c2e -->" in plain.splitlines()
    assert pool_marks.run(marked(plain)) == pool_marks.Run(AT, "0f3a9c2e", None)


@pytest.mark.parametrize(
    "text",
    [
        "<!-- shipmill:pool-run 2026-12-13T09:00Z -->\n"
        "<!-- shipmill:pool-state open=0f3a9c2e direction=none -->\nPool review run: 0 open proposals.",
        "Pool run at 2026-12-13 09:00.\n<!-- shipmill:pool-run at=2026-12-13T09:00Z -->\nPool review run.",
        "Pool review run: 0 open proposals.\n\n" + pool_record.run_comment(AT, "0f3a9c2e", None, 0, []),
    ],
    ids=["legacy", "a minute for a time", "quoted below prose"],
)
def test_s160_7_a_legacy_or_malformed_run_is_no_run(text: str) -> None:
    assert pool_marks.run(marked(text)) is None


def test_s160_7_a_run_whose_state_pair_is_legacy_reads_its_time_alone() -> None:
    head = pool_record.run_comment(AT, "0f3a9c2e", None, 0, []).split("\n", 2)
    text = f"{head[0]}\n{head[1]}\n<!-- shipmill:pool-state open=0f3a9c2e direction=none -->\nPool review run."
    assert pool_marks.run(marked(text)) == pool_marks.Run(AT)


def test_s160_7_a_run_holds_a_utc_minute_and_digests() -> None:
    for bad in (
        lambda: pool_marks.Run(AT.replace(second=1)),
        lambda: pool_marks.Run(AT.replace(tzinfo=None)),
        lambda: pool_marks.Run(AT, "0F3A9C2E"),
        lambda: pool_marks.Run(AT, None, "0f3a9c2e"),
        lambda: pool_marks.run_pairs(pool_marks.Run(AT)),
    ):
        with pytest.raises(ShipmillError):
            bad()


def test_s160_7_the_record_reader_skips_a_legacy_record_and_a_legacy_run() -> None:
    forge = dup_forge()
    hub = Hub(forge)
    run_review(forge, hub)
    assert forge.record is not None
    record = pool_reads.read_record(REPO, pool_reads.Meter(forge.graphql))
    assert record.number == RECORD and [r.time for r in record.runs] == [NOW]
    assert record.runs[0].direction is None and record.runs[0].open_digest is not None
    # the same run in its legacy spelling is no run
    forge.record_comments[0]["body"] = marked(
        "<!-- shipmill:pool-run 2026-12-13T10:00Z -->\n<!-- shipmill:pool-state open=0f3a9c2e direction=none -->\n"
    )
    assert pool_reads.read_record(REPO, pool_reads.Meter(forge.graphql)).runs == ()
    # D3: a record in its legacy spelling is not found, so the next review opens a second one beside it, once
    forge.record["body"] = marked("<!-- shipmill:pool-review -->\nThe pool review's open proposals")
    assert pool_reads.read_record(REPO, pool_reads.Meter(forge.graphql)).number is None


def test_s160_7_a_base_red_ask_opens_with_its_pair_and_reads_back() -> None:
    assert asks.base_red("main") == "Base branch main is red.\n<!-- shipmill:base-red branch=main -->"
    body = asks.filed(asks.base_red("release/1.2"), "The base is red.")
    assert pool_marks.base_red(body) == "release/1.2"
    assert pool_marks.base_red(f"{asks.base_red('main')}\nUnmarked.") is None  # a person's prose
    assert pool_marks.base_red(asks.filed("<!-- shipmill:base-red main -->", "Legacy.")) is None  # D3


def test_s160_7_the_base_red_lookup_names_only_the_bots_grammar_ask_of_the_branch() -> None:
    bot = "shipmill-demo[bot]"

    def item(number: int, body: str, login: str = bot, **extra: Any) -> OpenItem:
        return open_item({"number": number, "body": body, "user": {"login": login}, **extra})

    items = [
        item(41, asks.filed(asks.base_red("main"), "Asked.")),
        item(42, asks.filed("<!-- shipmill:base-red main -->", "A legacy ask: unread, so one more is filed (D3).")),
        item(43, asks.filed(asks.base_red("main"), "A person's."), login="amy"),
        item(44, asks.filed(asks.base_red("release"), "Another branch.")),
        item(45, asks.filed(asks.base_red("main"), "A pull request."), pull_request={"url": "x"}),
    ]
    assert red_base.asked(items, bot, "main") == (41,)
    assert red_base.asked(items, None, "main") == ()


def test_s160_7_a_rule_proposal_opens_with_its_pair_and_reads_back() -> None:
    head = asks.rule_proposal("41,57", "lint")
    assert (
        head
        == "Rule proposal from pull requests 41, 57, for lint.\n<!-- shipmill:rule-proposal pulls=41,57 place=lint -->"
    )
    assert rule_proposal.rule_proposal(asks.filed(head, "## Rule")) == rule_proposal.RuleProposal((41, 57), "lint")
    assert rule_proposal.rule_proposal(f"{head}\n## Rule") is None  # unmarked: a person's prose
    legacy = "<!-- shipmill:rule-proposal pulls=41,57 place=lint -->"
    assert rule_proposal.rule_proposal(asks.filed(legacy, "## Rule")) is None  # D3
    assert rule_proposal.PLACES == ("lint", "type", "import", "test", "prose")  # D15: a word of five
    with pytest.raises(ShipmillError):
        rule_proposal.RuleProposal((41, 57), "docs")


def test_s160_7_a_rule_proposals_body_file_is_read_as_it_will_be_filed() -> None:
    """Its body has no agent marker until `shipmill gh` files it, so its reader marks it first"""
    head = asks.rule_proposal("41,57", "prose")
    assert rule_proposal.proposal_file(f"{head}\n## Rule\n\nx") == rule_proposal.RuleProposal((41, 57), "prose")
    assert rule_proposal.proposal_file("## Rule\n\nx") is None
    assert rule_proposal.proposal_file(asks.base_red("main") + "\n## Rule") is None  # another kind opens it
    found = rule_proposal.proposal_file(head.replace("place=prose", "place=docs") + "\n## Rule")
    assert isinstance(found, Malformed) and "key place" in found.why
    assert proposals.fault(head.replace("place=prose", "place=docs"), "the pair") is not None


# -- the guard: `shipmill gh` refuses a hand pair of the pool's kinds (S-160-3, D2) ---------------


def read_file(flag: str, path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


@pytest.mark.parametrize("kind", pool_marks.POOL_KINDS)
def test_s160_3_a_hand_pool_pair_is_refused_on_create_and_on_edit(tmp_path: Path, kind: str) -> None:
    pairs = {
        "pool-review": pool_marks.record_pair(),
        "pool-run": pool_marks.run_pairs(pool_marks.Run(AT, "0f3a9c2e")).split("\n")[0:2],
        "pool-state": pool_marks.run_pairs(pool_marks.Run(AT, "0f3a9c2e")).split("\n")[2:4],
    }[kind]
    pair = pairs if isinstance(pairs, str) else "\n".join(pairs)
    body = f"{pair}\n\nWritten by hand."
    with pytest.raises(Refused) as raised:
        checked(["issue", "comment", "41", "-R", REPO, "--body", marked(body)], read=read_file)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    route = f"repos/{REPO}/issues/comments/9"
    args = ["api", "-X", "PATCH", route, "-f", f"body={body}"]
    edit = args
    with pytest.raises(Refused) as raised:  # an edit adding the pair
        checked(edit, was=marked("The comment before."))
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    checked(edit, was=marked(body))  # an edit keeping the pair as it was passes


def test_s160_7_a_malformed_pool_pair_never_reaches_github() -> None:
    hand = "Pool run at 2026-12-13 09:00.\n<!-- shipmill:pool-run at=2026-12-13T09:00Z -->"
    with pytest.raises(Refused) as raised:
        checked(["issue", "comment", "41", "-R", REPO, "--body", marked(hand)])
    assert code_of(raised) is Code.MARKER_MALFORMED


# -- the asks are the session's: `marker render` prints them, and gh passes them (D1) ------------


def test_s160_3_marker_render_prints_the_asks_and_refuses_the_pools_kinds() -> None:
    assert render("base-red", ["branch=main"], REPO) == asks.base_red("main")
    assert render("rule-proposal", ["pulls=41,57", "place=lint"], REPO) == asks.rule_proposal("41,57", "lint")
    with pytest.raises(Refused):
        render("rule-proposal", ["pulls=41,57", "place=docs"], REPO)
    for kind in pool_marks.POOL_KINDS:
        with pytest.raises(Refused) as raised:
            render(kind, [], REPO)
        assert "never by a session" in raised.value.refusals[0].message


@pytest.mark.parametrize("head", [asks.base_red("main"), asks.rule_proposal("41,57", "lint")])
def test_s160_3_a_session_files_its_ask_through_shipmill_gh(head: str) -> None:
    args = ["issue", "create", "-R", REPO, "--title", "t", "--body", marked(f"{head}\nThe ask.")]
    checked(args, read=read_file)
    checked(args)
    legacy = ["issue", "create", "-R", REPO, "--title", "t", "--body", "<!-- shipmill:base-red main -->\nAsk."]
    with pytest.raises(Refused) as raised:  # the legacy spelling no longer passes as written
        checked(legacy)
    assert code_of(raised) is Code.MARKER_MALFORMED


def test_s160_7_marker_text_reads_the_pools_pairs_alike() -> None:
    found = codec.opening(marked(pool_record.run_comment(AT, "0f3a9c2e", "1b2c3d4e", 0, [])), pool_marks.REPO)
    assert [m.kind for m in found if not isinstance(m, Malformed)] == ["pool-run", "pool-state"]
