"""Spec 164 sections 2 and 3, S-164-14, S-164-17 and S-164-18: CI's pull-request run selects its
tests from the test map, every other run is whole, a failed run on main names each selection miss,
and merge-checks still reads `check` as proving"""

import json
import os
import subprocess
import sys
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from shipmill.domain.release.command_kind import Kind, coverage
from shipmill.domain.release.required_check import read
from shipmill.domain.release.workflow_file import jobs
from shipmill.host.workflow_files import package_scripts

from . import selection
from .selection import Checkout, misses
from .test_s164_selection import TESTS, A, commit, made_map, make_repo, write_map
from .testmap import FORMAT, MAP
from .workflow_yaml import Yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
CI_TEXT = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
CI: Any = Yaml(CI_TEXT, "ci.yml").mapping()
TEST_MAP: Any = Yaml((WORKFLOWS / "test-map.yml").read_text(encoding="utf-8"), "test-map.yml").mapping()
UV = '#!/bin/sh\nshift\nif [ "$1" = pytest ]; then shift; printf "%s\\n" "$@"; exit 0; fi\nshift\nexec "$PYTHON" "$@"\n'
PYTEST_JOBS = {"check": 1, "pytest-2": 2, "pytest-3": 3, "pytest-4": 4}
SELECTS = "github.event_name == 'pull_request' && !inputs.ref"
ON_MAIN_FAILED = "failure() && steps.pytest.outcome == 'failure' && github.event_name == 'push' && !inputs.ref"
FORMAT_KEY = "test-map-v${{ steps.map.outputs.format }}-"


def step(job: str, name: str) -> dict[str, Any]:
    found = [s for s in CI["jobs"][job]["steps"] if s.get("name") == name]
    assert len(found) == 1, (job, name)
    step: dict[str, Any] = found[0]
    return step


def names(job: str) -> list[str]:
    return [str(s.get("name") or s.get("run") or s.get("uses")) for s in CI["jobs"][job]["steps"]]


def run_bash(script: str, cwd: Path, tmp: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Run a step's script in cwd under bash -e, as GitHub runs it, with a uv (written under tmp)
    that prints pytest's arguments and runs python as this interpreter"""
    stub = tmp / "bin"
    stub.mkdir(exist_ok=True)
    uv = stub / "uv"
    uv.write_text(UV)
    uv.chmod(0o755)
    full = {**os.environ, "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}", "PYTHON": sys.executable, **env}
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=full, capture_output=True, text=True, check=False)


# --- S-164-14: the pull request's run selects, every other run is whole


def test_s164_14_the_job_names_stay_as_the_ruleset_names_them() -> None:
    assert set(PYTEST_JOBS) <= set(CI["jobs"])
    for job in PYTEST_JOBS:
        assert "name" not in CI["jobs"][job], job  # the check's context is the job's id


@pytest.mark.parametrize("job", PYTEST_JOBS)
def test_s164_14_only_a_pull_requests_own_run_selects(job: str) -> None:
    # a release's call of CI sees its caller's event, never workflow_call, and is the only run
    # with inputs.ref: so a push, a run by hand and a release's call, whatever its caller's
    # event, leave SELECT_TESTS false
    assert CI["jobs"][job]["env"]["SELECT_TESTS"] == "${{ " + SELECTS + " }}"
    assert step(job, "Restore the newest test map")["if"] == "env.SELECT_TESTS == 'true'"
    tests = step(job, "Run this group of the suite")
    assert tests["env"] == {"TEST_MAP": "${{ env.SELECT_TESTS == 'true' && 'test-map.json.gz' || '' }}"}


@pytest.mark.parametrize("job", PYTEST_JOBS)
def test_s164_14_the_newest_map_is_restored_before_the_tests(job: str) -> None:
    order = names(job)
    assert order.index("Read the test map's format and the commit's parent") < order.index(
        "Restore the newest test map"
    )
    assert order.index("Restore the newest test map") < order.index("Run this group of the suite")
    assert step(job, "Read the test map's format and the commit's parent")["id"] == "map"
    restore = step(job, "Restore the newest test map")
    assert restore["uses"].startswith("actions/cache/restore@")
    assert restore["continue-on-error"].split()[0] == "true"  # a cache that fails: the full suite runs
    # the path is part of the cache's version, so it is the path test-map.yml saved; the primary
    # key names no saved map (the merge commit's), so the restore key takes the newest
    saved = [s for s in TEST_MAP["jobs"]["combine"]["steps"] if s.get("name") == "Save the map"][0]["with"]
    assert restore["with"]["path"] == saved["path"] == MAP
    assert saved["key"] == FORMAT_KEY + "${{ github.sha }}"
    assert restore["with"]["restore-keys"] == FORMAT_KEY
    assert restore["with"]["key"] == FORMAT_KEY + "${{ github.sha }}"


@pytest.mark.parametrize("job", PYTEST_JOBS)
def test_s164_14_the_format_is_read_as_test_map_yml_reads_it(job: str, tmp_path: Path) -> None:
    script = step(job, "Read the test map's format and the commit's parent")["run"]
    combine = [s for s in TEST_MAP["jobs"]["combine"]["steps"] if s.get("id") == "map"][0]["run"]
    assert script.splitlines()[0] == combine.splitlines()[1]
    output = tmp_path / "output"
    done = run_bash(script, ROOT, tmp_path, GITHUB_OUTPUT=str(output))
    assert done.returncode == 0, done.stderr
    lines = output.read_text(encoding="utf-8").splitlines()
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD^"], capture_output=True, text=True, check=True)
    assert lines == [f"format={FORMAT}", f"parent={head.stdout.strip()}"]


@pytest.mark.parametrize(("job", "shard"), PYTEST_JOBS.items())
@pytest.mark.parametrize("selects", [True, False])
def test_s164_14_pytest_gets_the_map_on_a_pull_request_and_nothing_otherwise(
    job: str, shard: int, selects: bool, tmp_path: Path
) -> None:
    script = step(job, "Run this group of the suite")["run"]
    done = run_bash(script, tmp_path, tmp_path, TEST_MAP=MAP if selects else "")
    assert done.returncode == 0, done.stderr
    whole = ["-q", "-n", "auto", "--dist", "worksteal", "--shard", f"{shard}/4"]
    assert done.stdout.splitlines() == whole + ([f"--test-map-select={MAP}"] if selects else [])


PROJECT_CONFTEST = """\
import json
import os


def pytest_addoption(parser):  # as tests/conftest.py registers them, found through testpaths alone
    parser.addoption("--shard", default=None)
    parser.addoption("--test-map-select", default=None)


def pytest_configure(config):
    if not hasattr(config, "workerinput"):
        options = {"shard": config.getoption("--shard"), "select": config.getoption("--test-map-select")}
        with open(os.environ["OPTIONS_OUT"], "w") as out:
            json.dump(options, out)
"""


@pytest.mark.parametrize(("job", "shard"), PYTEST_JOBS.items())
@pytest.mark.parametrize("selects", [True, False])
def test_s164_14_real_pytest_reads_the_steps_options_with_the_map_restored(
    job: str, shard: int, selects: bool, tmp_path: Path
) -> None:
    # pytest preparses its arguments before tests/conftest.py registers --shard and
    # --test-map-select: a map file that exists, passed as a separate word, reads as a path to
    # test, so testpaths and its conftest.py are skipped and both options are unrecognized
    # (#3327's first CI run). The step runs real pytest here, with the map restored beside it
    root = tmp_path / "checkout"
    (root / "tests").mkdir(parents=True)
    (root / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\n', encoding="utf-8")
    (root / "tests" / "conftest.py").write_text(PROJECT_CONFTEST, encoding="utf-8")
    (root / "tests" / "test_x.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    (root / MAP).write_bytes(b"restored")
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "uv").write_text('#!/bin/sh\nshift\nexec "$PYTHON" -m "$@"\n')  # uv run pytest: python -m pytest
    (stub / "uv").chmod(0o755)
    out = tmp_path / "options.json"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "COVERAGE_"))}
    env |= {
        "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}",
        "PYTHON": sys.executable,
        "PYTEST_XDIST_AUTO_NUM_WORKERS": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OPTIONS_OUT": str(out),
        "TEST_MAP": MAP if selects else "",
    }
    script = step(job, "Run this group of the suite")["run"]
    done = subprocess.run(["bash", "-e", "-c", script], cwd=root, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 passed" in done.stdout
    assert json.loads(out.read_text(encoding="utf-8")) == {"shard": f"{shard}/4", "select": MAP if selects else None}


def test_s164_14_a_pull_request_without_a_map_runs_the_full_suite_not_none(tmp_path: Path) -> None:
    # the restore found nothing: --test-map-select names a file that isn't there
    found = selection.select(tmp_path / MAP, ["tests/test_a.py::test_a"], Checkout(tmp_path))
    assert found.cause is not None and found.cause.startswith("no map restored")
    assert set(found.kept) == {"tests/test_a.py::test_a"}


# --- S-164-17: a failed run on main names each selection miss


@pytest.mark.parametrize("job", PYTEST_JOBS)
def test_s164_17_a_failed_pytest_step_on_main_restores_the_parents_map_exactly(job: str) -> None:
    order = names(job)
    tests = order.index("Run this group of the suite")
    assert order[tests + 1 : tests + 3] == [
        "Restore the parent's test map",
        "Name each failed test the selection would have left out",
    ]
    restore = step(job, "Restore the parent's test map")
    assert restore["if"] == ON_MAIN_FAILED
    assert restore["uses"].startswith("actions/cache/restore@")
    assert restore["with"] == {"path": MAP, "key": FORMAT_KEY + "${{ steps.map.outputs.parent }}"}  # no restore key
    assert step(job, "Run this group of the suite")["id"] == "pytest"


@pytest.mark.parametrize("job", PYTEST_JOBS)
def test_s164_17_the_miss_step_never_changes_the_jobs_result(job: str) -> None:
    # it runs only after the pytest step failed, so a green job stays green; continue-on-error
    # keeps its own failure from mattering, and the job is already red
    for name in ("Restore the parent's test map", "Name each failed test the selection would have left out"):
        found = step(job, name)
        assert found["if"] == ON_MAIN_FAILED
        assert found["continue-on-error"].split()[0] == "true"
    miss = step(job, "Name each failed test the selection would have left out")
    assert miss["env"] == {"PARENT": "${{ steps.map.outputs.parent }}"}
    assert miss["run"] == f'uv run python -m tests.selection miss --parent "$PARENT" {MAP}'


def test_s164_17_the_miss_step_runs_from_the_checkout(tmp_path: Path) -> None:
    script = step("pytest-2", "Name each failed test the selection would have left out")["run"]
    parent = "0" * 40
    done = run_bash(script, ROOT, tmp_path, PARENT=parent)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("selection miss: unknown, ")


@pytest.fixture
def merged(tmp_path: Path) -> tuple[Path, Path, str]:
    """A checkout whose head changed g's body in src/pkg/a.py, the map saved for its parent, and
    the parent"""
    root = tmp_path / "repo"
    parent = make_repo(root)
    commit(root, {"src/pkg/a.py": A.replace("b = 2", "b = 3")})
    return root, write_map(tmp_path / MAP, made_map(parent)), parent


def test_s164_17_a_failed_test_the_selection_left_out_is_a_miss(merged: tuple[Path, Path, str]) -> None:
    root, path, parent = merged
    failed = [TESTS["f"], TESTS["g"], TESTS["h"]]  # g ran the changed function; f and h didn't
    assert misses(path, parent, failed, Checkout(root)) == [
        f"selection miss: {TESTS['f']}",
        f"selection miss: {TESTS['h']}",
    ]


def test_s164_17_failed_tests_the_selection_kept_are_no_miss(merged: tuple[Path, Path, str]) -> None:
    root, path, parent = merged
    failed = [TESTS["g"], TESTS["spawn"], "tests/test_new.py::test_added"]  # changed, always-run, unmapped
    assert misses(path, parent, failed, Checkout(root)) == ["no selection miss"]


def test_s164_17_no_map_for_the_parent_is_unknown(tmp_path: Path) -> None:
    parent = "a" * 40
    assert misses(tmp_path / MAP, parent, [TESTS["f"]], Checkout(tmp_path)) == [
        f"selection miss: unknown, no map for {parent}"
    ]


def test_s164_17_a_map_of_another_commit_is_unknown(merged: tuple[Path, Path, str]) -> None:
    root, path, parent = merged
    other = "b" * 40
    assert misses(path, other, [TESTS["f"]], Checkout(root)) == [
        f"selection miss: unknown, the map restored is of {parent}, not of {other}"
    ]


def test_s164_17_a_diff_that_runs_the_full_suite_leaves_no_miss(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    parent = make_repo(root)
    commit(root, {"pyproject.toml": "[project]\n"})
    path = write_map(tmp_path / MAP, made_map(parent))
    assert misses(path, parent, [TESTS["f"]], Checkout(root)) == ["no selection miss"]


def test_s164_17_the_entry_reads_pytests_record_of_the_failed_tests(
    merged: tuple[Path, Path, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, path, parent = merged
    record = tmp_path / "lastfailed"
    record.write_text(json.dumps({TESTS["f"]: True, TESTS["g"]: True}), encoding="utf-8")
    argv = ["miss", "--parent", parent, "--failed", str(record), str(path)]
    assert selection.main(argv, root) == 0
    assert capsys.readouterr().out == f"selection miss: {TESTS['f']}\n"


def test_s164_17_the_entry_defaults_to_pytests_cache_in_the_checkout(
    merged: tuple[Path, Path, str], capsys: pytest.CaptureFixture[str]
) -> None:
    root, path, parent = merged
    assert selection.main(["miss", "--parent", parent, str(path)], root) == 0  # no record: no failed test
    assert capsys.readouterr().out == "no selection miss\n"
    (root / selection.LAST_FAILED).parent.mkdir(parents=True)
    (root / selection.LAST_FAILED).write_text(json.dumps({TESTS["h"]: True}), encoding="utf-8")
    assert selection.main(["miss", "--parent", parent, str(path)], root) == 0
    assert capsys.readouterr().out == f"selection miss: {TESTS['h']}\n"


# --- S-164-18: merge-checks reads check as proving


def test_s164_18_merge_checks_reads_check_as_proving_with_the_selection_in_place() -> None:
    (job,) = (job for job in jobs(CI_TEXT) if job.id == "check")
    commands = read(CI_TEXT, job, partial(package_scripts, ROOT)).commands
    assert str(coverage(commands)) == "tests, type check, lint"
    (tests,) = (c for c in commands if c.kind is Kind.TESTS)
    assert "--test-map-select" in tests.text and "--shard 1/4" in tests.text
    miss = [c for c in commands if "tests.selection miss" in c.text]
    assert [c.kind for c in miss] == [Kind.UNKNOWN]  # under continue-on-error it proves nothing
