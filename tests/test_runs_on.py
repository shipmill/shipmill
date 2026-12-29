"""Spec 015: the release workflows' `runs-on` input and `shipmill init --runs-on`"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.caller import CALLER, OPERATE_CALLER
from shipmill.policy.callers import RunsOn, operate_caller_text

from .conftest import Repo
from .connecting import main

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
GOLDEN = Path(__file__).parent / "golden" / "release.yml"
EXPRESSION = "${{ startsWith(inputs.runs-on, '[') && fromJSON(inputs.runs-on) || inputs.runs-on }}"
SETTLE_GROUP = "${{ github.event_name == 'push' && 'shipmill-settle' || format('shipmill-settle-{0}', github.run_id) }}"


def _jobs(text: str) -> dict[str, str]:
    """Each job's block, by name, from a workflow's `jobs:` mapping"""
    body = text.split("\njobs:\n", 1)[1]
    names = list(re.finditer(r"^  ([A-Za-z0-9_-]+):\n", body, re.MULTILINE))
    return {m[1]: body[m.end() : n.start() if n else len(body)] for m, n in zip(names, [*names[1:], None], strict=True)}


@pytest.mark.parametrize(
    ("workflow", "jobs"),
    [
        ("prepare.yml", ["settle", "prepare", "propose"]),
        ("land.yml", ["land", "close-proposal", "cleanup", "upgrade", "milestone"]),
    ],
)
def test_s015_1_every_release_job_runs_on_the_input(workflow: str, jobs: list[str]) -> None:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    inputs = text.split("    inputs:\n", 1)[1].split("    outputs:\n", 1)[0].split("\njobs:\n", 1)[0]
    assert (
        "      runs-on:\n"
        '        description: "The runner for every job: a label, or a JSON list of labels"\n'
        "        type: string\n"
        '        default: "ubuntu-latest"\n'
    ) in inputs
    found = _jobs(text)
    assert list(found) == jobs
    for name, block in found.items():
        assert re.findall(r"^    runs-on: (.+)$", block, re.MULTILINE) == [EXPRESSION], name
    if workflow == "prepare.yml":  # D-1: the settle job's group is the one it had
        assert f"      group: {SETTLE_GROUP}\n      cancel-in-progress: true\n" in found["settle"]


def test_s015_1_the_repos_own_release_workflow_keeps_the_default() -> None:
    assert "runs-on" not in (WORKFLOWS / "release.yml").read_text(encoding="utf-8")


def _unscheduled() -> str:
    """The pinned file without its hourly tick: since spec 029 the policy init writes needs no
    tick (S-029-11), so init writes no schedule; every other byte is the one written before"""
    golden = GOLDEN.read_text(encoding="utf-8")
    tick = '  schedule:\n    - cron: "7 * * * *" # hourly: the policy decides whether a lane\'s window is open\n'
    assert tick in golden
    return golden.replace(tick, "")


def test_s015_2_init_without_runs_on_writes_the_release_workflow_it_wrote_before(repo: Repo) -> None:
    assert main(["--repo", str(repo.root), "init", "--force"]) == 0
    written = (repo.root / CALLER).read_bytes()
    assert written == _unscheduled().encode("utf-8")
    assert b"runs-on" not in written and b"schedule:" not in written


@pytest.mark.parametrize(
    ("given", "line"),
    [("self-hosted", "runs-on: self-hosted"), ('["self-hosted", "linux"]', """runs-on: '["self-hosted","linux"]'""")],
)
def test_s015_3_init_runs_on_passes_the_runner_to_prepare_and_land(repo: Repo, given: str, line: str) -> None:
    assert main(["--repo", str(repo.root), "init", "--force", "--runs-on", given]) == 0
    jobs = _jobs((repo.root / CALLER).read_text(encoding="utf-8"))
    for name in ("prepare", "land"):
        with_ = jobs[name].split("    with:\n", 1)[1].split("    permissions:\n", 1)[0]
        assert f"      {line}\n" in with_, name
    assert "runs-on" not in jobs["ci"]
    # apart from the two lines, the file is the one written without the flag
    text = (repo.root / CALLER).read_text(encoding="utf-8")
    assert text.replace(f"      {line}\n", "") == _unscheduled()


def test_s015_3_a_list_reaches_the_input_as_the_json_it_names() -> None:
    written = RunsOn.parse('["self-hosted", "linux", "it\'s"]').yaml()
    assert written == """'["self-hosted","linux","it''s"]'"""
    assert json.loads(written[1:-1].replace("''", "'")) == ["self-hosted", "linux", "it's"]


@pytest.mark.parametrize(
    ("label", "written"),
    [
        ("self-hosted", "self-hosted"),
        ("ubuntu-22.04", "ubuntu-22.04"),
        ("Linux_X64", "Linux_X64"),
        # bare, YAML reads these as a bool, a null, a number, or a mapping that doesn't parse
        ("true", "'true'"),
        ("False", "'False'"),
        ("null", "'null'"),
        ("~", "'~'"),
        ("123", "'123'"),
        ("0x1F", "'0x1F'"),
        (".inf", "'.inf'"),
        ("1e3", "'1e3'"),
        ("yes", "'yes'"),
        ("foo:", "'foo:'"),
    ],
)
def test_s015_3_a_label_reaches_the_input_as_the_string_it_names(repo: Repo, label: str, written: str) -> None:
    assert RunsOn.parse(label).yaml() == written
    assert main(["--repo", str(repo.root), "init", "--force", "--runs-on", label]) == 0
    jobs = _jobs((repo.root / CALLER).read_text(encoding="utf-8"))
    for name in ("prepare", "land"):
        assert f"      runs-on: {written}\n" in jobs[name], name


INVALID = [
    "",
    "self hosted",
    "self-hosted\t",
    "'self-hosted'",
    '"self-hosted"',
    "self-hosted,linux",
    "[self-hosted]",
    '["self-hosted",',
    "[]",
    '[""]',
    '["self-hosted", 1]',
    '[["self-hosted"]]',
    '[{"group": "x"}]',
    "*self-hosted",
]


@pytest.mark.parametrize("value", INVALID)
@pytest.mark.parametrize("flags", [[], ["--force"], ["--operate"], ["--operate", "--force"], ["--no-fragments"]])
def test_s015_4_init_refuses_a_malformed_runner_and_writes_nothing(repo: Repo, value: str, flags: list[str]) -> None:
    (repo.root / ".github" / "shipmill.toml").unlink()
    before = sorted(p.relative_to(repo.root) for p in repo.root.rglob("*") if ".git" not in p.parts)
    with pytest.raises(ShipmillError, match=re.escape(f"--runs-on {value!r}")):
        main(["--repo", str(repo.root), "init", *flags, "--runs-on", value])
    after = sorted(p.relative_to(repo.root) for p in repo.root.rglob("*") if ".git" not in p.parts)
    assert after == before


def test_s015_4_the_cli_exits_2_naming_the_value(repo: Repo) -> None:
    (repo.root / ".github" / "shipmill.toml").unlink()
    argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), "init", "--runs-on", "self hosted"]
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert out.returncode == 2
    assert "--runs-on 'self hosted' is not a runner label" in out.stdout
    assert not (repo.root / CALLER).exists() and not (repo.root / ".github" / "shipmill.toml").exists()


def test_operate_job_runs_on_the_input() -> None:
    """#2275: operate.yml takes the same runs-on input as prepare.yml and land.yml"""
    text = (WORKFLOWS / "operate.yml").read_text(encoding="utf-8")
    inputs = text.split("    inputs:\n", 1)[1].split("    secrets:\n", 1)[0]
    assert (
        "      runs-on:\n"
        '        description: "The runner for the job: a label, or a JSON list of labels"\n'
        "        type: string\n"
        '        default: "ubuntu-latest"\n'
    ) in inputs
    found = _jobs(text)
    assert list(found) == ["operate"]
    assert re.findall(r"^    runs-on: (.+)$", found["operate"], re.MULTILINE) == [EXPRESSION]


def test_init_operate_without_runs_on_writes_the_caller_it_wrote_before(repo: Repo) -> None:
    assert main(["--repo", str(repo.root), "init", "--operate"]) == 0
    written = (repo.root / OPERATE_CALLER).read_text(encoding="utf-8")
    assert written == operate_caller_text()
    assert "runs-on" not in written


@pytest.mark.parametrize(
    ("given", "line"),
    [("self-hosted", "runs-on: self-hosted"), ('["self-hosted", "linux"]', """runs-on: '["self-hosted","linux"]'""")],
)
def test_init_operate_runs_on_passes_the_runner_to_operate(repo: Repo, given: str, line: str) -> None:
    """#2275: the one line under the operate job's with:, and every other byte as without it"""
    assert main(["--repo", str(repo.root), "init", "--operate", "--runs-on", given]) == 0
    text = (repo.root / OPERATE_CALLER).read_text(encoding="utf-8")
    with_ = _jobs(text)["operate"].split("    with:\n", 1)[1].split("    permissions:\n", 1)[0]
    assert with_.endswith(f"      {line}\n")
    assert text.replace(f"      {line}\n", "") == operate_caller_text()
    assert text == operate_caller_text(runs_on=RunsOn.parse(given))


def test_a_label_and_a_list_parse_to_their_labels() -> None:
    assert RunsOn.parse("self-hosted") == RunsOn(("self-hosted",), listed=False)
    assert RunsOn.parse('["self-hosted","linux"]') == RunsOn(("self-hosted", "linux"), listed=True)
    assert RunsOn.parse('["one"]').yaml() == """'["one"]'"""
