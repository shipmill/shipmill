"""Spec 171 slice 24: `shipmill gh pr merge` as the App is `ops.merge`'s operation. It asks `script
pr-gate`'s read for the verdict in its own process, merges only the head it judged READY, and refuses
every merge the last release refused with the same code, the merge API's PUT included (S-171-40). No
test reaches the network: the pull request is FakeReads, the gate's read FakeGate, GitHub MintApi"""

import ast
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import script_pr__gate as pr_gate
from shipmill.domain.errors import ShipmillError
from shipmill.forge.merge_settings import MergeMethods
from shipmill.ops.refusal import Code

from .conftest import POLICY, Repo
from .test_app import REPO
from .test_app_gh_merge import (
    CODE,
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
from .test_coded_gh_refusals import refused
from .test_credit import NoSlugApi
from .test_merge_land_queue import WINDOW, Capture, fork_first, queued

SRC = Path(__file__).resolve().parent.parent / "src" / "shipmill"
MERGE_PATH = ("ops/merge.py", "forge/gh_merge.py", "commands/gh.py")
"""The modules a merge runs through, none of which starts `script pr-gate` in a child"""
CHILD_RUN = {"gates_command", "run_gate", "child", "run_child"}


def test_s171_40_the_merge_asks_pr_gate_in_its_own_process_and_merges_the_head_it_judged(
    repo: Repo, tmp_path: Path
) -> None:
    head = "a" * 40
    key = connected(repo, tmp_path)
    gate, reader, runner = FakeGate(verdict(head=head) + "\n"), Reader(FakeReads((CODE,))), Runner()
    assert gh(repo, tmp_path, key, ["pr", "merge", "7", "--squash"], reader, runner, gate=gate) == 0
    [(asked, env)] = gate.calls
    assert isinstance(asked, pr_gate.Asked)  # the read's own arguments, never a command line
    assert (asked.prs, asked.repo, asked.park, asked.wait, asked.cache) == ((7,), REPO, False, False, True)
    assert env["GH_TOKEN"] == "token-1"  # the App's
    [argv] = runner.calls
    assert argv[argv.index("--match-head-commit") + 1] == head  # GitHub merges nothing if the head moved since


def test_s171_40_no_module_of_the_merge_starts_pr_gate_in_a_child() -> None:
    for name in MERGE_PATH:
        tree = ast.parse((SRC / name).read_text(encoding="utf-8"))
        called = {
            node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
        }
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
        assert not (called | imported) & CHILD_RUN, name
    assert not (SRC / "merge_gate.py").exists()


def test_s171_40_a_pin_to_another_head_than_the_judged_one_merges_nothing(repo: Repo, tmp_path: Path) -> None:
    found = refused(repo, tmp_path, ["pr", "merge", "7", "--squash", "--match-head-commit", OTHER])
    assert found.code is Code.HEAD_MOVED
    assert f"pins #7's head to {OTHER}, and pr_gate.py reads #7 READY at {FULL}" in found.message


def _short(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7", "--match-head-commit", SHORT]}


def _method(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7", "--squash"], "reads": FakeReads((CODE,), allowed=MergeMethods(False, True))}


def _unset(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    key = connected(repo, tmp_path)
    repo.git.run("remote", "set-head", "origin", "--delete")
    return {"args": ["pr", "merge", "7"], "key": key}


def _other(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "https://github.com/other/repo/pull/7"]}


def _labelled(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "reads": FakeReads((CODE,), labels=("needs-decision",))}


def _never(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "reads": FakeReads((DIRECTION,))}


def _no_verdict(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "gate": FakeGate("", 2, "pr_gate: gh failed\n")}


def _crashed(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "gate": FakeGate(raises=FileNotFoundError(2, "No such file"))}


def _not_ready(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "gate": FakeGate(verdict("PENDING") + "\n  pending: test (queued)\n", 3)}


def _queued(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "config": POLICY + WITH_APP + WINDOW, "gate": queued(), "capture": Capture()}


def _fork(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "gate": fork_first(), "capture": Capture()}


def _moved(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7", "--match-head-commit", OTHER]}


def _no_bot(repo: Repo, tmp_path: Path) -> dict[str, Any]:
    return {"args": ["pr", "merge", "7"], "api": NoSlugApi()}


# every code the release's merge refused with, each with how a merge meets it
REFUSALS = {
    Code.SHORT_HEAD: _short,
    Code.METHOD_NOT_ALLOWED: _method,
    Code.LEVELS_UNREADABLE: _unset,
    Code.MERGE_OTHER_REPO: _other,
    Code.DECISION_LABELLED: _labelled,
    Code.ZONE_NEVER: _never,
    Code.GATE_NO_VERDICT: _no_verdict,
    Code.GATE_NOT_READY: _not_ready,
    Code.GATE_QUEUED: _queued,
    Code.FORK_FIRST: _fork,
    Code.HEAD_MOVED: _moved,
    Code.FAILED: _no_bot,
}


@pytest.mark.parametrize("code", list(REFUSALS))
def test_s171_40_every_merge_the_release_refused_is_refused_with_the_same_code(
    repo: Repo, tmp_path: Path, code: Code
) -> None:
    given = REFUSALS[code](repo, tmp_path)
    args = given.pop("args")
    assert refused(repo, tmp_path, args, **given).code is code  # and gh never ran


def test_s171_40_a_gate_whose_command_cant_run_fails_closed(repo: Repo, tmp_path: Path) -> None:
    given = _crashed(repo, tmp_path)
    found = refused(repo, tmp_path, given.pop("args"), **given)
    assert found.code is Code.GATE_NO_VERDICT and "fails closed" in found.message


def test_s171_40_a_gate_that_breaks_fails_closed(repo: Repo, tmp_path: Path) -> None:
    class Broken(FakeGate):
        def __call__(self, asked: pr_gate.Asked, env: Any) -> pr_gate.PrGate:
            raise KeyError("prs")

    found = refused(repo, tmp_path, ["pr", "merge", "7"], gate=Broken())
    assert found.code is Code.GATE_NO_VERDICT
    assert "printed no verdict for #7 (exit 1)" in found.message and "KeyError" in found.message


def test_s171_40_the_merge_apis_put_is_refused_before_any_token_naming_shipmill_gh_pr_merge(
    repo: Repo, tmp_path: Path
) -> None:
    key = connected(repo, tmp_path)
    gate, reader, runner = FakeGate(), Reader(FakeReads((CODE,))), Runner()
    with pytest.raises(ShipmillError) as raised:  # cli.run prints it and exits 2, as the release did
        gh(repo, tmp_path, key, ["api", "-X", "PUT", f"repos/{REPO}/pulls/7/merge"], reader, runner, gate=gate)
    assert "gh pr merge 7 --squash` instead" in str(raised.value)
    assert (gate.calls, runner.calls, reader.envs) == ([], [], [])
