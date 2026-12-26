"""Spec 148, the gate reads in process (S-148-10 to S-148-12): a tick's tier reads and sweep call
the watch's logic in the gate's own process, with the tick's read environment"""

import contextlib
import inspect
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.gate_records import ERROR
from shipmill.domain.gate.watch_row import WatchRow as Finding
from shipmill.errors import ReleaseError
from shipmill.host.git import Git, state_dir
from shipmill.reconcile.state_read import StateRead, WatchState
from shipmill.store.gate_records import TICK

from . import watch_out as watch
from .old_tick import watch_state
from .test_gate import checkout
from .test_gate_tick import tick
from .test_sweep_reads import printed, upgrade_host
from .test_watch_tiers import FAKE_GH, HEAD, NOW, known, pr
from .test_watch_tiers import checkout as tier_checkout
from .test_watch_tiers import tier as child_tier
from .watch_lines import parse_findings

pytestmark = pytest.mark.usefixtures("tmp_checkout")  # the command reads its checkout's settings (#3489)

__all__ = ["checkout"]  # the fixture, imported for the tests below


class Started:
    """Every process this one starts while recording, by its words (the subprocess.Popen audit
    event), so a test sees whether a read started a child"""

    recording = False
    commands: list[list[str]] = []

    @classmethod
    def hook(cls, event: str, args: tuple[object, ...]) -> None:
        if cls.recording and event == "subprocess.Popen":
            words = args[1]
            cls.commands.append([str(w) for w in words] if isinstance(words, list | tuple) else [str(words)])


sys.addaudithook(Started.hook)


@contextlib.contextmanager
def started() -> Iterator[list[list[str]]]:
    Started.commands = []
    Started.recording = True
    try:
        yield Started.commands
    finally:
        Started.recording = False


def a_watch_child(words: list[str]) -> bool:
    """A command that runs the watch, or any skill script, as its own process"""
    joined = " ".join(words)
    return "skills/" in joined or "watch_state.py" in joined or " state watch" in joined


def tier_env(tmp_path: Path, gh: str = FAKE_GH) -> tuple[Path, dict[str, str], Path]:
    """test_watch_tiers' checkout and fake gh, which logs each call it answers to the file
    FAKE_LOG names: only the env given to the read carries it, never os.environ"""
    work = tier_checkout(tmp_path)
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    (fakes / "gh").write_text(gh.replace("{python}", sys.executable), encoding="utf-8")
    (fakes / "gh").chmod(0o700)
    log = tmp_path / "gh.log"
    log.touch()
    env = {
        "PATH": os.pathsep.join([str(fakes), "/usr/bin", "/bin"]),
        "HOME": str(tmp_path),
        "XDG_STATE_HOME": str(tmp_path / "host-state"),  # spec 155: the reads' own host state, in process too
        "FAKE_LOG": str(log),
        "FAKE_COMMENTS": "{}",
        "FAKE_WINDOW": "null",
        "FAKE_QUEUED": "{}",
    }
    return work, env, log


def test_s148_10_a_tier_read_starts_no_process_for_the_watch_and_gives_typed_findings(tmp_path: Path) -> None:
    work, env, _ = tier_env(tmp_path / "in")
    data = known(prs=[pr(3), pr(5, "needs-decision")])
    source = watch_state("o/r", work, StateRead(), tmp_path / "state", NOW, env=lambda: env)
    with started() as commands:
        found = source.tier(3, Changes("sig", known=data))
    assert not [c for c in commands if a_watch_child(c)], commands
    assert all(isinstance(f, Finding) for f in found)
    assert ("PRS_OPEN", "#3", ((3, HEAD),)) in [(f.state, f.detail, f.heads) for f in found]
    # the same rows a watch_state.py child printed for the same read
    rows, _ = child_tier(tmp_path / "child", 3, data)
    assert sorted(found, key=repr) == sorted(parse_findings("\n".join(json.dumps(r) for r in rows)), key=repr)
    assert "parse_findings" not in inspect.getsource(WatchState)


def test_s148_10_the_sweep_starts_no_process_for_the_watch_and_matches_the_childs_rows(tmp_path: Path) -> None:
    host = upgrade_host(tmp_path)
    source = watch_state("o/r", host.work, StateRead(), tmp_path / "state", NOW, env=lambda: host.env)
    with started() as commands:
        found = source.sweep(Changes("sig"))
    assert not [c for c in commands if a_watch_child(c) and "intake" not in " ".join(c)], commands
    assert {f.state for f in found} == {"UPGRADE_PENDING", "SPEC_DUE", "FEEDBACK_DUE"}
    child = printed(host.watch("--sweep"))
    assert sorted(found, key=repr) == sorted(parse_findings("\n".join(json.dumps(r) for r in child)), key=repr)


def test_s148_12_an_in_process_read_runs_gh_in_the_gates_env_and_leaves_the_process_as_it_was(
    tmp_path: Path,
) -> None:
    work, env, log = tier_env(tmp_path)
    env["GH_TOKEN"] = "read-token"
    fakes, tokens = tmp_path / "fakes", tmp_path / "tokens"
    (fakes / "gh").rename(fakes / "gh-fake")  # gh records the GH_TOKEN it got, then answers as the fake
    (fakes / "gh").write_text(f'#!/bin/sh\necho "$GH_TOKEN" >> "{tokens}"\nexec "{fakes / "gh-fake"}" "$@"\n')
    (fakes / "gh").chmod(0o700)
    before = (dict(os.environ), list(sys.argv), Path.cwd())
    source = watch_state("o/r", work, StateRead(), tmp_path / "state", NOW, env=lambda: env)
    source.tier(3, Changes("sig", known=known(prs=[pr(5, "needs-decision")])))
    assert log.read_text(encoding="utf-8").strip()  # gh ran, found on env's PATH alone, and logged where env said
    assert set(tokens.read_text(encoding="utf-8").split()) == {"read-token"}  # every gh call got the read token
    assert (dict(os.environ), list(sys.argv), Path.cwd()) == before
    assert "FAKE_LOG" not in os.environ


FAILING_GH = """#!/bin/sh
echo "gh: HTTP 502: bad gateway" >&2
exit 1
"""


def test_s148_11_a_tier_read_that_raises_fails_the_tick_naming_the_tier_and_is_recorded(
    checkout: Git, tmp_path: Path
) -> None:
    work, env, _ = tier_env(tmp_path, FAILING_GH)
    data = known(prs=[pr(5, "needs-decision")])
    source = watch_state("o/r", work, StateRead(), tmp_path / "state", NOW, env=lambda: env)
    with pytest.raises(ReleaseError, match=r"^watch_state\.py --tier 3 failed \(exit 2\): .*bad gateway"):
        tick(checkout, findings=lambda _: source.tier(3, Changes("sig", known=data)))
    record = json.loads((state_dir(checkout) / TICK).read_text(encoding="utf-8"))
    assert record["action"] == ERROR
    assert str(record["reason"]).startswith("watch_state.py --tier 3 failed (exit 2): ")


def test_s148_11_a_refused_read_is_a_failed_read_with_its_exit_code_not_the_gates_exit(tmp_path: Path) -> None:
    with pytest.raises(watch.GateReadFailed) as caught:
        watch.gate_read(["o/r", "--repo-dir", str(tmp_path), "--json", "--tier", "1"], known={"bad": 1})
    assert caught.value.code == 2 and "the change check's read" in caught.value.stderr


ROOT = Path(__file__).resolve().parents[1]


def test_s148_13_the_rule_is_recorded_in_two_places_and_the_310_rule_holds_the_shims_alone() -> None:
    decisions = (ROOT / "docs" / "decisions.md").read_text(encoding="utf-8")
    assert "## D-185: A skill script holds no logic" in decisions
    model = (ROOT / "docs" / "state-model.md").read_text(encoding="utf-8")
    assert "Where a rule lives is one of two places (D-185): **code**" in model and "or **prose**" in model
    assert "**script**" not in model
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "A skill script is a guard and a shim alone" in claude
    assert "only those\n  few lines must stay Python 3.10 compatible" in claude
    assert "Skill scripts run with `uv run --no-project python`" not in claude


def test_s148_12_base_reds_gh_calls_in_an_in_process_read_get_the_reads_env() -> None:
    """Tier 2's base_red reads run in the watch's process (in_process_read), their gh calls
    through gate_gh.api, which builds their env: the place's, the tick's read token"""
    from shipmill.forge import gate_gh  # noqa: PLC0415 - the module under test
    from shipmill.scripts import gh_call  # noqa: PLC0415 - the module under test

    with gh_call.environment({"GH_TOKEN": "read-token", "PATH": "/read/path"}):
        _, env = gate_gh.api(["repos/{owner}/{repo}"], "o/r")
    assert env is not None
    assert (env.get("GH_TOKEN"), env["PATH"], env["GH_REPO"]) == ("read-token", "/read/path", "o/r")
    _, own = gate_gh.api(["repos/{owner}/{repo}"], "o/r")
    assert own is not None and own.get("GH_TOKEN") == os.environ.get("GH_TOKEN")
