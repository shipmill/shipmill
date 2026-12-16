"""S-143-8: `shipmill gh` refuses a relay posted by hand, before any token or thread read,
naming its operation: a relay is written by `decision answer`, `decision note`, `decision veto`,
`goal-plan answer`, `project`, or `opportunity`, whose own route posts it. Spec 150 ends the
one exception D-120 kept: a veto relay by hand, a header alone, and a bare-login header are
refused alike (S-150-13), and `decision veto` writes the veto. No test reaches the network:
GitHub is MintApi or ProductApi, gh a Runner, and gh's reads ItemReads"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import question_family
from shipmill.agent_marker import marked
from shipmill.app_gh import BodyEdit, hold_relay_by_operation
from shipmill.cli import main
from shipmill.operations import Code, Refused
from shipmill.question_family import relay_pair

from .test_app import BOT, FakeSigner, key_file
from .test_app_gh import Host, ItemReads, Runner, as_app_1484, checkout, host
from .test_app_token import MintApi
from .test_moves import FakeGh, cli
from .test_product_token import HOME, ProductApi

__all__ = ["host"]  # the fixture, shared with test_app_gh

# a relay as its command writes it, its marker under its visible line (spec 160 section 2)
HEADER = relay_pair("romamo/demo", by="romamo", option=1)
RELAY = f"{HEADER}\n\nRelayed by Claude Code."
VETO_RELAY = f"{relay_pair('romamo/demo', by='romamo', own=True, veto=True)}\n\nInstead: keep the flag as it is"
LEGACY_HEADER = "Decision by `@romamo`, relayed by Claude Code"  # spec 160: prose no reader reads
QUESTION = (  # #1922: with its zone line, as shipmill gh posts a question in a repo with [agents]
    "<!-- shipmill:needs-decision -->\n<!-- shipmill:zone contract-change -->\n"
    "@romamo Decision needed: rename the flag?\n\n1. Rename it\n2. Keep it"
)
DECIDED = (
    "<!-- shipmill:decided zone=contract-change until=2026-12-02T14:00:00Z -->\n"
    "@romamo Decided without waiting: rename the flag"
)
HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'
COMMENTS = "repos/romamo/demo/issues/41/comments"
NO_DECIDED = r"veto relay answers only a decided comment.*D-103.*decision veto 41.*decision answer 41"
REFUSED = r"no needs-decision question.*S-055-5.*question first.*decision answer 41"
BY_OPERATION = r"a relay is written by its operation.*decision answer 41.*decision note 41.*decision veto 41"


def _posting(how: str, body: str) -> list[str]:
    """The args that post body on item 41, given as how says"""
    if how == "issue":
        return ["issue", "comment", "41", "--body", body]
    if how == "pr":
        return ["pr", "comment", "https://github.com/romamo/demo/pull/41", "--body", body]
    if how == "close":
        return ["pr", "close", "41", "--comment", body]
    if how == "issue-close":
        return ["issue", "close", "41", "--comment", body]
    return ["api", COMMENTS, "-f", f"body={body}"]


def _thread_reads(reads: ItemReads) -> list[list[str]]:
    return [argv[1:] for argv in reads.calls if argv[1:3] == ["api", "--paginate"] and "author_association" in argv[-1]]


HOWS = ["issue", "pr", "close", "issue-close", "api"]


@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize(
    "thread",
    [
        [],
        [(BOT, "NONE", QUESTION)],
        [("romamo", "OWNER", QUESTION)],
        [(BOT, "NONE", DECIDED)],  # a decided marker, but the relay is no veto
    ],
    ids=["no-comments", "apps-question", "owners-question", "decided-no-veto"],
)
@pytest.mark.parametrize(
    "body",
    [RELAY, f"{HEADER}\n\nown: rename it", f"{HEADER}\n\n1\n\n<!-- a comment -->"],
    ids=["option", "own", "out-of-grammar"],
)
def test_s143_8_a_relay_by_hand_exits_2_before_any_read(
    tmp_path: Path, host: Host, how: str, thread: list[tuple[str, str, str]], body: str
) -> None:
    reads, runner = ItemReads(thread, kind="Issue"), Runner()
    with pytest.raises(Refused, match=BY_OPERATION) as refused:
        as_app_1484(tmp_path, host, _posting(how, body), reads, runner=runner)
    assert [r.code for r in refused.value.refusals] == [Code.RELAY_BY_OPERATION]
    assert refused.value.refusals[0].source == "S-143-8"
    assert runner.calls == []  # gh never ran
    assert _thread_reads(reads) == []  # and the thread was never read


def test_s143_8_an_edit_that_makes_a_relay_is_refused(tmp_path: Path, host: Host) -> None:
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(Refused, match=r"a relay is written by its operation"):
        as_app_1484(
            tmp_path,
            host,
            ["api", "-X", "PATCH", "repos/romamo/demo/issues/comments/9", "-f", f"body={RELAY}"],
            reads,
            runner=runner,
        )
    assert runner.calls == []


def test_s143_8_a_veto_relay_by_hand_under_a_question_alone_is_refused(tmp_path: Path, host: Host) -> None:
    # S-150-13: a veto relay by hand is refused like any relay, before any read
    reads, runner = ItemReads([("romamo", "OWNER", QUESTION)], kind="Issue"), Runner()
    with pytest.raises(Refused, match=BY_OPERATION) as refused:
        as_app_1484(tmp_path, host, _posting("issue", VETO_RELAY), reads, runner=runner)
    assert [r.code for r in refused.value.refusals] == [Code.RELAY_BY_OPERATION]
    assert (runner.calls, _thread_reads(reads)) == ([], [])


def test_s143_8_a_pull_request_review_comment_edit_is_no_relay() -> None:
    # no relay reader reads a review comment, so only an issue comment's edit can make a relay
    argv = ["api", "-X", "PATCH", "repos/romamo/demo/pulls/comments/9", "-f", f"body={RELAY}"]
    review = BodyEdit("gh api", "romamo/demo", "pulls/comments/9", RELAY, tuple(argv), (), (), True, True)
    hold_relay_by_operation(argv, False, review)
    issue = BodyEdit("gh api", "romamo/demo", "issues/comments/9", RELAY, tuple(argv), (), (), True, True)
    with pytest.raises(Refused, match=r"a relay is written by its operation"):
        hold_relay_by_operation(argv, False, issue)
    shouted = BodyEdit("gh api", "romamo/demo", "Issues/Comments/9", RELAY, tuple(argv), (), (), True, True)
    with pytest.raises(Refused, match=r"a relay is written by its operation"):  # gh api's path in any case
        hold_relay_by_operation(argv, False, shouted)


def test_s143_9_a_relay_by_hand_that_is_no_veto_never_reaches_the_question_hold(tmp_path: Path, host: Host) -> None:
    # a relay marker by hand, no veto, under the item's question: RELAY_BY_OPERATION refuses it
    # before hold_relay_question reads the thread
    reads, runner = ItemReads([("romamo", "OWNER", QUESTION)], kind="Issue"), Runner()
    with pytest.raises(Refused, match=BY_OPERATION) as refused:
        as_app_1484(tmp_path, host, _posting("issue", RELAY), reads, runner=runner)
    assert [r.code for r in refused.value.refusals] == [Code.RELAY_BY_OPERATION]
    assert (runner.calls, _thread_reads(reads)) == ([], [])


def test_s143_9_a_bare_login_header_is_refused_by_relay_by_operation(tmp_path: Path, host: Host) -> None:
    # S-150-13: the bare header meets RELAY_BY_OPERATION (D-61 holds); spec 160 retires it as a
    # relay a reader counts, not this write guard, which keeps a session from posting one by hand
    bare = "Decision by @romamo, relayed by Claude Code"
    for n, body in enumerate((bare, f"{bare}\n\n1", f"{LEGACY_HEADER}\n\n1")):  # with or without an answer line
        runner, where = Runner(), tmp_path / str(n)
        where.mkdir()
        with pytest.raises(Refused) as refused:
            as_app_1484(where, host, _posting("issue", body), ItemReads([], kind="Issue"), runner=runner)
        assert [r.code for r in refused.value.refusals] == [Code.RELAY_BY_OPERATION]
        assert runner.calls == []


def test_s160_24_a_legacy_relay_header_is_no_relay_a_reader_counts() -> None:
    # spec 160: a `Decision by` header with no relay marker is prose no reader reads
    for body in ("Decision by @romamo, relayed by Claude Code\n\n1", f"{LEGACY_HEADER}\n\n1"):
        assert question_family.relay(marked(body), "romamo/demo") is None
        assert not question_family.is_relay(marked(body))


@pytest.mark.parametrize("by", [(BOT, "NONE"), ("romamo", "OWNER")], ids=["app", "owner"])
@pytest.mark.parametrize("answer", ["own: veto keep the flag as it is", "own: veto", "veto: keep it"])
def test_s150_13_a_veto_relay_by_hand_after_a_decided_marker_is_refused(
    tmp_path: Path, host: Host, by: tuple[str, str], answer: str
) -> None:
    reads, runner = ItemReads([(*by, DECIDED)], kind="Issue"), Runner()
    with pytest.raises(Refused, match=BY_OPERATION):
        as_app_1484(tmp_path, host, _posting("issue", f"{HEADER}\n\n{answer}"), reads, runner=runner)
    assert (runner.calls, _thread_reads(reads)) == ([], [])


@pytest.mark.parametrize(
    "thread",
    [[], [("stranger", "NONE", DECIDED)]],
    ids=["no-decided-marker", "outsiders-decided-marker"],
)
def test_1947_a_veto_relay_with_no_trusted_decided_marker_exits_2(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]]
) -> None:
    reads, runner = ItemReads(thread, kind="Issue"), Runner()
    with pytest.raises(Refused, match=BY_OPERATION):
        as_app_1484(tmp_path, host, _posting("issue", VETO_RELAY), reads, runner=runner)
    assert runner.calls == []


@pytest.mark.parametrize(
    "body",
    [
        f"Triage: **feature**.\n\n{HEADER}\n\n1",  # the relay pair doesn't open it
    ],
    ids=["not-first-line"],
)
def test_1947_a_comment_with_no_relayed_answer_reads_no_question(tmp_path: Path, host: Host, body: str) -> None:
    """S-160-3 (D2): a relay pair it doesn't open with reads no question, and is a hand pair of a kind
    no session writes, refused before any read"""
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(Refused, match="a `relay` pair, which `.*decision answer` writes") as raised:
        as_app_1484(tmp_path, host, _posting("issue", body), reads, runner=runner)
    assert [r.code for r in raised.value.refusals] == [Code.WRITER_BY_OPERATION]
    assert (runner.calls, _thread_reads(reads)) == ([], [])


def test_1947_a_status_comment_is_no_relay(tmp_path: Path, host: Host) -> None:
    """A status comment reads no relay; a relay pair in its text is a hand pair all the same (D2)"""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    reads, runner = ItemReads([], kind="Issue"), Runner()
    with pytest.raises(Refused) as raised:
        as_app_1484(tmp_path / "a", host, ["issue", "comment", "41", "--status", "--body", RELAY], reads, runner=runner)
    assert [r.code for r in raised.value.refusals] == [Code.WRITER_BY_OPERATION]
    assert runner.calls == []
    reads = ItemReads([], kind="Issue")
    runner = as_app_1484(
        tmp_path / "b", host, ["issue", "comment", "41", "--status", "--body", "Decision by me."], reads
    )
    assert len(runner.calls) == 1


def _as_host(root: Path, host: Host, args: list[str], reads: ItemReads, runner: Runner) -> int:
    return main(
        ["--repo", str(root), "gh", *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_feed=lambda argv, env, fed: runner(argv, env),
        gh_capture=reads,
    )


def test_s143_8_it_is_refused_as_the_host_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    reads, runner = ItemReads([("romamo", "OWNER", QUESTION)], kind="Issue"), Runner(code=0)
    with pytest.raises(Refused, match=BY_OPERATION):
        _as_host(root, host, _posting("issue", RELAY), reads, runner)
    assert runner.calls == []
    reads = ItemReads([("romamo", "OWNER", DECIDED)], kind="Issue")
    with pytest.raises(Refused, match=BY_OPERATION):  # S-150-13: a veto after a decided marker too
        _as_host(root, host, _posting("issue", VETO_RELAY), reads, runner)
    assert runner.calls == []


@dataclass
class EnvReads(ItemReads):
    """ItemReads that keeps each read's env too, to tell the token it reads with"""

    envs: list[tuple[list[str], dict[str, str]]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.envs.append((list(argv), dict(env)))
        return super().__call__(argv, env)


def _envs(reads: EnvReads) -> list[tuple[list[str], dict[str, str]]]:
    return [(argv, env) for argv, env in reads.envs if argv[1:3] == ["api", "--paginate"]]


def _product(tmp_path: Path, host: Host, reads: EnvReads, runner: Runner, body: str = VETO_RELAY) -> int:
    root = checkout(tmp_path, HOME)
    args = ["--app-key", str(key_file(tmp_path)), "--product", "romamo/api", "issue", "comment", "41", "-b", body]
    return main(
        ["--repo", str(root), "gh", *args],
        api=ProductApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        gh_capture=reads,
    )


def test_s143_8_under_product_a_relay_by_hand_is_refused_before_any_read(tmp_path: Path, host: Host) -> None:
    for n, body in enumerate((RELAY, VETO_RELAY)):  # S-150-13: a veto too
        where = tmp_path / str(n)
        where.mkdir()
        reads, runner = EnvReads([("demo-agent[bot]", "NONE", QUESTION)], kind="Issue"), Runner()
        with pytest.raises(Refused, match=r"a relay is written by its operation"):
            _product(where, host, reads, runner, body)
        assert (runner.calls, _envs(reads)) == ([], [])


def test_1947_a_relay_a_spec_108_command_composed_reads_no_question(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = FakeGh()  # #7 carries no comments, so no needs-decision question
    assert cli(root, host, gh, "focus") == 0
    comment_reads = [call for call in gh.calls if call[:2] == ["api", "--paginate"] and call[2].endswith("/comments")]
    assert len(comment_reads) == 1  # the move's own read of its item, none by shipmill gh
    assert [call[:2] for call in gh.calls if call[0] == "issue"] == [["issue", "comment"], ["issue", "edit"]]
    with pytest.raises(Refused, match=r"a relay is written by its operation.*decision answer 7"):  # by hand
        main(
            ["--repo", str(root), "gh", "issue", "comment", "7", "--body", f"{HEADER}\n\nfocus"],
            api=MintApi(),
            signer=FakeSigner(),
            environ=host.env(),
            home=host.home,
            gh_capture=gh,
        )
