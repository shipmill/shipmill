"""#1312: `shipmill gh issue|pr edit` as the App adds the needs-decision label only to an item
whose newest question nothing answers, relays, or withdraws yet (#1331), and removes it only once a
person's reply, a counted relay (D-93), or a withdrawn marker follows the newest question. No test
reaches the network: gh is a Runner, the comments read a Comments fake, GitHub MintApi, and
openssl FakeSigner"""

import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import LabelName
from shipmill.domain.marks import question_family
from shipmill.domain.marks.agent_marker import PAIR
from shipmill.forge.gh_text import text_call
from shipmill.ops.label_move import WITHDRAWN as WITHDRAWN_PAIR

from . import threads
from .conftest import guarded_home
from .gh_main import main
from .test_agent_marker import HOST_IDENTITY
from .test_app import BOT, REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, Runner, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .text_rules import unread


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


AGENT = f"\n\n{PAIR}"
ASKS = question_family.pair("needs-decision", zone="contract-change", to="romamo")
QUESTION = (
    f"{ASKS}\n@romamo Decision needed: rename the flag?\n\n"
    f"1. Rename it (recommended): clearer\n2. Keep it: no churn{AGENT}"
)
# spec 160: the legacy first line is no marker, so a body opening with it is no question
LEGACY_QUESTION = f"<!-- shipmill:needs-decision -->\n@romamo Decision needed: rename the flag?{AGENT}"
MAINTAINER = "romamo"


def relay_of(**keys: object) -> str:
    """The App's relay as `shipmill decision answer` writes it: its relay marker naming romamo
    (spec 160 section 2), then prose no reader reads"""
    return f"{question_family.relay_pair(REPO, by=MAINTAINER, **keys)}\n\nRelayed by Claude Code.{AGENT}"


COUNTED = relay_of(option=1)
REFUSED = relay_of(option=1, refused="format")  # a relay its marker says isn't counted
# spec 160 section 6: the legacy relay is prose no reader reads, so it answers nothing
LEGACY_RELAY = f"Decision by `@romamo`, relayed by Claude Code\n\nAnswered in the session: 1{AGENT}"
WITHDRAWN = f"{WITHDRAWN_PAIR}\nNo longer needed: the flag went with #12.{AGENT}"
# #1340: a person asked after the App, through `shipmill decision ask` as themself, so the newest
# question is the person's, and the relay answers it
ASKED_BY_PERSON = [(BOT, "NONE", QUESTION), (MAINTAINER, "OWNER", QUESTION)]


@dataclass
class Comments:
    """Stands in for the gh that reads an item's comments: records each argv and env, and
    prints each (login, association, body) as the jq filter would, one JSON line each; the item
    itself is an issue"""

    thread: list[tuple[str, str, str]] = field(default_factory=list)
    code: int = 0
    calls: list[tuple[list[str], dict[str, str]]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        self.calls.append((list(argv), dict(env)))
        if argv[2].endswith("/issues/41"):
            return self.code, threads.rest_item(41)
        return self.code, threads.rest_thread(self.thread, BOT, repo=REPO)  # each reply read as a session reads it


def gh(root: Path, args: list[str], host: Host, comments: Comments, key: Path | None) -> Runner:
    runner = Runner()
    leading = [] if key is None else ["--app-key", str(key)]
    code = main(
        ["--repo", str(root), "gh", *leading, *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_runner=runner,
        stdin=io.StringIO(""),
        gh_capture=comments,
    )
    assert code == 7
    return runner


def as_app(tmp_path: Path, args: list[str], host: Host, thread: list[tuple[str, str, str]]) -> Runner:
    """args through shipmill gh as the App; gh ran them as given, after one read of the item and
    its comments"""
    comments = Comments(thread)
    runner = gh(checkout(tmp_path, WITH_APP), args, host, comments, key_file(tmp_path))
    [(read, read_env)] = [(argv, env) for argv, env in comments.calls if "--paginate" in argv]
    [(argv, env)] = runner.calls
    assert read[1:4] == ["api", "--paginate", f"repos/{REPO}/issues/{args[2]}/comments"]
    assert argv[1:] == args
    assert read_env == env and env["GH_TOKEN"].startswith("token-")  # the App's token reads and writes
    return runner


def refused_as_app(
    tmp_path: Path, args: list[str], host: Host, thread: list[tuple[str, str, str]], match: str, code: int = 0
) -> None:
    """exit 2 (cli.run prints a ReleaseError and exits 2), gh never ran"""
    comments = Comments(thread, code)
    runner = Runner()
    with pytest.raises(ShipmillError, match=match):
        main(
            ["--repo", str(checkout(tmp_path, WITH_APP)), "gh", "--app-key", str(key_file(tmp_path)), *args],
            api=MintApi(),
            signer=FakeSigner(),
            environ=host.env(),
            home=host.home,
            gh_runner=runner,
            stdin=io.StringIO(""),
            gh_capture=comments,
        )
    assert runner.calls == []


ADD = ["issue", "edit", "41", "--add-label", "needs-decision"]
REMOVE = ["issue", "edit", "41", "--remove-label", "needs-decision"]


# -- adding the label --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "thread",
    [
        [(BOT, "NONE", QUESTION)],
        [(MAINTAINER, "OWNER", QUESTION)],  # a trusted person's question
    ],
    ids=["app", "trusted"],
)
def test_1312_adding_the_label_to_an_item_with_a_question_runs(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]]
) -> None:
    as_app(tmp_path, ADD, host, thread)


REASK = QUESTION.replace(
    f"{ASKS}\n", f"{ASKS}\n{question_family.pair('relay-refused', reason='format')}\nRelay not counted: format\n"
)


@pytest.mark.parametrize(
    "thread",
    [
        [(BOT, "NONE", QUESTION), (MAINTAINER, "OWNER", "1"), (BOT, "NONE", QUESTION)],  # asked again after an answer
        [(BOT, "NONE", QUESTION), (BOT, "NONE", REFUSED), (BOT, "NONE", REASK)],  # the re-ask after an uncounted relay
        [(BOT, "NONE", QUESTION), (BOT, "NONE", "Still looking into it")],  # the App's own note answers nothing
        [(BOT, "NONE", QUESTION), ("mallory", "NONE", "1")],  # an outsider's reply answers nothing
    ],
    ids=["asked-again", "re-ask", "own-note", "outsider"],
)
def test_1331_adding_the_label_while_the_newest_question_waits_runs(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]]
) -> None:
    as_app(tmp_path, ADD, host, thread)


@pytest.mark.parametrize(
    ("thread", "found"),
    [
        ([(BOT, "NONE", QUESTION), (MAINTAINER, "OWNER", "1")], "a person's reply"),
        ([(MAINTAINER, "OWNER", QUESTION), (MAINTAINER, "MEMBER", "Keep it")], "a person's reply"),
        ([(BOT, "NONE", QUESTION), (BOT, "NONE", COUNTED)], "a relay"),
        ([(BOT, "NONE", QUESTION), (BOT, "NONE", REFUSED)], "a relay"),  # D-93: the re-ask comes first
        ([(BOT, "NONE", QUESTION), (BOT, "NONE", WITHDRAWN)], "a withdrawn marker"),
        ([(MAINTAINER, "OWNER", QUESTION), (MAINTAINER, "MEMBER", WITHDRAWN)], "a withdrawn marker"),
        ([*ASKED_BY_PERSON, (BOT, "NONE", COUNTED)], "a relay"),  # #1340
        ([*ASKED_BY_PERSON, (BOT, "NONE", REFUSED)], "a relay"),  # #1340
    ],
    ids=[
        "answered",
        "answered-trusted",
        "relayed",
        "relay-not-counted",
        "withdrawn-app",
        "withdrawn-trusted",
        "relayed-to-person",
        "relay-to-person-not-counted",
    ],
)
def test_1331_adding_the_label_after_its_question_was_answered_exits_2(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]], found: str
) -> None:
    refused_as_app(
        tmp_path,
        ADD,
        host,
        thread,
        f"after .*newest needs-decision question, {found} came.*decision ask 41.*adds the label",  # spec 150
    )


def test_1331_adding_and_removing_after_an_uncounted_relay_names_both(tmp_path: Path, host: Host) -> None:
    thread = [(BOT, "NONE", QUESTION), (BOT, "NONE", REFUSED)]
    both = ["issue", "edit", "41", "--add-label", "needs-decision", "--remove-label", "needs-decision"]
    refused_as_app(tmp_path, both, host, thread, r"(?s)--add-label .*a relay came.*\n.*--remove-label .*isn't counted")


@pytest.mark.parametrize(
    "args",
    [
        ADD,
        ["issue", "edit", "41", "--add-label", "bug,needs-decision"],
        ["pr", "edit", "41", "--add-label=Needs-Decision"],
    ],
    ids=["alone", "comma-list", "pr-any-case"],
)
@pytest.mark.parametrize(
    "thread",
    [
        [],
        [(MAINTAINER, "OWNER", "Please look at this")],
        [("mallory", "NONE", QUESTION)],  # an outsider's marker is no question
        [(BOT, "NONE", LEGACY_QUESTION)],  # spec 160: a legacy first line is no marker
        [(MAINTAINER, "OWNER", QUESTION.removesuffix(AGENT))],  # a person's text holds no marker (D-62)
        # spec 160: only the pair that opens shipmill's text says what it is; one past prose is quoted
        [(BOT, "NONE", f"Triage: clarify\n\n{QUESTION}")],
        [(BOT, "NONE", f"The question reads:\n```\n{QUESTION.removesuffix(AGENT)}\n```{AGENT}")],
    ],
    ids=["none", "no-marker", "outsider", "legacy", "person-text", "past-the-first-line", "fenced-quote"],
)
def test_1312_adding_the_label_without_a_question_exits_2(
    tmp_path: Path, host: Host, args: list[str], thread: list[tuple[str, str, str]]
) -> None:
    refused_as_app(tmp_path, args, host, thread, "carries no needs-decision question.*decision ask 41.*adds the label")


# -- removing the label ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "thread",
    [
        [(BOT, "NONE", QUESTION), (MAINTAINER, "OWNER", "1")],  # a trusted answer
        [(BOT, "NONE", QUESTION), (MAINTAINER, "COLLABORATOR", "Keep it, but document it")],
        [(BOT, "NONE", QUESTION), (BOT, "NONE", COUNTED)],  # a relay in the grammar
        [(BOT, "NONE", QUESTION), (BOT, "NONE", WITHDRAWN)],  # the App takes it back
        [(MAINTAINER, "OWNER", QUESTION), (MAINTAINER, "MEMBER", WITHDRAWN)],  # a trusted author takes it back
        [*ASKED_BY_PERSON, (BOT, "NONE", COUNTED)],  # #1340: a relay answering a person's question
    ],
    ids=["answer", "own-words", "relay", "withdrawn-app", "withdrawn-trusted", "relay-to-person"],
)
def test_1312_removing_the_label_after_a_settled_question_runs(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]]
) -> None:
    as_app(tmp_path, REMOVE, host, thread)


def test_1312_the_gates_take_up_of_an_answer_on_a_pull_request_runs(tmp_path: Path, host: Host) -> None:
    """DECIDED: the session that takes up the answer removes the label before it acts"""
    as_app(
        tmp_path,
        ["pr", "edit", "41", "--remove-label", "needs-decision"],
        host,
        [(BOT, "NONE", QUESTION), (MAINTAINER, "OWNER", "2")],
    )


@pytest.mark.parametrize(
    "thread",
    [
        [(BOT, "NONE", QUESTION)],  # nothing after it
        [(BOT, "NONE", QUESTION), ("mallory", "NONE", "1")],  # an outsider's reply
        [(BOT, "NONE", QUESTION), (MAINTAINER, "OWNER", f"1{AGENT}")],  # a trusted login's agent text
        [(BOT, "NONE", QUESTION), ("mallory", "NONE", WITHDRAWN)],  # an outsider's withdrawn marker
        # spec 160: a legacy withdrawn line is no marker
        [(BOT, "NONE", QUESTION), (BOT, "NONE", f"<!-- shipmill:withdrawn -->\nNo longer needed.{AGENT}")],
        [(MAINTAINER, "OWNER", "1"), (BOT, "NONE", QUESTION)],  # answered before it was asked again
        [(BOT, "NONE", QUESTION), (BOT, "NONE", COUNTED), (BOT, "NONE", QUESTION)],
        [(BOT, "NONE", QUESTION), (BOT, "NONE", LEGACY_RELAY)],
        # spec 160: a withdrawn pair past prose, as a comment quotes it, takes nothing back
        [(BOT, "NONE", QUESTION), (BOT, "NONE", f"Triage: done\n{WITHDRAWN}")],
        [(BOT, "NONE", QUESTION), (BOT, "NONE", f"It reads:\n```\n{WITHDRAWN_PAIR}\n```{AGENT}")],
    ],
    ids=[
        "none",
        "outsider",
        "agent-marked",
        "outsider-withdrawn",
        "legacy-withdrawn",
        "old-answer",
        "old-relay",
        "legacy-relay",
        "past-first-line",
        "fenced-quote",
    ],
)
def test_1312_removing_the_label_with_nothing_settling_the_question_exits_2(
    tmp_path: Path, host: Host, thread: list[tuple[str, str, str]]
) -> None:
    shown = re.escape(WITHDRAWN_PAIR.replace("\n", " / "))
    refused_as_app(tmp_path, REMOVE, host, thread, f"nothing answers it.*writes its relay marker.*`{shown}`")


@pytest.mark.parametrize(
    "asked",
    [[(BOT, "NONE", QUESTION)], ASKED_BY_PERSON],
    ids=["app", "person"],  # #1340: a person's question asked after the App's
)
def test_1312_removing_the_label_after_a_relay_out_of_its_grammar_exits_2(
    tmp_path: Path, host: Host, asked: list[tuple[str, str, str]]
) -> None:
    thread = [*asked, (BOT, "NONE", REFUSED)]
    refused_as_app(tmp_path, REMOVE, host, thread, r"its relay isn't counted \(relay not counted: format, D-93\)")


def test_1312_removing_the_label_from_an_item_a_person_parked_exits_2(tmp_path: Path, host: Host) -> None:
    thread = [(MAINTAINER, "OWNER", "Parking this until the release")]
    refused_as_app(tmp_path, REMOVE, host, thread, "a person labelled it by hand to park it")


def test_1312_comments_that_cant_be_read_refuse_the_edit(tmp_path: Path, host: Host) -> None:
    refused_as_app(tmp_path, ADD, host, [], "issues/41 exited 1, so the write didn't run", code=1)


# -- every other edit, and other identities ------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "edit", "41", "--add-label", "ready"],
        ["issue", "edit", "41", "--remove-label", "needs-decision-later"],
        ["issue", "comment", "41", "--body", "needs-decision"],
        ["issue", "edit", "41", "--add-label", "needs-decision", "--help"],
    ],
)
def test_1312_other_edits_read_nothing(args: list[str]) -> None:
    call = text_call(args, REPO, unread)
    moved = None if call is None else call.write.labels
    assert moved is None or LabelName("needs-decision") not in (*moved.adds, *moved.removes)


def test_1312_as_the_host_the_label_moves_unread(tmp_path: Path, host: Host) -> None:
    """Without the App no bot login tells its questions and relays, so nothing is checked"""
    comments = Comments()
    runner = gh(checkout(tmp_path, HOST_IDENTITY), REMOVE, host, comments, None)
    assert comments.calls == [] and runner.calls[0][0][1:] == REMOVE


@pytest.mark.parametrize(
    ("args", "edit"),
    [
        (ADD, ("gh issue edit", REPO, 41, True, False)),
        (
            ["pr", "edit", "https://github.com/o/r/pull/7", "--remove-label", "x, needs-decision"],
            ("gh pr edit", "o/r", 7, False, True),
        ),
        (
            [
                "issue",
                "edit",
                "https://github.com/o/r/issues/9",
                "--add-label",
                "needs-decision",
                "--remove-label",
                "needs-decision",
            ],
            ("gh issue edit", "o/r", 9, True, True),
        ),
    ],
)
def test_1312_the_edit_names_its_item_and_the_way_the_label_goes(
    args: list[str], edit: tuple[str, str, int, bool, bool]
) -> None:
    call = text_call(args, REPO, unread)
    assert call is not None and call.write.labels is not None
    label, moved, ref = LabelName("needs-decision"), call.write.labels, call.write.one("the question")
    assert (call.write.what, str(ref.repo), ref.number, label in moved.adds, label in moved.removes) == edit


@pytest.mark.parametrize("targets", [[], ["41", "42"], ["main"]])
def test_1312_an_edit_naming_no_one_item_exits_2(tmp_path: Path, host: Host, targets: list[str]) -> None:
    refused_as_app(
        tmp_path,
        ["issue", "edit", *targets, "--add-label", "needs-decision"],
        host,
        [],
        "one issue by its number or URL",
    )
