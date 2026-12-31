"""#3966: the gate check in `shipmill factory --json` names `checkout`, the folder the gate's launchd job runs
in, read from the job's own definition (its `--repo`, else its WorkingDirectory), for the states on, off,
failing and stalled, and null for missing, off a Mac, and wherever the check has no state. The text line
stays as it was. The job's read is the host's parameter (D-208), so a test passes a job definition"""

import os
import plistlib
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from shipmill.commands import factory
from shipmill.domain.gate.launchd_job import TOOLS, job
from shipmill.ops.host_checks import Check, GateState
from tests import test_app
from tests.test_factory_only_gate import LaunchdOnly, Unread, no_apps, no_gate_cli, no_judge
from tests.test_s169_factory import host, shipmill
from tests.test_status_picture import NOW, app_repo

TOOL_PATHS = [Path("/opt/bin") / name for name in TOOLS]


def written(repo: str, checkout: Path, home: Path) -> Mapping[str, object]:
    """The job as `shipmill launchd` writes it, its plist's document read back"""
    made = job(repo, checkout, "shipmill@latest", TOOL_PATHS, [], home)
    found = plistlib.loads(made.document)
    assert isinstance(found, dict)
    return found


def test_the_checkout_is_the_jobs_repo_then_its_working_directory(tmp_path: Path) -> None:
    other = tmp_path / "elsewhere"
    made = written(test_app.REPO, other, tmp_path)
    assert factory.job_checkout(made) == str(other)
    assert factory.job_checkout({"WorkingDirectory": str(other)}) == str(other)
    assert factory.job_checkout({"ProgramArguments": ["uvx", "shipmill", "--repo", str(other), "gate", "o/n"]}) == str(
        other
    )
    assert factory.job_checkout({"ProgramArguments": ["uvx", "shipmill", "gate", "o/n"]}) is None
    assert factory.job_checkout(None) is None


def only_gate(
    tmp_path: Path,
    loaded: bool,
    folder: Path | None,
    platform: str = "darwin",
    definition: Mapping[str, object] | None = None,
) -> dict[str, object]:
    """`factory --only gate` on a Mac whose gate job, as `shipmill launchd` writes it, runs in folder (None: no
    job); definition, when given, is the job the host's read hands the check in place of the plist's"""
    root, home = app_repo(tmp_path)
    if folder is not None:
        made = job(test_app.REPO, folder, "shipmill@latest", TOOL_PATHS, [], home)
        made.plist.parent.mkdir(parents=True, exist_ok=True)
        made.plist.write_bytes(made.document)
    given = host(
        tmp_path,
        Unread(),
        home=home,
        platform=platform,
        run=LaunchdOnly(loaded),
        uid=os.getuid(),
        now=lambda: NOW,
        judge=no_judge,
    )
    given = replace(given, apps=no_apps, gate_cli=no_gate_cli)
    if definition is not None:
        given = replace(given, job=lambda repo, at: definition)
    ran = shipmill(given, "factory", "--repo", str(root), "--only", "gate")
    (entry,) = ran.answer["checks"]
    assert isinstance(entry, dict)
    return entry


@pytest.mark.parametrize(("loaded", "state"), [(True, "on"), (False, "off")])
def test_a_job_run_in_another_checkout_names_that_checkout(tmp_path: Path, loaded: bool, state: str) -> None:
    """The issue's Check: with the job's folder set to a checkout other than the gate's usual worktree, the
    field names that checkout"""
    other = tmp_path / "other-checkout"
    entry = only_gate(tmp_path, loaded, other)
    assert entry["state"] == state
    assert entry["checkout"] == str(other)
    assert str(other) not in str(entry["value"])  # the text line stays as it was


def test_the_checkout_comes_from_the_job_definition_the_host_reads(tmp_path: Path) -> None:
    """D-208: the job's read is a parameter, so a test hands the check a definition"""
    other = tmp_path / "handed"
    entry = only_gate(tmp_path, True, tmp_path / "web", definition=written(test_app.REPO, other, tmp_path))
    assert entry["checkout"] == str(other)


def test_a_missing_job_gives_a_null_checkout(tmp_path: Path) -> None:
    entry = only_gate(tmp_path, True, None)
    assert entry["state"] == "missing"
    assert entry["checkout"] is None


def test_off_a_mac_the_checkout_is_null(tmp_path: Path) -> None:
    entry = only_gate(tmp_path, True, None, platform="linux")
    assert "state" not in entry
    assert entry["checkout"] is None


def test_only_the_gate_check_carries_the_checkout() -> None:
    found = [Check("gate", True, "OK, launchd", state=GateState.ON), Check("prune", True, "never ran here")]
    gate_entry, prune_entry = factory.answered("o/n", found, (), "/src/other").checks
    assert gate_entry["checkout"] == "/src/other"
    assert "checkout" not in prune_entry
