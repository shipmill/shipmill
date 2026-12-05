"""#1995: `status --summary` and `queue` read watch_state.py --open-items, whose longest read
left, base_red.py, waited for the landing branch's fetch though it reads the default branch
through gh alone. It starts beside the fetch now; the rows, and which failure stops the watch,
are as before. The runs use test_watch_item's checkout and fake gh"""

import sys
from pathlib import Path

from tests.test_watch_item import FAKE_GH, OPEN_ITEMS, Host, read_by_status

ROOT = Path(__file__).resolve().parents[1]
BASE_RED = ROOT / "skills" / "github-pr-triage" / "scripts" / "base_red.py"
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
    """The early start holds while base_red.py runs no git of its own: it reads the branch
    through gh, which needs the checkout's remote, never the fetched refs"""
    text = BASE_RED.read_text(encoding="utf-8")
    assert '"git"' not in text and "'git'" not in text


def test_1995_open_items_prints_the_rows_it_printed_before(tmp_path: Path) -> None:
    """The rows are the full report's, in its order, byte for byte (the full report still
    runs base_red.py after the fetch)"""
    host = Host(tmp_path)
    full, _ = host.watch()
    found, calls = host.watch("--open-items")
    assert found.returncode in (0, 1) and found.stderr == "", found.stderr
    assert base_red_calls(calls)
    every, shown = full.stdout.splitlines(), found.stdout.splitlines()
    assert shown and [line for line in every if line in shown] == shown  # the full report's, in its order
    for number in OPEN_ITEMS:
        assert [line for line in shown if read_by_status(line, number)] == [
            line for line in every if read_by_status(line, number)
        ], number
    for _ in range(3):  # however the reads interleave, the same bytes
        again, _ = host.watch("--open-items")
        assert (again.stdout, again.stderr, again.returncode) == (found.stdout, found.stderr, found.returncode)


def test_1995_a_failing_base_red_stops_the_watch_with_its_own_message(tmp_path: Path) -> None:
    host = Host(tmp_path)
    failing_base_red(tmp_path)
    proc, calls = host.watch("--open-items")
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "error: base_red.py failed with exit" in proc.stderr
    assert "Not Found (HTTP 404)" in proc.stderr
    assert base_red_calls(calls)


def test_1995_a_failed_fetch_still_wins_over_a_failing_base_red(tmp_path: Path) -> None:
    """The first failure in source order stops the watch, not the first to finish: base_red.py
    started beside the fetch and failed, and the fetch's error is the one printed"""
    host = Host(tmp_path)
    failing_base_red(tmp_path)
    host.git("remote", "set-url", "origin", str(tmp_path / "gone.git"))
    proc, calls = host.watch("--open-items")
    assert proc.returncode == 2
    assert proc.stdout == ""
    errors = [line for line in proc.stderr.splitlines() if line.startswith("error: ")]
    assert len(errors) == 1 and errors[0].startswith("error: git fetch"), proc.stderr
    assert "base_red.py" not in proc.stderr
    assert base_red_calls(calls)  # it ran beside the fetch (#1995)
