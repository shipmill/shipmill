"""#1995: base_red.py reads the default branch through gh alone; a failing base_red.py stops the
watch with its own message, and a failed fetch wins over it. The --open-items read that started
it beside the fetch is dropped in #3048 (see D-205); the full report keeps these rules. The runs
use test_watch_item's checkout and fake gh"""

import sys
from pathlib import Path

from tests.test_watch_item import FAKE_GH, Host

ROOT = Path(__file__).resolve().parents[1]
READERS = ("commands/script_base__red.py", "forge/branch_gh.py", "forge/merge_reads.py", "forge/red_checks.py")
GREEN = 'elif args[:1] == ["api"] and "/commits/" in joined:'
# base_red.py's first read of the default branch's head fails, for good (no transient retry)
RED = (
    'elif args[:1] == ["api"] and "/commits/" in joined:\n'
    '    sys.stderr.write("gh: Not Found (HTTP 404)\\n")\n'
    "    sys.exit(1)\n"
)


def failing_base_red(tmp_path: Path) -> None:
    assert GREEN in FAKE_GH
    fake = FAKE_GH.replace(GREEN, RED + GREEN, 1).replace("{python}", sys.executable)
    (tmp_path / "fakes" / "gh").write_text(fake, encoding="utf-8")


def base_red_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[:1] == ["api"] and "/commits/" in " ".join(c)]


def test_1995_base_red_reads_no_git() -> None:
    """`script base-red` runs no git of its own: it reads the branch through gh, never the fetched refs"""
    for name in READERS:
        text = (ROOT / "src" / "shipmill" / name).read_text(encoding="utf-8")
        assert '"git"' not in text and "host.git" not in text, name


def test_1995_a_failing_base_red_stops_the_watch_with_its_own_message(tmp_path: Path) -> None:
    host = Host(tmp_path)
    failing_base_red(tmp_path)
    proc, calls = host.watch()
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "error: script base-red failed: gh api" in proc.stderr
    assert "Not Found (HTTP 404)" in proc.stderr
    assert base_red_calls(calls)


def test_1995_a_failed_fetch_still_wins_over_a_failing_base_red(tmp_path: Path) -> None:
    """The first failure in source order stops the watch: the fetch's error is the one printed"""
    host = Host(tmp_path)
    failing_base_red(tmp_path)
    host.git("remote", "set-url", "origin", str(tmp_path / "gone.git"))
    proc, _ = host.watch()
    assert proc.returncode == 2
    assert proc.stdout == ""
    errors = [line for line in proc.stderr.splitlines() if line.startswith("error: ")]
    assert len(errors) == 1 and errors[0].startswith("error: git fetch"), proc.stderr
    assert "base-red" not in proc.stderr
