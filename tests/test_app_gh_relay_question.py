"""#1947: `shipmill gh` refuses a relayed answer on an item that carries no needs-decision
question for it to answer, since pr_gate.py counts only an answer after its question (S-055-5)
and the gate would ask again. A veto relay after a decided marker answers that decision (D-103),
and the relay a command of specs 107 and 108 composed goes through its own route. No test
reaches the network: GitHub is MintApi or ProductApi, gh a Runner, and gh's reads ItemReads"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.errors import ReleaseError
from shipmill.operations import Code, Refused

from .test_app import BOT, FakeSigner, key_file
from .test_app_gh import Host, ItemReads, Runner, as_app_1484, checkout, host
from .test_app_token import MintApi
from .test_moves import FakeGh, cli
from .test_product_token import HOME, ProductApi

__all__ = ["host"]  # the fixture, shared with test_app_gh

HEADER = "Decision by `@romamo`, relayed by Claude Code"
RELAY = f"{HEADER}\n\nAnswered in the session: 1"
VETO_RELAY = f"{HEADER}\n\nown: veto keep the flag as it is"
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
# spec 143: only a veto relay reaches the question's read; it names `decision veto` and `decision note`
REFUSED = r"no decided comment.*no needs-decision question.*S-055-5.*decision veto 41.*decision note 41"
BY_OPERATION = r"relay composed by hand.*decision answer 41"


def _posting(how: str, body: str) -> list[str]:
    """The args that post body on item 41, given as how says"""
    if how == "issue":
        return ["issue", "comment", "41", "--body", body]
    if how == "pr":
        return ["pr", "comment", "https://github.com/romamo/demo/pull/41", "--body", body]
    if how == "close":
        return ["pr", "close", "41", "--comment", body]
    return ["api", COMMENTS, "-f", f"body={body}"]


def _thread_reads(reads: ItemReads) -> list[list[str]]:
    return [argv[1:] for argv in reads.calls if argv[1:3] == ["api", "--paginate"] and "author_association" in argv[-1]]


HOWS = ["issue", "pr", "close", "api"]


@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize(
    "thread",
    [
        [],
        [("stranger", "NONE", QUESTION)],  # an outsider's marker is no question (#184)
        [(BOT, "NONE", "Triage: **implement**.")],
        [(BOT, "NONE", DECIDED)],  # a decided marker, but the relay is no veto
    ],
    ids=["no-comments", "outsiders-question", "triage-only", "decided-no-veto"],
)
def test_1947_a_relay_on_an_item_with_no_question_exits_2_before_gh(
    tmp_path: Path, host: Host, how: str, thread: list[tuple[str, str, str]]
) -> None:
    # spec 143: a relay composed by hand ends at RELAY_BY_OPERATION, before the thread is read
    reads, runner = ItemReads(thread, kind="Issue"), Runner()
    with pytest.raises(Refused, match=BY_OPERATION) as raised:
        as_app_1484(tmp_path, host, _posting(how, RELAY), reads, runner=runner)
    assert raised.value.codes == [Code.RELAY_BY_OPERATION]
    assert runner.calls == []  # gh never ran
    assert _thread_reads(reads) == []  # and no read of the thread


@pytest.mark.parametrize("how", HOWS)
@pytest.mark.parametrize(
    "thread",
    [
        [(BOT, "NONE", QUESTION)],
        [("romamo", "OWNER", QUESTION)],
        [(BOT, "NONE", QUESTION), (BOT, "NONE", RELAY)],  # relayed again under the same question
    ],
    ids=["apps-question", "owners-question", "relayed-again"],
)
def test_1947_a_relay_after_its_question_is_written_by_its_operation(
    tmp_path: Path, host: Host, how: str, thread: list[tuple[str, str, str]]
) -> None:
    # spec 143: under its question too, `decision answer` writes the relay, not a hand
    reads, runner = ItemReads(thread, kind="Issue"), Runner()
    (tmp_path / "hand").mkdir()
    with pytest.raises(Refused, match=BY_OPERATION):
        as_app_1484(tmp_path / "hand", host, _posting(how, RELAY), reads, runner=runner)
    assert runner.calls == []
    (tmp_path / "veto").mkdir()
    runner = as_app_1484(tmp_path / "veto", host, _posting(how, VETO_RELAY), ItemReads(thread, kind="Issue"))
    assert len(runner.calls) == 1  # a veto relay under its question still posts


@pytest.mark.parametrize("by", [(BOT, "NONE"), ("romamo", "OWNER")], ids=["app", "owner"])
@pytest.mark.parametrize("answer", ["own: veto keep the flag as it is", "own: veto", "veto: keep it"])
def test_1947_d103_a_veto_relay_after_a_decided_marker_posts(
    tmp_path: Path, host: Host, by: tuple[str, str], answer: str
) -> None:
    reads = ItemReads([(*by, DECIDED)], kind="Issue")
    runner = as_app_1484(tmp_path, host, _posting("issue", f"{HEADER}\n\n{answer}"), reads)
    assert len(runner.calls) == 1


@pytest.mark.parametrize(
    "thread",
    [[], [("stranger", "NONE", DECIDED)]],
    ids=["no-decided-marker", "outsiders-decided-marker"],
)
def test_1947_a_veto_relay_with_no_trusted_decided_marker_exits_2(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]]
) -> None:
    reads, runner = ItemReads(thread, kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=REFUSED):
        as_app_1484(tmp_path, host, _posting("issue", VETO_RELAY), reads, runner=runner)
    assert runner.calls == []


@pytest.mark.parametrize(
    "body",
    [
        HEADER,  # a header alone answers nothing
        "Triage: **implement**.\n\nDecision by `@romamo`, relayed by Claude Code\n\n1",  # its first line isn't one
    ],
    ids=["header-only", "not-first-line"],
)
def test_1947_a_comment_with_no_relayed_answer_reads_no_question(tmp_path: Path, host: Host, body: str) -> None:
    reads = ItemReads([], kind="Issue")
    runner = as_app_1484(tmp_path, host, _posting("issue", body), reads)
    assert (len(runner.calls), _thread_reads(reads)) == (1, [])


def test_1947_a_status_comment_is_no_relay(tmp_path: Path, host: Host) -> None:
    reads = ItemReads([], kind="Issue")
    runner = as_app_1484(tmp_path, host, ["issue", "comment", "41", "--status", "--body", RELAY], reads)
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


def test_1947_it_is_refused_as_the_host_too(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    reads, runner = ItemReads([], kind="Issue"), Runner(code=0)
    with pytest.raises(ReleaseError, match=REFUSED):
        _as_host(root, host, _posting("issue", VETO_RELAY), reads, runner)
    assert runner.calls == []
    reads = ItemReads([("romamo", "OWNER", DECIDED)], kind="Issue")
    assert _as_host(root, host, _posting("issue", VETO_RELAY), reads, runner) == 0
    assert len(runner.calls) == 1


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


def test_1947_under_product_it_reads_the_thread_with_the_product_token(tmp_path: Path, host: Host) -> None:
    reads, runner = EnvReads([], kind="Issue"), Runner()
    with pytest.raises(ReleaseError, match=r"romamo/api#41 carries no decided comment"):
        _product(tmp_path, host, reads, runner)
    assert runner.calls == []
    [(argv, env)] = _envs(reads)
    assert argv[1:4] == ["api", "--paginate", "repos/romamo/api/issues/41/comments"]
    assert (env["GH_TOKEN"], env["GH_REPO"]) == ("token-1", "romamo/api")


def test_1947_under_product_a_relay_after_the_apps_question_posts_with_the_same_token(
    tmp_path: Path, host: Host
) -> None:
    reads = EnvReads([("demo-agent[bot]", "NONE", DECIDED)], kind="Issue")
    runner = Runner()
    assert _product(tmp_path, host, reads, runner) == 7
    [(_, written)] = runner.calls
    [(_, read)] = _envs(reads)
    assert read == written and read["GH_TOKEN"] == "token-1"


def test_1947_a_relay_a_spec_108_command_composed_reads_no_question(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, HOST_CONFIG)
    gh = FakeGh()  # #7 carries no comments, so no needs-decision question
    assert cli(root, host, gh, "focus") == 0
    comment_reads = [call for call in gh.calls if call[:2] == ["api", "--paginate"] and call[2].endswith("/comments")]
    assert len(comment_reads) == 1  # the move's own read of its item, none by shipmill gh
    assert [call[:2] for call in gh.calls if call[0] == "issue"] == [["issue", "comment"], ["issue", "edit"]]
    with pytest.raises(Refused, match=r"relay composed by hand.*project <move> 7"):  # the same relay by hand
        main(
            ["--repo", str(root), "gh", "issue", "comment", "7", "--body", f"{HEADER}\n\nfocus"],
            api=MintApi(),
            signer=FakeSigner(),
            environ=host.env(),
            home=host.home,
            gh_capture=gh,
        )
