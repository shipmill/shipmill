"""#3889: a failing `shipmill plan` is reported by its error line, not by the `shipmill: fix:` line
under it, and the fix comes after the error in the BOT_PLAN_FAILED row"""

import subprocess
from pathlib import Path

import pytest

from shipmill import ops
from shipmill.commands import entry, state_watch
from shipmill.policy.table import Invalid

from . import watch_out
from .conftest import at_origin_head

UVX = "Installed 9 packages in 12ms"


class Spawned:
    """The watch's spawn: the plan's exit and stderr, and git's worktree add and remove passing"""

    def __init__(self, stderr: str) -> None:
        self.stderr = stderr

    def __call__(
        self, cmd: list[str], cwd: Path | None, env: dict[str, str] | None
    ) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "uvx":
            return subprocess.CompletedProcess(cmd, 2, "", self.stderr)
        return subprocess.CompletedProcess(cmd, 0, "", "")


def detail(tmp_path: Path, stderr: str) -> str:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(watch_out.whole('mode = "release"\n'))
    at_origin_head(tmp_path)
    w = watch_out.watch(tmp_path, tool="shipmill==0.36.0")
    due, rows = state_watch.bot_plan(w, "main", "release.yml", Spawned(stderr))
    assert due is None and [r.state for r in rows] == ["BOT_PLAN_FAILED"]
    return rows[0].detail


def printed(*lines: str) -> str:
    return "\n".join([UVX, *lines]) + "\n"


def test_an_invalid_with_a_fix_reports_its_error_then_its_fix(tmp_path: Path) -> None:
    error = Invalid("unknown key [agents] foo in .github/shipmill.toml", "remove [agents] foo")
    stderr = printed(*entry.said(error))
    assert detail(tmp_path, stderr) == (
        "shipmill plan failed: shipmill: unknown key [agents] foo in .github/shipmill.toml; fix: remove [agents] foo"
    )


def test_a_refusal_told_with_its_fix_next_and_written_lines_reports_its_error_then_its_fix(tmp_path: Path) -> None:
    # #3888's form: every refusal's `<CODE>: <message>` line, then its fix lines, who's next and what it wrote
    stderr = printed(
        "shipmill: BAD_ARGUMENTS: [rc] lane needs a base",
        'shipmill: fix: add base = "main" to [lanes.rc]',
        "shipmill: fix: in .github/shipmill.toml",
        "shipmill: next: maintainer",
        "shipmill: written: https://github.com/o/r/issues/1#issuecomment-2",
    )
    assert detail(tmp_path, stderr) == (
        "shipmill plan failed: shipmill: BAD_ARGUMENTS: [rc] lane needs a base;"
        ' fix: add base = "main" to [lanes.rc]; in .github/shipmill.toml'
    )


def test_a_refusal_as_said_reports_its_error_then_its_fix(tmp_path: Path) -> None:
    # entry.said tells a refusal's fix and next under its line since #3841
    refused = ops.refuse(ops.Code.BAD_ARGUMENTS, "[rc] lane needs a base", "add base to [lanes.rc]", ops.Next.GATE)
    stderr = printed(*entry.said(refused))
    assert detail(tmp_path, stderr) == (
        "shipmill plan failed: shipmill: BAD_ARGUMENTS: [rc] lane needs a base; fix: add base to [lanes.rc]"
    )


def test_an_error_with_no_fix_reports_as_before(tmp_path: Path) -> None:
    line = "shipmill: CHANGELOG.md line 12: a line outside an entry in [1.0.0rc1]"
    assert detail(tmp_path, printed(line)) == f"shipmill plan failed: {line}"


def test_a_line_after_the_planner_s_that_is_not_its_own_still_stops_the_watch(tmp_path: Path) -> None:
    # the planner's line must come last, its fix lines aside: anything after it is uvx's failure
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "shipmill.toml").write_text(watch_out.whole('mode = "release"\n'))
    at_origin_head(tmp_path)
    w = watch_out.watch(tmp_path, tool="t")
    stderr = printed("shipmill: bad", "shipmill: fix: do x", "error: uvx failed")
    with pytest.raises(watch_out.Refused):
        state_watch.bot_plan(w, "main", "release.yml", Spawned(stderr))
