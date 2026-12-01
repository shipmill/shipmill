"""#1967: landing as the App (spec 054) across owners. GitHub passes `secrets: inherit` only to
a reusable workflow in the caller's own organization or enterprise, so a repository whose owner
isn't `shipmill` that opts in to `shipmill/shipmill`'s land.yml gets an empty SHIPMILL_LAND_KEY.
doctor's landing row fails for it, `init --land-as-app` refuses it, and land.yml's empty-key
error names the owner rule. The owner is read from origin, never from the network"""

import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.doctor import CALLER, Check, doctor
from shipmill.errors import ReleaseError

from .conftest import Repo
from .test_doctor_landing import CALLER_TEXT, OPTED_IN, WITH_APP, FakeRules, rule, ruleset
from .test_land_environment import APP_POLICY, KEY_STEP, _bash

OTHER = "someone/app"
LOCAL_COPY = OPTED_IN.replace("shipmill/shipmill/.github/workflows/land.yml@v0", "./.github/workflows/land.yml")


def _rows(repo: Repo, slug: str, caller: str, config: str = WITH_APP) -> tuple[list[Check], FakeRules]:
    reader = FakeRules(rules={"main": [rule("pull_request", 7)]}, sets={7: ruleset("protect main", (42, "always"))})
    repo.write(str(CALLER), caller)
    repo.write(repo.policy_file, config)
    rows = [c for c in doctor(repo.root, repo.github, repo=slug, rules=lambda: reader) if c.name == "landing"]
    return rows, reader


def test_doctor_fails_the_opt_in_to_shipmills_land_yml_from_another_owner(repo: Repo) -> None:
    [row], _ = _rows(repo, OTHER, OPTED_IN)  # one FAIL alone: the App's bypass lists don't matter
    assert row.status == "FAIL"
    assert "land-environment: shipmill-land" in row.detail
    assert "shipmill/shipmill/.github/workflows/land.yml" in row.detail
    assert "someone" in row.detail and "organization or enterprise" in row.detail
    assert "drop land-environment" in row.detail and "workflow token" in row.detail


@pytest.mark.parametrize(
    ("slug", "caller"),
    [
        ("ShipMill/app", OPTED_IN),  # GitHub's owners compare case-insensitively
        (OTHER, LOCAL_COPY),  # a land job that calls a land.yml of its own repository
        (OTHER, CALLER_TEXT),  # no opt-in: land pushes with the workflow token
    ],
)
def test_doctor_leaves_shipmills_own_owner_a_local_land_yml_and_no_opt_in_alone(
    repo: Repo, slug: str, caller: str
) -> None:
    rows, _ = _rows(repo, slug, caller)
    assert rows and not [c for c in rows if "organization or enterprise" in c.detail], rows
    assert [c for c in rows if c.detail.startswith("main")]  # the rules are read, as before


def _origin(repo: Repo, slug: str) -> None:
    repo.git.run("remote", "set-url", "origin", f"https://github.com/{slug}.git")


def test_init_land_as_app_from_another_owner_exits_2_and_writes_nothing(repo: Repo) -> None:
    assert main(["--repo", str(repo.root), "init", "--force"]) == 0
    repo.write(repo.policy_file, repo.read(repo.policy_file) + APP_POLICY)
    before = (repo.root / CALLER).read_bytes()
    _origin(repo, OTHER)
    with pytest.raises(ReleaseError, match=r"someone.*organization or enterprise.*Nothing was written"):
        main(["--repo", str(repo.root), "init", "--caller", "--force", "--land-as-app"])
    assert (repo.root / CALLER).read_bytes() == before
    # the full init too, before any write, exit 2
    (repo.root / CALLER).unlink()
    (repo.root / ".github" / "shipmill.toml").unlink()
    argv = [sys.executable, "-m", "shipmill", "--repo", str(repo.root), "init", "--land-as-app"]
    out = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert out.returncode == 2
    assert not (repo.root / CALLER).exists() and not (repo.root / ".github" / "shipmill.toml").exists()


def test_init_land_as_app_under_the_shipmill_owner_in_any_case_is_allowed(repo: Repo) -> None:
    assert main(["--repo", str(repo.root), "init", "--force"]) == 0
    repo.write(repo.policy_file, repo.read(repo.policy_file) + APP_POLICY)
    _origin(repo, "SHIPMILL/app")
    assert main(["--repo", str(repo.root), "init", "--caller", "--force", "--land-as-app"]) == 0
    assert "land-environment: shipmill-land" in repo.read(str(CALLER))


def test_land_yml_empty_key_error_names_the_owner_rule(tmp_path: Path) -> None:
    proc, _ = _bash(KEY_STEP, tmp_path, {"KEY": "", "ENVIRONMENT": "shipmill-land"})
    assert proc.returncode == 1
    assert "organization or enterprise" in proc.stdout
