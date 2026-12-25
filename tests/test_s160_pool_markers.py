"""Spec 160 part 3d (#2960, slice 3d-5): the pool review's `pool-review`, `pool-run` and
`pool-state` pairs, and the asks' `base-red` and `rule-proposal` pairs, written through
`marker_text.render` and read through `pool_marks` alone (S-160-7). The pool's writes pass
`shipmill gh`'s guards on its own route, on create and on every later edit, and a hand pair of
its kinds is refused (S-160-3, D2); the asks are the session's, which `marker render` prints (D1).
A legacy spelling is unread, so the duplicate a lookup then files once is accepted (D3).
GitHub is a fake and nothing reaches the network"""

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli, marker_text, pool
from shipmill.agent_marker import marked
from shipmill.app_gh import (
    NO_PAIRS,
    ComposedPairs,
    body_edit,
    hold_edit_by_operation,
    hold_malformed_markers,
    hold_record_by_operation,
    hold_writer_by_operation,
    marked_args,
)
from shipmill.commands._script_retro import proposals
from shipmill.commands.marker_render import render
from shipmill.domain.gate import red_base
from shipmill.domain.gate.red_base import OpenItem
from shipmill.domain.items import pool_record
from shipmill.domain.marks import pool_marks, rule_proposal
from shipmill.errors import ReleaseError
from shipmill.forge import pool_reads
from shipmill.forge.merge_reads import open_item
from shipmill.model import Malformed
from shipmill.operations import Code, Refused

from . import asks
from .test_pool import (
    NOW,
    RECORD,
    REPO,
    Forge,
    Hub,
    cluster_forge,
    dup_forge,
    dup_id,
    propose,
    reader,
    run_review,
    settings,
    touch,
)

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
        with pytest.raises(ReleaseError):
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
    with pytest.raises(ReleaseError):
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


# -- the guard: the pool's own route passes on create and every later edit (S-160-3, D2) --------


def read_file(flag: str, path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


class GuardedHub(Hub):
    """test_pool's Hub, each write first through `shipmill gh`'s guards as `_PoolHub` makes it:
    the same gh args, its body in a file, on the pool's own route (composed) or a hand one"""

    def __init__(self, forge: Forge, folder: Path, composed: ComposedPairs) -> None:
        super().__init__(forge)
        self.folder = folder
        self.composed = composed
        self.guarded: list[str] = []

    def guard(self, text: str, argv: list[str], current: str | None) -> None:
        file = self.folder / f"body-{len(self.guarded)}.md"
        file.write_text(text, encoding="utf-8")
        args = [part.replace("{file}", str(file)) for part in argv]
        edit = body_edit(args, read_file)
        args = marked_args(args, read_file, {}, operation=True) if edit is None else args  # S-165-2: no filed pair
        hold_record_by_operation(args, True, edit)
        hold_writer_by_operation(args, self.composed, read_file)
        hold_malformed_markers(args, edit)
        if edit is not None:
            assert current is not None, argv
            hold_edit_by_operation(edit, current, composed_record=True, composed=self.composed)
        self.guarded.append(" ".join(argv[:2]))

    def open_issue(self, title: str, text: str, label: str) -> int:
        argv = ["issue", "create", "-R", REPO, "--title", title, "--body-file", "{file}", "--label", label]
        self.guard(text, argv, None)
        return super().open_issue(title, text, label)

    def edit_body(self, number: int, text: str) -> None:
        assert self.forge.record is not None
        self.guard(text, ["issue", "edit", str(number), "-R", REPO, "--body-file", "{file}"], self.forge.record["body"])
        super().edit_body(number, text)

    def comment(self, number: int, text: str) -> str:
        self.guard(text, ["issue", "comment", str(number), "-R", REPO, "--body-file", "{file}"], None)
        return super().comment(number, text)

    def edit_comment(self, comment_id: str, text: str) -> None:
        current = next(c["body"] for c in self.forge.record_comments if str(c["databaseId"]) == comment_id)
        route = f"repos/{REPO}/issues/comments/{comment_id}"
        self.guard(text, ["api", "--silent", "-X", "PATCH", route, "-F", "body=@{file}"], current)
        super().edit_comment(comment_id, text)


def test_s160_3_the_pool_review_passes_on_create_and_on_every_later_edit(tmp_path: Path) -> None:
    forge = dup_forge()
    hub = GuardedHub(forge, tmp_path, cli.POOL_PAIRS)
    run_review(forge, hub)  # opens the record, writes its number into its body, posts the first run
    assert hub.guarded == ["issue create", "issue edit", "issue comment"]
    touch(forge, 1)
    run_review(forge, hub)  # rewrites the record's body, posts a second run with new digests
    assert hub.guarded[3:] == ["issue edit", "issue comment"]
    taken = pool.take(settings(verdict="act"), reader(forge), hub, dup_id(), False)
    assert taken["record"] == RECORD
    # the take rewrites the body, edits the newest run comment, its pool-run and pool-state pairs
    # kept as they were, and posts its decided comment on the duplicate it closes
    assert hub.guarded[5:] == ["issue edit", "api --silent", "issue comment"]
    assert pool_marks.run(forge.record_comments[-1]["body"]) is not None


def test_s160_3_pool_propose_edits_the_run_comment_through_the_guard(tmp_path: Path) -> None:
    forge = cluster_forge()
    hub = GuardedHub(forge, tmp_path, cli.POOL_PAIRS)
    run_review(forge, hub)
    propose(forge, hub, "1", "2")
    assert hub.guarded[-2:] == ["issue edit", "api --silent"]


def test_s160_3_the_same_pool_writes_off_its_route_are_refused(tmp_path: Path) -> None:
    forge = dup_forge()
    with pytest.raises(Refused) as raised:
        run_review(forge, GuardedHub(forge, tmp_path, NO_PAIRS))
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    message = raised.value.refusals[0].message
    assert "a `pool-review` pair, which `" in message and " pool review` writes" in message
    assert forge.record is None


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
        hold_writer_by_operation(["issue", "comment", "41", "-R", REPO, "--body", marked(body)], NO_PAIRS, read_file)
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    route = f"repos/{REPO}/issues/comments/9"
    args = ["api", "-X", "PATCH", route, "-f", f"body={body}"]
    edit = body_edit(args, read_file)
    assert edit is not None
    with pytest.raises(Refused) as raised:  # an edit adding the pair
        hold_edit_by_operation(edit, marked("The comment before."))
    assert code_of(raised) is Code.WRITER_BY_OPERATION
    hold_edit_by_operation(edit, marked(body))  # an edit keeping the pair as it was passes
    hold_edit_by_operation(edit, marked("The comment before."), composed=cli.POOL_PAIRS)  # the pool's own


def test_s160_7_a_malformed_pool_pair_never_reaches_github() -> None:
    hand = "Pool run at 2026-12-13 09:00.\n<!-- shipmill:pool-run at=2026-12-13T09:00Z -->"
    with pytest.raises(Refused) as raised:
        hold_malformed_markers(["issue", "comment", "41", "-R", REPO, "--body", marked(hand)])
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
    hold_writer_by_operation(args, NO_PAIRS, read_file)
    hold_malformed_markers(args)
    legacy = ["issue", "create", "-R", REPO, "--title", "t", "--body", "<!-- shipmill:base-red main -->\nAsk."]
    with pytest.raises(Refused) as raised:  # the legacy spelling no longer passes as written
        hold_malformed_markers(legacy)
    assert code_of(raised) is Code.MARKER_MALFORMED


def test_s160_7_marker_text_reads_the_pools_pairs_alike() -> None:
    found = marker_text.opening(marked(pool_record.run_comment(AT, "0f3a9c2e", "1b2c3d4e", 0, [])), pool_marks.REPO)
    assert [m.kind for m in found if not isinstance(m, Malformed)] == ["pool-run", "pool-state"]
