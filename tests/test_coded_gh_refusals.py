"""Spec 154: `shipmill gh`'s merge holds, which read no body, refuse with a code of spec 143's
`Code`, its rule, its fix and who takes the next step; the line `run()` prints is
`shipmill: <CODE>: <message>`, the message word for word as before (S-154-1 to S-154-3). No test
reaches the network: the pull request is FakeReads, pr_gate.py FakeGate, GitHub MintApi"""

from pathlib import Path
from typing import Any

import pytest

from shipmill import UVX
from shipmill.github import MergeMethods
from shipmill.operations import RULES, Code, Next, Refusal, Refused

from .conftest import POLICY, Repo
from .test_app_gh_merge import (
    CODE,
    CONFIG,
    DIRECTION,
    FULL,
    OTHER,
    SHORT,
    WITH_APP,
    FakeGate,
    FakeReads,
    Reader,
    Runner,
    connected,
    gh,
    verdict,
)
from .test_app_token import MintApi
from .test_credit import NoSlugApi
from .test_merge_land_queue import HELD, WINDOW, Capture

VIEW = "gh pr view 7 --json headRefOid -q .headRefOid"
# the codes of spec 154's `shipmill gh` part and their rule sources, as its table gives them
MERGE_HOLDS = {
    Code.SHORT_HEAD: "S-030-24",
    Code.METHOD_NOT_ALLOWED: "S-072-6",
    Code.LEVELS_UNREADABLE: "S-030-13",
    Code.MERGE_OTHER_REPO: "S-030-13",
    Code.DECISION_LABELLED: "S-030-23",
    Code.ZONE_NEVER: "D-48",
    Code.GATE_NO_VERDICT: "S-055-3",
    Code.GATE_NOT_READY: "S-055-1",
    Code.GATE_QUEUED: "S-056-8",
    Code.HEAD_MOVED: "S-055-2",
}


def refused(
    repo: Repo,
    tmp_path: Path,
    args: list[str],
    *,
    config: str = POLICY + WITH_APP,
    reads: FakeReads | None = None,
    gate: FakeGate | None = None,
    **kwargs: Any,
) -> Refusal:
    """The merge's one refusal, gh never having run"""
    key = kwargs.pop("key") if "key" in kwargs else connected(repo, tmp_path, config)
    reader, runner = Reader(reads or FakeReads((CODE,))), Runner()
    with pytest.raises(Refused) as raised:  # cli.run prints each line and exits 2
        gh(repo, tmp_path, key, args, reader, runner, gate=gate, **kwargs)
    assert runner.calls == []  # gh never runs
    [refusal] = raised.value.refusals
    assert raised.value.lines() == [f"{refusal.code.value}: {refusal.message}"]  # shipmill: <CODE>: <message>
    assert str(raised.value) == refusal.message  # the message itself, word for word as before
    return refusal


# -- S-154-1 -----------------------------------------------------------------------------------


def test_s154_1_each_merge_hold_is_a_code_with_its_rule_source() -> None:
    assert {code: RULES[code] for code in MERGE_HOLDS} == MERGE_HOLDS


# -- S-154-2 -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        ["pr", "merge", "7", "--match-head-commit", SHORT],
        ["pr", "merge", "7", "--squash", "--match-head-commit", "abc123"],
    ],
)
def test_s154_2_a_short_head_is_short_head_before_any_token(repo: Repo, tmp_path: Path, args: list[str]) -> None:
    api = MintApi()
    found = refused(repo, tmp_path, args, api=api)
    assert (found.code, found.source, found.fix, found.next) == (Code.SHORT_HEAD, "S-030-24", VIEW, Next.YOU)
    assert found.message.startswith("gh pr merge is refused: GitHub matches the head commit only by its full")
    assert f"`{VIEW}` prints it (spec 030)" in found.message
    assert api.posts == []  # no token


@pytest.mark.parametrize(
    ("config", "args", "allowed"),
    [
        (WITH_APP + 'merge = "merge"\n', ["pr", "merge", "7", "--merge"], MergeMethods(True, False)),
        (WITH_APP + 'merge = "squash"\n', ["pr", "merge", "7", "--squash"], MergeMethods(False, True)),
        (WITH_APP, ["pr", "merge", "7", "--squash"], MergeMethods(False, True)),  # no key: squash
    ],
)
def test_s154_2_a_method_only_a_setting_clears_is_the_maintainers(
    repo: Repo, tmp_path: Path, config: str, args: list[str], allowed: MergeMethods
) -> None:
    found = refused(repo, tmp_path, args, config=POLICY + config, reads=FakeReads((CODE,), allowed=allowed))
    assert (found.code, found.source, found.fix, found.next) == (
        Code.METHOD_NOT_ALLOWED,
        "S-072-6",
        None,
        Next.MAINTAINER,
    )
    assert found.message.startswith("gh pr merge is refused: ") and found.message.endswith("(D-96)")


@pytest.mark.parametrize(
    ("config", "args", "allowed", "other"),
    [
        (WITH_APP + 'merge = "squash"\n', ["pr", "merge", "7", "--merge"], MergeMethods(True, False), "--squash"),
        (WITH_APP, ["pr", "merge", "7", "--merge"], MergeMethods(True, False), "--squash"),
        (WITH_APP + 'merge = "merge"\n', ["pr", "merge", "7", "--squash"], MergeMethods(False, True), "--merge"),
    ],
)
def test_s154_2_a_method_the_other_one_lands_is_yours_with_its_merge(
    repo: Repo, tmp_path: Path, config: str, args: list[str], allowed: MergeMethods, other: str
) -> None:
    found = refused(repo, tmp_path, args, config=POLICY + config, reads=FakeReads((CODE,), allowed=allowed))
    assert (found.code, found.fix, found.next) == (
        Code.METHOD_NOT_ALLOWED,
        f"{UVX} gh pr merge 7 {other}",
        Next.YOU,
    )
    assert "land" in found.message and found.message.endswith("(D-96)")


# -- S-154-3 -----------------------------------------------------------------------------------


def test_s154_3_an_unset_origin_head_is_levels_unreadable_naming_set_head(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    repo.git.run("remote", "set-head", "origin", "--delete")
    found = refused(repo, tmp_path, ["pr", "merge", "7"], key=key)
    fix = f"git -C {repo.root} remote set-head origin --auto"
    assert (found.code, found.source, found.fix, found.next) == (Code.LEVELS_UNREADABLE, "S-030-13", fix, Next.YOU)
    assert found.message.startswith("origin/HEAD is not set in ") and found.message.endswith(f"`{fix}`")


def test_s154_3_a_base_without_the_config_is_levels_unreadable_for_the_maintainer(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    repo.git.run("rm", "-q", CONFIG)
    repo.git.run("commit", "-q", "-m", "drop the config")
    repo.git.run("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.write(CONFIG, POLICY + WITH_APP)
    found = refused(repo, tmp_path, ["pr", "merge", "7"], key=key)
    assert (found.code, found.fix, found.next) == (Code.LEVELS_UNREADABLE, None, Next.MAINTAINER)
    assert found.message.startswith(f"origin/HEAD has no {CONFIG}, so the levels that decide who merges #7")


def test_s154_3_a_pull_request_in_another_repo_is_merge_other_repo(repo: Repo, tmp_path: Path) -> None:
    found = refused(repo, tmp_path, ["pr", "merge", "https://github.com/other/repo/pull/7"])
    assert (found.code, found.source, found.fix, found.next) == (Code.MERGE_OTHER_REPO, "S-030-13", None, Next.YOU)
    assert found.message.startswith("gh pr merge names a pull request in other/repo")


def test_s154_3_the_needs_decision_label_is_decision_labelled(repo: Repo, tmp_path: Path) -> None:
    gate = FakeGate()
    found = refused(
        repo, tmp_path, ["pr", "merge", "7"], reads=FakeReads((CODE,), labels=("needs-decision",)), gate=gate
    )
    assert (found.code, found.source, found.fix, found.next) == (
        Code.DECISION_LABELLED,
        "S-030-23",
        None,
        Next.MAINTAINER,
    )
    assert found.message.startswith("gh pr merge is refused: #7 in romamo/demo is labelled needs-decision")
    assert gate.calls == []


def test_s154_3_a_never_zone_is_zone_never_naming_s030_13(repo: Repo, tmp_path: Path) -> None:
    gate = FakeGate()
    found = refused(repo, tmp_path, ["pr", "merge", "7"], reads=FakeReads((DIRECTION,)), gate=gate)
    assert (found.code, found.source, found.fix, found.next) == (Code.ZONE_NEVER, "S-030-13", None, Next.MAINTAINER)
    assert "has a never zone (direction: " in found.message and gate.calls == []


@pytest.mark.parametrize(
    ("gate", "said"),
    [
        (FakeGate(raises=FileNotFoundError(2, "No such file or directory")), "pr_gate.py can't be started"),
        (FakeGate("all good\n", 0), "pr_gate.py printed no verdict for #7 (exit 0)"),
        (FakeGate("", 2, "pr_gate: gh failed\n"), "pr_gate.py printed no verdict for #7 (exit 2)"),
        (FakeGate(verdict(head="abc1234") + "\n"), "READY but names no full head SHA"),
    ],
)
def test_s154_3_a_gate_with_no_verdict_is_gate_no_verdict(
    repo: Repo, tmp_path: Path, gate: FakeGate, said: str
) -> None:
    found = refused(repo, tmp_path, ["pr", "merge", "7"], gate=gate)
    assert (found.code, found.source, found.fix, found.next) == (Code.GATE_NO_VERDICT, "S-055-3", None, Next.YOU)
    assert found.message.startswith("gh pr merge is refused: ") and said in found.message


def test_s154_3_a_verdict_but_ready_is_gate_not_ready_with_the_gates_lines(repo: Repo, tmp_path: Path) -> None:
    lines = [verdict("UNREVIEWED"), "  unreviewed: the review of 0123456 on record names no writer"]
    found = refused(repo, tmp_path, ["pr", "merge", "7"], gate=FakeGate("\n".join(lines) + "\n", 9))
    assert (found.code, found.source, found.fix, found.next) == (Code.GATE_NOT_READY, "S-055-1", None, Next.YOU)
    assert found.message.splitlines() == ["gh pr merge is refused: pr_gate.py reads #7 UNREVIEWED (exit 9)", *lines]


def test_s154_3_a_pin_to_another_head_is_head_moved(repo: Repo, tmp_path: Path) -> None:
    found = refused(repo, tmp_path, ["pr", "merge", "7", "--match-head-commit", OTHER])
    assert (found.code, found.source, found.fix, found.next) == (Code.HEAD_MOVED, "S-055-2", VIEW, Next.YOU)
    assert f"pins #7's head to {OTHER}, and pr_gate.py reads #7 READY at {FULL}" in found.message


def test_s154_3_queued_is_gate_queued_and_still_labelled(repo: Repo, tmp_path: Path) -> None:
    capture = Capture()
    found = refused(
        repo,
        tmp_path,
        ["pr", "merge", "7"],
        config=POLICY + WITH_APP + WINDOW,
        gate=FakeGate(HELD, 10),
        capture=capture,
    )
    assert (found.code, found.source, found.fix, found.next) == (Code.GATE_QUEUED, "S-056-8", None, Next.GATE)
    assert found.message.startswith("gh pr merge is refused: pr_gate.py reads #7 QUEUED (exit 10)")
    assert len(capture.calls) == 1  # queued_label added as before (S-056-8)


def test_s154_3_a_queued_label_that_cant_be_added_is_still_gate_queued(repo: Repo, tmp_path: Path) -> None:
    found = refused(
        repo,
        tmp_path,
        ["pr", "merge", "7"],
        config=POLICY + WITH_APP + WINDOW,
        gate=FakeGate(HELD, 10),
        capture=Capture(1),
    )
    assert found.code is Code.GATE_QUEUED and found.next is Next.YOU
    assert found.fix is not None and found.fix.endswith("gh pr edit 7 -R romamo/demo --add-label land-queued")
    assert "and adding land-queued to #7 failed (gh exited 1)" in found.message


def test_s154_3_a_bot_login_that_cant_be_read_is_failed(repo: Repo, tmp_path: Path) -> None:
    gate = FakeGate()
    found = refused(repo, tmp_path, ["pr", "merge", "7"], gate=gate, api=NoSlugApi())
    assert (found.code, found.source, found.next) == (Code.FAILED, None, Next.YOU)
    assert "pr_gate.py needs the App's bot login, which can't be read" in found.message
    assert gate.calls == []


def test_s154_2_a_method_refused_on_a_merge_by_branch_names_no_merge_but_is_yours(repo: Repo, tmp_path: Path) -> None:
    reads = FakeReads((CODE,), allowed=MergeMethods(True, False))
    found = refused(repo, tmp_path, ["pr", "merge", "feat/x", "--merge"], reads=reads)
    assert (found.code, found.fix, found.next) == (Code.METHOD_NOT_ALLOWED, None, Next.YOU)


def test_s154_3_an_origin_off_github_is_levels_unreadable(repo: Repo, tmp_path: Path) -> None:
    key = connected(repo, tmp_path)
    repo.git.run("remote", "set-url", "origin", "https://gitlab.com/romamo/demo.git")
    found = refused(repo, tmp_path, ["pr", "merge", "7", "-R", "romamo/demo"], key=key)  # -R: the App's token
    assert (found.code, found.source, found.fix, found.next) == (Code.LEVELS_UNREADABLE, "S-030-13", None, Next.YOU)
    assert found.message.endswith("origin isn't a GitHub repo, so gh pr merge's pull request can't be classified")
