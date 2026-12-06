"""#2256: `shipmill status --json` (watch_state.py's full report) took over 600 s on a busy
repo. The time went to reads made one after another: triage_state.py and intake_state.py
after every other section, and inside intake_state.py spec 027's goal report, whose
metrics.py read each release, pull request, and batch of deciders in turn. Now the full
report starts triage_state.py at once and intake_state.py once the landing branch is
fetched, beside the other sections, and metrics.py runs those reads a few at a time. The
rows, their order, and a failing read's own error line stay as they were"""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.test_metrics import FakeGitHub, by_name, commit, day, ok, page, pull, release, window
from tests.test_metrics import mx as mx  # noqa: F401 (the fixture)
from tests.test_watch_item import FAKE_GH, Host

JOINED = 'joined = " ".join(args)\n'
assert JOINED in FAKE_GH
# FAKE_BESIDE: intake_state.py's first read waits for triage_state.py's to have started, which
# only a report that runs them at once lets happen; FAKE_FAIL: the read that fails, "triage"
# (triage_state.py's open issues) or "intake" (intake_state.py's issues); FAKE_SLOW: the read
# that answers late, so the others end first
FAKE = FAKE_GH.replace(
    JOINED,
    JOINED
    + """import time
triage_read = args[:2] == ["api", "graphql"] and "open:" in joined
intake_read = args[:2] == ["api", "graphql"] and "issues(" in joined and not triage_read
beside = os.environ.get("FAKE_BESIDE")
if beside and triage_read:
    open(beside, "w").close()
if beside and intake_read:
    waited = 0.0
    while not os.path.exists(beside):
        if waited > 30:
            sys.stderr.write("triage_state.py never ran beside intake_state.py\\n")
            sys.exit(1)
        time.sleep(0.05)
        waited += 0.05
failing = os.environ.get("FAKE_FAIL")
if (failing == "triage" and triage_read) or (failing == "intake" and intake_read):
    sys.stderr.write("HTTP 401: Bad credentials (" + failing + ")\\n")
    sys.exit(1)
slow = os.environ.get("FAKE_SLOW")
if (slow == "triage" and triage_read) or (slow == "intake" and intake_read):
    time.sleep(1.5)
""",
)


class Fake(Host):
    """test_watch_item's checkout and fake gh, with the waits and failures above"""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        (tmp_path / "fakes" / "gh").write_text(FAKE.replace("{python}", sys.executable), encoding="utf-8")
        self.tmp = tmp_path

    def report(self, **fake: str) -> tuple[int, list[str], str]:
        """The full report as `shipmill status --json` runs it, with the FAKE_ settings given"""
        before = dict(self.env)
        self.env.update({f"FAKE_{key.upper()}": value for key, value in fake.items()})
        try:
            proc, _ = self.watch()
        finally:
            self.env.clear()
            self.env.update(before)
        return proc.returncode, proc.stdout.splitlines(), proc.stderr


@pytest.fixture(scope="module")
def fake(tmp_path_factory: pytest.TempPathFactory) -> Fake:
    return Fake(tmp_path_factory.mktemp("json-time"))


@pytest.fixture(scope="module")
def plain(fake: Fake) -> list[str]:
    code, rows, err = fake.report()
    assert code in (0, 1), err
    return rows


def test_2256_the_full_report_runs_triage_state_and_intake_state_at_once(fake: Fake, plain: list[str]) -> None:
    """intake_state.py's read waits for triage_state.py's to start: a report that ran
    triage_state.py only after intake_state.py ended would fail here"""
    marker = fake.tmp / "triage-started"
    code, rows, err = fake.report(beside=str(marker))
    assert code in (0, 1), err
    assert marker.exists()
    assert rows == plain


@pytest.mark.parametrize("slow", ["triage", "intake"])
def test_2256_the_rows_are_the_same_whichever_read_ends_last(fake: Fake, plain: list[str], slow: str) -> None:
    code, rows, err = fake.report(slow=slow)
    assert code in (0, 1), err
    assert rows == plain
    assert {"ISSUES", "TRIAGE_MODE", "CHAIN_UNREADABLE", "HOLD"} <= {json.loads(r)["state"] for r in rows}


def test_2256_the_full_report_is_byte_identical_over_runs(fake: Fake, plain: list[str]) -> None:
    for _ in range(2):
        code, rows, err = fake.report()
        assert code in (0, 1), err
        assert rows == plain


def test_2256_a_failing_triage_read_still_ends_the_watch_with_its_own_message(fake: Fake) -> None:
    code, rows, err = fake.report(fail="triage")
    assert code == 2
    assert rows == []
    assert "error: triage_state.py:" in err and "Bad credentials (triage)" in err
    assert "intake_state.py" not in err  # the intake read, started beside it, ended well and says nothing


def test_2256_a_failing_intake_read_still_ends_the_watch_with_its_own_message(fake: Fake) -> None:
    code, rows, err = fake.report(fail="intake")
    assert code == 2
    assert rows == []
    assert "error: intake_state.py failed with exit 2" in err and "Bad credentials (intake)" in err
    assert "triage_state.py" not in err  # read after the intake's lines, as before: never printed


# -- metrics.py ------------------------------------------------------------------------------


def test_2256_each_keeps_the_items_order_whatever_order_the_reads_end_in(mx: ModuleType) -> None:
    def read(n: int) -> int:
        time.sleep(0.05 * (4 - n))  # the first item ends last
        return n * 10

    assert mx.each(read, [0, 1, 2, 3]) == [0, 10, 20, 30]


def test_2256_each_runs_its_reads_at_once(mx: ModuleType) -> None:
    met = threading.Barrier(3, timeout=10)  # a serial read would wait here for good, then break

    def read(n: int) -> int:
        met.wait()
        return n

    assert mx.each(read, [1, 2, 3]) == [1, 2, 3]


def test_2256_each_raises_the_first_failure_in_the_items_order(mx: ModuleType) -> None:
    def read(n: int) -> int:
        if n == 1:
            time.sleep(0.2)  # fails after the later item's failure
            raise SystemExit("first")
        if n == 2:
            raise SystemExit("second")
        return n

    with pytest.raises(SystemExit, match="first"):
        mx.each(read, [0, 1, 2, 3])


def test_2256_each_reads_one_item_on_the_callers_thread(mx: ModuleType) -> None:
    caller = threading.get_ident()
    assert mx.each(lambda n: (n, threading.get_ident()), [7]) == [(7, caller)]
    assert mx.each(lambda n: n, []) == []


class ManyReleases(FakeGitHub):
    """Three stable releases in the window, each shipping one PR whose commits are paged;
    the compares meet at a barrier, which only reads run at once pass, and the first release's
    and the first PR's reads answer last"""

    SHIPS = {"v1.0.1": "c1", "v1.0.2": "c2", "v1.1.0": "c3"}
    PREVIOUS = {"v1.0.1": "v1.0.0", "v1.0.2": "v1.0.1", "v1.1.0": "v1.0.2"}

    def __init__(self, mx: ModuleType, barrier: threading.Barrier | None = None) -> None:
        super().__init__(mx)
        self.barrier = barrier

    def releases(self, v: dict[str, Any]) -> dict[str, Any]:
        found = [release("v1.1.0", day(5)), release("v1.0.2", day(10)), release("v1.0.1", day(20))]
        return ok({"releases": page([*found, release("v1.0.0", day(40))])})

    def compare(self, v: dict[str, Any]) -> dict[str, Any]:
        tag = v["head"].removeprefix("refs/tags/")
        assert v["base"] == f"refs/tags/{self.PREVIOUS[tag]}"
        if self.barrier is not None:
            self.barrier.wait()
        if tag == "v1.1.0":  # the first in the window's order
            time.sleep(0.2)
        oid = self.SHIPS[tag]
        return ok({"base": {"compare": {"commits": page([{"oid": oid, "committedDate": day(25)}])}}})

    def line(self, v: dict[str, Any]) -> dict[str, Any]:
        return ok({"line": {"compare": {"status": "BEHIND" if v["head"] == "refs/tags/v1.0.2" else "AHEAD"}}})

    def pulls(self, v: dict[str, Any]) -> dict[str, Any]:
        found = [
            pull(3, day(6), "c3", first=day(8), more="p3"),
            pull(2, day(11), "c2", first=day(12), more="p2"),
            pull(1, day(21), "c1", first=day(22), more="p1"),
        ]
        return ok({"pullRequests": page(found)})

    def pull_commits(self, v: dict[str, Any]) -> dict[str, Any]:
        if v["number"] == 3:
            time.sleep(0.2)
        message = "Last\n\nClaude-Session: https://x" if v["number"] == 2 else "Last"
        return ok({"pullRequest": {"commits": page([commit(day(7), message)])}})


def test_2256_metrics_reads_the_releases_at_once_and_measures_the_same(mx: ModuleType) -> None:
    w = window(mx)
    met = mx.fetch(
        "o/r", w, frozenset(), "incident", "release-blocker", run=ManyReleases(mx, threading.Barrier(3, timeout=10))
    )
    plain = mx.fetch("o/r", w, frozenset(), "incident", "release-blocker", run=ManyReleases(mx))
    assert met.shipped == plain.shipped == {"v1.1.0": {"c3"}, "v1.0.2": {"c2"}, "v1.0.1": {"c1"}}
    assert list(met.shipped) == ["v1.1.0", "v1.0.2", "v1.0.1"]  # the releases' order, as a serial read keeps it
    assert met.hotfixes == plain.hotfixes == {"v1.0.2"}
    assert [p["number"] for p in met.pulls] == [3, 2, 1]
    assert mx.measures(met, w) == mx.measures(plain, w)
    found = by_name(mx, met)
    assert found["Agent share"].extra["agent_made"] == 1  # PR 2's second page of commits was read
    assert found["Change failure rate"].value == pytest.approx(1 / 3)  # v1.0.2, the one hotfix of three
