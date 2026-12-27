"""S-169-33: `factory` runs from `commands/factory.py`, imports nothing of the gate, and exits 1 exactly
when a check fails. Its reads run in this process, each given here as a stand-in (D-208): the watch's
host sections, gh, launchd, the App and the worktrees' judging. The settings are the working tree's, and
one that can't be read is the error of the checks that need it"""

import dataclasses
import datetime as dt
import io
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from shipmill import commands
from shipmill.commands import entry, factory
from shipmill.commands.status import LoginOf
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.worktrees import Judged, Worktree
from shipmill.domain.gate.worktrees import TreeVerdict as Kept
from shipmill.host.git import Git
from shipmill.host.origin_head import state_folder
from tests.test_s169_status import REPO, VERSION, Ran, Reads, checkout, no_app
from tests.test_s169_status import host as status_host

NEEDED = 'name = "web"\nmode = "off"\n\n'
AGENTS = NEEDED + '[agents]\nprompt = "/t"\n'
OLD_KEY = AGENTS + "notify = true\n"
SANDBOX = AGENTS + 'sandbox = "open"\n'
NAMES = [name.value for name in factory.CheckName]


def judged(hours: int | None = None) -> factory.Judge:
    """One worktree, the main checkout; with hours, a kept shipmill one that old"""

    def judge(at: Git, now: dt.datetime) -> Sequence[Judged]:
        main = Judged(Worktree(at.root, "a" * 40, "main"), ".", None, None, Kept.KEPT, "main checkout")
        kept = Judged(
            Worktree(at.root / "tmp/wt-x", "a" * 40, None), "tmp/wt-x", None, hours, Kept.KEPT, "detached HEAD"
        )
        return [main] if hours is None else [main, kept]

    return judge


def host(tmp_path: Path, reads: Reads, **changed: object) -> factory.Host:
    judge = changed.pop("judge", judged())
    ssh = f"served() {{ git-upload-pack '{tmp_path / 'bare.git'}'; }}; served"
    made = status_host(tmp_path, reads, **{"git_env": {"GIT_SSH_COMMAND": ssh}, **changed})
    given = {f.name: getattr(made, f.name) for f in dataclasses.fields(made)}
    return factory.Host(**given, judge=cast(factory.Judge, judge))


def shipmill(given: factory.Host, *argv: str) -> Ran:
    """`shipmill <argv>` through the runner, factory's run given the host"""
    found = commands.find(list(argv))
    assert found is not None and found.module == "factory"

    def load(name: str) -> commands.Command:
        module = SimpleNamespace(HELP=factory.HELP, run=lambda words: factory.run(words, given))
        return cast(commands.Command, module)

    out, err = io.StringIO(), io.StringIO()
    code = entry.execute(found, out, err, load=load)
    return Ran(code, out.getvalue(), err.getvalue())


def fetched(tmp_path: Path, config: str | None = None) -> Path:
    """A checkout of GitHub's REPO beside a bare copy of it, which `host`'s ssh serves a fetch from"""
    root = checkout(tmp_path / "web", config)
    subprocess.run(["git", "clone", "-q", "--bare", str(root), str(tmp_path / "bare.git")], check=True)
    return root


def reads(**sections: Sequence[dict[str, object]] | Exception) -> Reads:
    return Reads((), {"shipmill": [VERSION], **sections})


def test_s169_33_factory_is_a_moved_command_that_loads_neither_the_gate_nor_the_cli() -> None:
    assert commands.MOVED[("factory",)] == "factory"
    loaded = "sorted(m for m in ('shipmill.commands.gate', 'shipmill.cli') if m in sys.modules)"
    code = f"import sys; from shipmill.commands import factory; print({loaded})"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_s169_33_the_object_holds_every_check_and_the_refused_keys(tmp_path: Path) -> None:
    given = reads()
    ran = shipmill(host(tmp_path, given), "factory", "--repo", str(fetched(tmp_path)))
    answer = ran.answer
    assert (ran.code, ran.err) == (0, "")
    assert list(answer) == ["ok", "command", "repo", "passed", "checks", "lines", "refused"]
    assert (answer["ok"], answer["command"], answer["repo"], answer["passed"]) == (True, "factory", REPO, True)
    assert [c["check"] for c in answer["checks"]] == NAMES and answer["refused"] == []
    # #764: the shipmill section counts the whole host's keyed installs, and no other section does
    assert [(a.host, a.host_wide) for a in given.asked] == [("sessions", False), ("shipmill", True)]


def test_s169_33_text_is_the_checks_lines(tmp_path: Path) -> None:
    ran = shipmill(host(tmp_path, reads()), "factory", "--repo", str(fetched(tmp_path)), "--text")
    assert ran.code == 0
    assert ran.out.splitlines() == [
        "  gate           none: no [agents] in the config",
        "  sessions       none",
        "  github app     none: no [agents] in the config",
        "  shipmill       0.26.0, up to date",
        "  checkout       in sync",
        "  worktrees      0 removable, 1 kept",
        "  prune          never ran here",
    ]


@pytest.mark.parametrize(
    ("config", "sections", "hours", "failed"),
    [
        (None, {}, None, []),
        (None, {}, 8 * 24, ["worktrees"]),  # a problem found
        (None, {"sessions": ShipmillError("claude agents failed")}, None, ["sessions"]),  # one that can't run
        (AGENTS, {}, None, ["github app"]),
    ],
)
def test_s169_33_factory_exits_1_exactly_when_a_check_fails(
    tmp_path: Path, config: str | None, sections: dict[str, Exception], hours: int | None, failed: list[str]
) -> None:
    given = host(tmp_path, reads(**sections), judge=judged(hours))
    ran = shipmill(given, "factory", "--repo", str(fetched(tmp_path, config)))
    assert [c["check"] for c in ran.answer["checks"] if not c["ok"]] == failed
    assert ran.answer["ok"] is True and ran.answer["passed"] is (not failed)
    assert ran.code == (1 if failed else 0)


@pytest.mark.parametrize(
    ("config", "needing"),
    [
        (OLD_KEY, ["gate", "github app", "checkout"]),
        ("[agents\n", ["gate", "github app", "checkout", "worktrees"]),  # git's own read of the branch fails too
    ],
)
def test_s169_33_a_config_it_cant_read_is_the_error_of_the_checks_that_need_it(
    tmp_path: Path, config: str, needing: list[str]
) -> None:
    ran = shipmill(host(tmp_path, reads()), "factory", "--repo", str(fetched(tmp_path, config)))
    failed = {c["check"]: c["value"] for c in ran.answer["checks"] if not c["ok"]}
    assert list(failed) == needing
    assert all(value.startswith("ERROR: ") for value in failed.values())
    assert (ran.code, ran.answer["refused"]) == (1, [])


def test_s169_33_only_reads_nothing_the_other_checks_need(tmp_path: Path) -> None:
    def never(at: Git, now: dt.datetime) -> Sequence[Judged]:
        raise AssertionError("--only shipmill judges no worktree")

    given = reads()
    ran = shipmill(
        host(tmp_path, given, judge=never), "factory", "--repo", str(checkout(tmp_path / "web")), "--only", "shipmill"
    )
    assert [c["check"] for c in ran.answer["checks"]] == ["shipmill"] and ran.code == 0
    assert [a.host for a in given.asked] == ["shipmill"] and given.gh == []


def test_s169_33_a_folder_outside_git_or_another_repo_is_a_refusal_naming_factory(tmp_path: Path) -> None:
    outside = shipmill(host(tmp_path, reads()), "factory", "--repo", str(tmp_path))
    assert outside.code == 2 and "run factory in a checkout" in outside.answer["refusals"][0]["message"]
    root = checkout(tmp_path / "web")
    other = shipmill(host(tmp_path, reads()), "factory", "--repo", str(root), "acme/api")
    assert other.code == 2 and other.answer["refusals"][0]["fix"] == "run factory in a checkout of acme/api"


def test_s169_33_an_unexpected_error_is_a_failure_not_a_report(tmp_path: Path) -> None:
    def crash(at: Git, now: dt.datetime) -> Sequence[Judged]:
        raise KeyError("worktree")

    given = host(tmp_path, reads(), judge=crash)
    ran = shipmill(given, "factory", "--repo", str(checkout(tmp_path / "web")), "--only", "worktrees")
    assert ran.code == 1 and ran.answer["ok"] is False
    assert ran.answer["refusals"][0]["code"] == "INTERNAL"


def test_s052_11_json_lists_the_keys_the_settings_refused(tmp_path: Path) -> None:
    """S-052-11: a malformed [agents] sandbox is refused and the rest of the config loads (O-10)"""
    ran = shipmill(host(tmp_path, reads()), "factory", "--repo", str(fetched(tmp_path, SANDBOX)), "--only", "gate")
    assert ran.code == 0
    assert [(r["key"], r["spec"]) for r in ran.answer["refused"]] == [("[agents] sandbox", "087")]


def test_1034_the_app_check_reads_the_gates_state_folder(tmp_path: Path) -> None:
    """#1034: the bot's id is read from the gate's state folder; #2592: only a check that needs the App asks"""
    asked: list[tuple[str, Path | None, Path]] = []

    def apps(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], LoginOf]:
        asked.append((repo, state, home))
        return no_app(repo, state, home)

    root = fetched(tmp_path, AGENTS + "app_id = 7\n")
    given = host(tmp_path, reads(), apps=apps)
    for name in ("gate", "checkout", "prune"):
        assert shipmill(given, "factory", "--repo", str(root), "--only", name).code == 0
    assert asked == []
    ran = shipmill(given, "factory", "--repo", str(root), "--only", "github app")
    assert ran.answer["checks"][0]["value"].startswith("can't check here: no key at ")
    assert asked == [(REPO, state_folder(root), tmp_path / "home")]
