import re
import subprocess
import sys
from pathlib import Path

import pytest

from .shards import Shard

ROOT = Path(__file__).resolve().parent.parent


def test_the_groups_hold_every_test_once() -> None:
    ids = [f"tests/test_{f}.py::test_{t}[{p}]" for f in range(20) for t in range(30) for p in "abc"]
    for count in (1, 2, 3, 4, 7):
        groups = [Shard(i, count) for i in range(1, count + 1)]
        assert all(sum(g.holds(nodeid) for g in groups) == 1 for nodeid in ids)
        sizes = [sum(g.holds(nodeid) for nodeid in ids) for g in groups]
        assert max(sizes) - min(sizes) < len(ids) / count / 4  # near even


def test_a_shard_parses_n_of_m() -> None:
    assert Shard.parse("2/4") == Shard(2, 4)
    for bad in ("", "2", "2/", "/4", "0/4", "5/4", "a/4", "2/b", "-1/4", "2/4/1", " 2/4"):
        with pytest.raises(ValueError, match="a shard is N/M"):
            Shard.parse(bad)


def test_the_option_keeps_its_group_and_refuses_a_malformed_one() -> None:
    def collected(*args: str) -> subprocess.CompletedProcess[str]:
        command = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:xdist", "tests/test_shards.py"]
        return subprocess.run([*command, *args], cwd=ROOT, capture_output=True, text=True, check=False)

    whole = collected()
    assert whole.returncode == 0, whole.stdout + whole.stderr
    every = {line for line in whole.stdout.splitlines() if "::" in line}
    parts = [collected("--shard", f"{i}/2") for i in (1, 2)]
    held = [{line for line in part.stdout.splitlines() if "::" in line} for part in parts]
    assert held[0] | held[1] == every
    assert not held[0] & held[1]
    assert all(f"{len(every - h)} deselected" in part.stdout for h, part in zip(held, parts, strict=True) if every - h)

    refused = collected("--shard", "3/2")
    assert refused.returncode == 4
    assert "--shard: a shard is N/M with 1 <= N <= M, not 3/2" in refused.stderr


def test_the_groups_run_every_test_once_under_xdist() -> None:
    """CI runs each group with `-n auto`: every worker keeps the same tests, so the groups' passed
    counts add up to the whole run's (the summary shows no deselected count under xdist). The -k
    picks the two tests above by name, so the whole run's count is 2 without a run of its own (#3141)"""

    def passed(*args: str) -> int:
        command = [sys.executable, "-m", "pytest", "-q", "-n", "2", "--dist", "worksteal", "tests/test_shards.py"]
        run = subprocess.run(
            [*command, "-k", "groups_hold or parses", *args], cwd=ROOT, capture_output=True, text=True, check=False
        )
        assert run.returncode in (0, 5), run.stdout + run.stderr  # 5: a group that holds none of them
        found = re.search(r"(\d+) passed", run.stdout)
        return int(found[1]) if found else 0

    assert passed("--shard", "1/2") + passed("--shard", "2/2") == 2
