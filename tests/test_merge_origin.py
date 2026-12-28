"""Spec 119: with [agents] app_id set, `shipmill gh pr merge` writes the pull request's
Shipmill-Session and Shipmill-Origin into the merge commit's trailer block (S-119-7), `hand`
or `unknown` when its body names none (S-119-8), and the merge API's PUT, which can't write
them, is refused (S-119-9). No test reaches the network: the pull request is FakeReads, its
records FakeCredit, GitHub MintApi"""

import dataclasses
import subprocess
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.credit import Actor, Message, Messages, Pull
from shipmill.domain.items.origin import Origin, OriginLines, SessionId, merge_origin, read_origin, with_origin_trailers
from shipmill.domain.marks.agent_marker import MARKER

from .conftest import POLICY, Repo
from .test_app import REPO
from .test_app_gh_merge import connected
from .test_app_token import MintApi
from .test_credit import (
    APP,
    OCTOCAT_TRAILER,
    ON,
    PAIR,
    PIN,
    SESSION_ID,
    WITH_APP,
    CreditReader,
    FakeCredit,
    Runner,
    approved,
    body_of,
    gh,
    pull,
)

STEERED = OriginLines(SessionId(SESSION_ID), Origin.STEERED)


def trailers(subject: str, body: str) -> list[str]:
    """The trailers git reads from a merge commit's message: its subject, a blank line, its body"""
    found = subprocess.run(
        ["git", "interpret-trailers", "--parse"],
        input=f"{subject}\n\n{body}\n",
        capture_output=True,
        text=True,
        check=True,
        encoding="utf-8",
    )
    return found.stdout.splitlines()


def keyed(lines: list[str], key: str) -> list[str]:
    return [line for line in lines if line.lower().startswith(f"{key.lower()}:")]


# -- S-119-7: the merge's body carries the pull request's two lines ---------------------------------


@pytest.mark.parametrize("config", [WITH_APP, ON])
@pytest.mark.parametrize(
    "given",
    [
        [],  # the body default_body builds
        ["--body", "Given."],
        ["--body", "Given.\n\nShipmill-Session: none\nShipmill-Origin: hand"],  # stale lines, dropped
        ["--body", "Given.\n\nCo-authored-by: X <x@x>\nShipmill-Origin: gate\nShipmill-Session: none"],
    ],
)
@pytest.mark.parametrize("method", ["--squash", "--merge"])
def test_s119_7_a_merge_carries_exactly_one_of_each_line_after_any_credit(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], config: str, given: list[str], method: str
) -> None:
    key = connected(repo, tmp_path, POLICY + config)
    credit, runner = CreditReader(FakeCredit(reviews=[approved("octocat")])), Runner(capsys)
    args = ["pr", "merge", "7", method, "--subject", "Add it (#7)", *given]
    assert gh(repo, tmp_path, key, args, runner, credit) == 0
    [argv] = runner.calls
    assert argv[1:7] == ["pr", "merge", "7", method, "--subject", "Add it (#7)"]  # --subject reaches gh unchanged
    body = body_of(argv)
    found = trailers("Add it (#7)", body)
    assert keyed(found, "Shipmill-Session") == [f"Shipmill-Session: {SESSION_ID}"]
    assert keyed(found, "Shipmill-Origin") == ["Shipmill-Origin: steered"]
    assert found[-2:] == PAIR.splitlines()  # after any credit trailer
    if config == ON:
        assert OCTOCAT_TRAILER in found
    assert runner.stderr == ["credit: `@octocat` approved the pull request\n" if config == ON else ""]


def test_s119_7_origin_lines_above_the_last_paragraph_are_left_as_written(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP)
    credit, runner = CreditReader(FakeCredit()), Runner(capsys)
    given = "Shipmill-Origin: gate (quoted)\nin prose\n\nThe end."
    assert gh(repo, tmp_path, key, ["pr", "merge", "7", "--squash", "--body", given], runner, credit) == 0
    [argv] = runner.calls
    assert argv[1:] == ["pr", "merge", "7", "--squash", *PIN, "--body", f"{given}\n\n{PAIR}"]


@pytest.mark.parametrize(
    "args", [["pr", "merge", "7"], ["pr", "merge", "7", "--rebase"], ["pr", "merge", "7", "--disable-auto"]]
)
def test_s119_7_only_a_squash_or_a_merge_commit_gets_a_body(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP)
    credit, runner = CreditReader(FakeCredit()), Runner(capsys)
    assert gh(repo, tmp_path, key, args, runner, credit) == 0
    [argv] = runner.calls
    assert "--body" not in argv and credit.envs == []  # no pull request read for it


def test_s119_7_the_auto_merge_of_a_squash_gets_its_origin(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP)
    reads = FakeCredit(messages=Messages(Message.BLANK, Message.BLANK), commits=[])
    credit, runner = CreditReader(reads), Runner(capsys)
    assert gh(repo, tmp_path, key, ["pr", "merge", "7", "--auto", "--squash"], runner, credit) == 0
    [argv] = runner.calls
    assert body_of(argv) == PAIR
    assert reads.read == ["pull 7", "repo", "commits 7"]  # no review, comment, issue, or label (spec 119)


def test_s119_7_a_merge_whose_decider_is_named_already_builds_its_default_body_once(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression: the credit adds no trailer, so the origin is written on the body it built,
    with no second read of the repo's setting or the commits"""
    key = connected(repo, tmp_path, POLICY + ON)
    reads = FakeCredit(record=pull(f"The change.\n\n{OCTOCAT_TRAILER}\n{PAIR}"), reviews=[approved("octocat")])
    credit, runner = CreditReader(reads), Runner(capsys)
    assert gh(repo, tmp_path, key, ["pr", "merge", "7", "--squash"], runner, credit) == 0
    [argv] = runner.calls
    assert body_of(argv) == f"The change.\n\n{OCTOCAT_TRAILER}\nCo-authored-by: A <a@x>\n{PAIR}"
    assert reads.read.count("repo") == 1 and reads.read.count("commits 7") == 1


def test_s119_7_with_origin_replaces_the_last_paragraphs_lines_only() -> None:
    assert with_origin_trailers("", STEERED) == PAIR
    assert with_origin_trailers("Body.", STEERED) == f"Body.\n\n{PAIR}"
    assert with_origin_trailers(f"Body.\n\n{OCTOCAT_TRAILER}", STEERED) == f"Body.\n\n{OCTOCAT_TRAILER}\n{PAIR}"
    stale = "Body.\n\nshipmill-origin: hand\nShipmill-Session: none"  # read without case, as git does
    assert with_origin_trailers(stale, STEERED) == f"Body.\n\n{PAIR}"
    quoted = "Shipmill-Origin: gate\n\nBody."
    assert with_origin_trailers(quoted, STEERED) == f"{quoted}\n\n{PAIR}"


def test_s119_7_a_last_paragraph_of_origin_lines_leaves_none_above_the_new_pair() -> None:
    """Regression: dropping a last paragraph of origin lines makes the one above it last, where
    the pair is written, so its origin lines go too and git reads exactly one of each"""
    given = "Text\n\nShipmill-Origin: gate\n\nShipmill-Session: none\nShipmill-Origin: hand"
    found = trailers("Subject", with_origin_trailers(given, STEERED))
    assert keyed(found, "Shipmill-Origin") == ["Shipmill-Origin: steered"]
    assert keyed(found, "Shipmill-Session") == [f"Shipmill-Session: {SESSION_ID}"]
    assert with_origin_trailers("Shipmill-Origin: gate\n\nShipmill-Session: none", STEERED) == PAIR


# -- S-119-8: a pull request naming no origin --------------------------------------------------------

UUID = SESSION_ID
MALFORMED = [
    "",
    "Shipmill-Origin: steered",  # no session
    f"Shipmill-Session: {UUID}",  # no origin
    f"Shipmill-Session: {UUID}\nShipmill-Origin: steered\nShipmill-Origin: steered",  # twice
    "Shipmill-Session: none\nShipmill-Origin: steered",  # steered with none
    f"Shipmill-Session: {UUID}\nShipmill-Origin: hand",  # hand with a UUID
    f"Shipmill-Session: {UUID.upper()}\nShipmill-Origin: steered",  # not lowercase
    "Shipmill-Session: 1234\nShipmill-Origin: gate",
    "Shipmill-Session: none\nShipmill-Origin: unknown",
    "Shipmill-Session: none\nShipmill-Origin: robot",
]


@pytest.mark.parametrize(
    ("body", "origin"),
    [
        (f"Text\n\nShipmill-Session: {UUID}\nShipmill-Origin: steered\n\n{MARKER}", STEERED),
        (f"Shipmill-Session: {UUID}\nShipmill-Origin: gate", OriginLines(SessionId(UUID), Origin.GATE)),
        ("Shipmill-Session: none\nShipmill-Origin: gate", OriginLines(SessionId(None), Origin.GATE)),
        ("  Shipmill-Origin: hand  \nShipmill-Session: none", OriginLines(SessionId(None), Origin.HAND)),
    ],
)
def test_s119_8_a_well_formed_pair_is_the_one_written(body: str, origin: OriginLines) -> None:
    assert read_origin(body)[0] == origin
    assert merge_origin(pull(body, APP)) == (origin, None)  # whoever opened it


@pytest.mark.parametrize("body", MALFORMED)
def test_s119_8_a_persons_pull_request_without_a_pair_or_a_marker_is_by_hand(body: str) -> None:
    assert read_origin(body)[0] is None
    assert merge_origin(pull(body, Actor("mona", False))) == (OriginLines(SessionId(None), Origin.HAND), None)


@pytest.mark.parametrize(
    ("body", "author", "kind"),
    [
        ("Text", APP, "Bot"),  # the App's, or another bot's
        ("Text", Actor("renovate[bot]", True), "User"),  # a login ending in [bot]
        ("Text", Actor("acme", False), "Organization"),  # no GitHub User
        (f"Text\n\n{MARKER}", Actor("mona", False), "User"),  # an agent marker as a line of its own
        ("Text\n\n  <!-- shipmill:agent via=gh -->", Actor("mona", False), "User"),
        *((body, APP, "Bot") for body in MALFORMED),
    ],
)
def test_s119_8_any_other_pull_request_without_a_pair_is_unknown(body: str, author: Actor, kind: str) -> None:
    found = merge_origin(dataclasses.replace(pull(body, author), author_type=kind))
    assert found == (OriginLines(SessionId(None), Origin.UNKNOWN), "origin: #7 names none; written as unknown")


def test_s119_8_a_marker_quoted_mid_line_still_reads_as_by_hand() -> None:
    body = f"See `{MARKER}` in the docs"
    assert merge_origin(pull(body, Actor("mona", False))) == (OriginLines(SessionId(None), Origin.HAND), None)


@pytest.mark.parametrize(
    ("record", "origin", "said"),
    [
        (pull("Fixes #9", Actor("mona", False)), "hand", ""),
        (pull("Fixes #9", APP), "unknown", "origin: #7 names none; written as unknown\n"),
    ],
)
def test_s119_8_a_merge_naming_none_is_never_refused(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], record: Pull, origin: str, said: str
) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP)
    credit, runner = CreditReader(FakeCredit(record=record)), Runner(capsys)
    assert gh(repo, tmp_path, key, ["pr", "merge", "7", "--squash", "--body", "x"], runner, credit) == 0
    [argv] = runner.calls
    assert body_of(argv) == f"x\n\nShipmill-Session: none\nShipmill-Origin: {origin}"
    assert runner.stderr == [said]


# -- S-119-9: the merge API's PUT is refused --------------------------------------------------------

API_MERGES = [
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge"],
    ["api", "--method", "PUT", f"/repos/{REPO}/pulls/7/merge", "-f", "merge_method=squash"],
    ["api", "-XPUT", "repos/{owner}/{repo}/pulls/7/merge"],
    ["api", "--method=put", f"https://api.github.com/repos/{REPO}/pulls/7/merge"],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge", "-f", "sha=0123456789abcdef0123456789abcdef01234567"],
    ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge", "--input", "body.json"],
]


@pytest.mark.parametrize(
    ("setting", "method"), [("", "--squash"), ('merge = "squash"\n', "--squash"), ('merge = "merge"\n', "--merge")]
)
@pytest.mark.parametrize("args", API_MERGES)
def test_s119_9_with_app_id_the_apis_merge_exits_2_before_any_token(
    repo: Repo, tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], setting: str, method: str
) -> None:
    key = connected(repo, tmp_path, POLICY + WITH_APP + setting)  # no [agents] author or credit
    credit, runner, api = CreditReader(FakeCredit()), Runner(capsys), MintApi()
    with pytest.raises(ShipmillError) as raised:  # cli.run prints it and exits 2
        gh(repo, tmp_path, key, args, runner, credit, api=api)
    message = str(raised.value)
    assert f"gh pr merge 7 {method}` instead" in message
    assert "Shipmill-Session and Shipmill-Origin" in message
    assert (runner.calls, credit.envs, api.posts) == ([], [], [])  # no token, no read, no gh
