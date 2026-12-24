"""Spec 164 section 1, S-164-4: the test-map workflow, .github/workflows/test-map.yml, and the
build's two rules in tests/testmap.py it runs: a shard's pytest exit, and the combine of the
shards' parts into one map"""

import gzip
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands._evals.suite import Yaml

from . import testmap
from .testmap import FORMAT, MAP, CombineError, built, combine, main

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "test-map.yml"
TEXT = WORKFLOW.read_text(encoding="utf-8")
DOC: Any = Yaml(TEXT, "test-map.yml").mapping()
CI: Any = Yaml((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"), "ci.yml").mapping()
SHA = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"


def part(name: str, tests: list[str], **fields: Any) -> dict[str, Any]:
    found: dict[str, Any] = {
        "format": FORMAT,
        "commit": SHA,
        "coverage": "7.13.0",
        "python": "3.14.2",
        "part": name,
        "tests": tests,
        "files": {},
        "reads": {},
        "listed": {},
        "spawning": [],
        "git": [],
        "failed": [],
        "audit_errors": 0,
    }
    found.update(fields)
    return found


def function(name: str, first: int, last: int, tests: list[int]) -> dict[str, Any]:
    return {"name": name, "first": first, "last": last, "tests": tests}


# two shards' workers: a part's indices point into its own test list
ONE = part(
    "gw0-aaaa",
    ["tests/test_b.py::test_b", "tests/test_d.py::test_d"],
    files={
        "src/shipmill/m.py": {
            "tests": [0, 1],
            "functions": [function("f", 1, 4, [0]), function("f.<locals>.g", 2, 3, []), function("h", 6, 7, [1])],
        }
    },
    reads={"docs/flow.md": {"r": [1]}},
    listed={"src": [0]},
    spawning=[1],
    failed=[0],
    audit_errors=1,
)
TWO = part(
    "gw1-bbbb",
    ["tests/test_a.py::test_a", "tests/test_c.py::test_c"],
    files={
        "src/shipmill/m.py": {
            "tests": [1],
            "functions": [function("f", 1, 4, [1]), function("f.<locals>.g", 2, 3, [1]), function("h", 6, 7, [])],
        },
        "skills/s.py": {"tests": [0], "functions": []},
    },
    reads={"docs/flow.md": {"r": [0], "w": [1]}},
    listed={"src": [1], "docs": [0]},
    git=[0],
    audit_errors=2,
)


def write_part(folder: Path, found: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with gzip.open(folder / f"part-{found['part']}.json.gz", "wt", encoding="utf-8") as out:
        json.dump(found, out)


def read_map(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as source:
        found: dict[str, Any] = json.load(source)
    return found


def test_s164_4_the_parts_combine_into_one_map_with_remapped_indices() -> None:
    found = combine([ONE, TWO], SHA)
    a, b, c, d = (
        "tests/test_a.py::test_a",
        "tests/test_b.py::test_b",
        "tests/test_c.py::test_c",
        "tests/test_d.py::test_d",
    )
    assert found["tests"] == [a, b, c, d]
    assert {k: found[k] for k in ("format", "commit", "coverage", "python")} == {
        "format": FORMAT,
        "commit": SHA,
        "coverage": "7.13.0",
        "python": "3.14.2",
    }
    assert found["parts"] == ["gw0-aaaa", "gw1-bbbb"]
    assert found["files"] == {
        "skills/s.py": {"tests": [0], "functions": []},
        "src/shipmill/m.py": {
            "tests": [1, 2, 3],
            "functions": [function("f", 1, 4, [1, 2]), function("f.<locals>.g", 2, 3, [2]), function("h", 6, 7, [3])],
        },
    }
    assert found["reads"] == {"docs/flow.md": {"r": [0, 3], "w": [2]}}
    assert found["listed"] == {"docs": [0], "src": [1, 2]}
    assert (found["spawning"], found["git"], found["failed"]) == ([3], [0], [1])
    assert found["audit_errors"] == 3


def test_s164_4_combine_reads_one_folder_per_shard_and_writes_the_map(tmp_path: Path) -> None:
    write_part(tmp_path / "parts" / "test-map-shard-1", ONE)
    write_part(tmp_path / "parts" / "test-map-shard-2", TWO)
    out = tmp_path / MAP
    assert main(["combine", "--shards", "2", "--commit", SHA, str(tmp_path / "parts"), str(out)]) == 0
    assert read_map(out) == combine([ONE, TWO])


@pytest.mark.parametrize("empty", [False, True])
def test_s164_4_a_shard_that_left_no_part_fails_and_writes_no_map(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], empty: bool
) -> None:
    write_part(tmp_path / "parts" / "test-map-shard-1", ONE)
    write_part(tmp_path / "parts" / "test-map-shard-3", TWO)
    if empty:
        (tmp_path / "parts" / "test-map-shard-2").mkdir()
    out = tmp_path / MAP
    assert main(["combine", "--shards", "3", str(tmp_path / "parts"), str(out)]) == 1
    assert "shard 2/3 left no map part" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(
    ("parts", "commit", "why"),
    [
        ([ONE, {**TWO, "commit": OTHER}], None, "the parts disagree on commit"),
        ([ONE, {**TWO, "format": FORMAT + 1}], None, "the parts disagree on format"),
        ([ONE, {**TWO, "coverage": "7.14.0"}], None, "the parts disagree on coverage"),
        ([ONE, {**TWO, "python": "3.14.3"}], None, "the parts disagree on python"),
        ([{**ONE, "format": FORMAT + 1}], None, f"this combine writes {FORMAT}"),
        ([{**ONE, "commit": None}, {**TWO, "commit": None}], None, "the parts name no commit"),
        ([ONE, TWO], OTHER, f"the parts were built at {SHA}, not {OTHER}"),
        ([], None, "no map part to combine"),
        ([{**ONE, "failed": [5]}], None, "part 'gw0-aaaa' is malformed"),
    ],
)
def test_s164_4_parts_that_cant_make_one_map_are_refused(
    parts: list[dict[str, Any]], commit: str | None, why: str
) -> None:
    with pytest.raises(CombineError, match=why.replace("(", r"\(")):
        combine(parts, commit)


def test_s164_4_a_mismatched_part_fails_the_combine_and_writes_no_map(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_part(tmp_path / "parts" / "test-map-shard-1", ONE)
    write_part(tmp_path / "parts" / "test-map-shard-2", {**TWO, "commit": OTHER})
    out = tmp_path / MAP
    assert main(["combine", "--shards", "2", str(tmp_path / "parts"), str(out)]) == 1
    assert "the parts disagree on commit" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("corrupt", [b"not gzip", b"truncated", b"bad deflate"])
def test_s164_4_a_part_that_isnt_a_map_part_fails_the_combine_and_writes_no_map(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], corrupt: bytes
) -> None:
    write_part(tmp_path / "parts" / "test-map-shard-1", ONE)
    whole = gzip.compress(json.dumps(TWO).encode() * 20)
    damaged = {
        b"not gzip": b"{}",
        b"truncated": whole[: len(whole) // 2],
        b"bad deflate": whole[:12] + bytes(b ^ 0x5A for b in whole[12:-8]) + whole[-8:],
    }[corrupt]
    shard = tmp_path / "parts" / "test-map-shard-2"
    shard.mkdir(parents=True)
    (shard / "part-gw1-bbbb.json.gz").write_bytes(damaged)
    out = tmp_path / MAP
    assert main(["combine", "--shards", "2", str(tmp_path / "parts"), str(out)]) == 1
    assert "not a map part" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("code", [0, 1])
def test_s164_4_pytest_exit_0_or_1_leaves_a_map(code: int) -> None:
    assert built(code)
    assert main(["exit", str(code)]) == 0


@pytest.mark.parametrize("code", [2, 3, 4, 5, 137, -9])
def test_s164_4_any_other_pytest_exit_fails_the_shard(code: int) -> None:
    assert not built(code)
    assert main(["exit", str(code)]) != 0


def run_step(script: str, tmp_path: Path, pytest_exit: int) -> subprocess.CompletedProcess[str]:
    """Run a shard step's script under bash -e, as GitHub runs it, with a uv that runs pytest as
    an exit code and python as this interpreter"""
    stub = tmp_path / "bin"
    stub.mkdir(exist_ok=True)
    uv = stub / "uv"
    uv.write_text('#!/bin/sh\nshift\nif [ "$1" = pytest ]; then exit "$PYTEST_EXIT"; fi\nshift\nexec "$PYTHON" "$@"\n')
    uv.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
        "PYTEST_EXIT": str(pytest_exit),
        "PYTHON": sys.executable,
        "RUNNER_TEMP": str(tmp_path),
        "SHARD": "1",
    }
    return subprocess.run(["bash", "-e", "-c", script], cwd=ROOT, env=env, capture_output=True, text=True, check=False)


def shard_steps() -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = DOC["jobs"]["shard"]["steps"]
    return steps


def step(steps: list[dict[str, Any]], name: str) -> dict[str, Any]:
    found = [s for s in steps if s.get("name") == name]
    assert len(found) == 1, name
    return found[0]


@pytest.mark.parametrize(("pytest_exit", "passed"), [(0, True), (1, True), (2, False), (5, False)])
def test_s164_4_the_shard_step_reads_pytests_exit_before_failing(
    tmp_path: Path, pytest_exit: int, passed: bool
) -> None:
    done = run_step(step(shard_steps(), "Build this shard's map parts")["run"], tmp_path, pytest_exit)
    assert (done.returncode == 0) is passed, done.stdout + done.stderr
    assert f"pytest exited {pytest_exit}" in done.stdout + done.stderr


def test_s164_4_the_entry_runs_from_the_checkout() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "tests.testmap", "format"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert (done.returncode, done.stdout) == (0, f"{FORMAT}\n"), done.stderr


def test_s164_4_runs_on_every_push_to_main_and_by_hand_reading_only() -> None:
    assert DOC["on"] == {"push": {"branches": ["main"]}, "workflow_dispatch": None}
    assert DOC["permissions"] == {"contents": "read"}
    assert "pull_request" not in TEXT  # apart from CI: it only builds the map


def test_s164_4_builds_the_map_in_4_shards_with_the_c_tracer() -> None:
    job = DOC["jobs"]["shard"]
    assert job["strategy"]["matrix"]["shard"] == ["1", "2", "3", "4"]
    assert job["env"] == {"COVERAGE_CORE": "ctrace"}
    steps = shard_steps()
    assert steps[0]["uses"].startswith("actions/checkout@")
    assert steps[0]["with"]["fetch-depth"].split()[0] == "0"  # the whole history, as CI checks out
    script = step(steps, "Build this shard's map parts")["run"]
    assert (
        'uv run pytest -q -n auto --dist worksteal --shard "$SHARD/4" --test-map-build "$RUNNER_TEMP/test-map"'
        " || code=$?" in script
    )
    upload = step(steps, "Upload this shard's map parts")
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["with"]["name"] == "test-map-shard-${{ matrix.shard }}"  # one artifact per shard
    assert upload["with"]["if-no-files-found"] == "error"
    assert testmap.SHARD_FOLDER.format(index="${{ matrix.shard }}") == upload["with"]["name"]


def test_s164_4_combines_every_shards_parts_and_saves_the_map_under_its_format_and_commit() -> None:
    job = DOC["jobs"]["combine"]
    assert job["needs"] == "shard"
    download = step(job["steps"], "Download the shards' map parts")
    assert download["with"] == {"pattern": "test-map-shard-*", "path": "${{ runner.temp }}/test-map"}
    combined = step(job["steps"], "Combine the parts into one map")
    assert combined["id"] == "map"
    assert combined["run"].splitlines() == [
        f'uv run python -m tests.testmap combine --shards 4 --commit "$GITHUB_SHA" "$RUNNER_TEMP/test-map" {MAP}',
        'echo "format=$(uv run python -m tests.testmap format)" >> "$GITHUB_OUTPUT"',
    ]
    save = step(job["steps"], "Save the map")
    assert save["uses"].startswith("actions/cache/save@")
    assert save["with"] == {"path": MAP, "key": "test-map-v${{ steps.map.outputs.format }}-${{ github.sha }}"}


def test_s164_4_every_job_pins_uv_and_python_as_ci_does() -> None:
    pinned = [s for s in CI["jobs"]["check"]["steps"] if str(s.get("uses", "")).startswith("astral-sh/setup-uv@")]
    assert len(pinned) == 1
    for name, job in DOC["jobs"].items():
        setups = [s for s in job["steps"] if str(s.get("uses", "")).startswith("astral-sh/setup-uv@")]
        assert setups == pinned, name
        assert {"run": "uv sync --locked"} in job["steps"], name
