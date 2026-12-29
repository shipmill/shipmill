"""Spec 052, as spec 176 leaves it: a key shipmill removed stops `plan` as any other key it doesn't know
(S-052-4, S-052-5), a write reads past it and names it (S-052-3), and the dropped criteria of specs 029
and 031 (S-052-13)"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from shipmill.host.checkout import gh_identity
from shipmill.policy.agents import Author
from shipmill.policy.table import CONFIG_PATH

from .conftest import POLICY, Repo, at_day
from .settings_files import settings_at

ROOT = Path(__file__).resolve().parents[1]
AGENTS = '\n[agents]\nprompt = "/shipmill:github-issue-triage {repo} triage the new issues"\nretry_hours = 12\n'


def soaked(text: str = POLICY, value: str = "3") -> str:
    """text with [lanes.stable] min_soak_days set"""
    assert 'promote_from = "rc"\n' in text
    return text.replace('promote_from = "rc"\n', f'promote_from = "rc"\nmin_soak_days = {value}\n')


def shipmill(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    """The CLI in its own process, as a workflow or the gate runs it"""
    return subprocess.run(
        [sys.executable, "-m", "shipmill", "--repo", str(repo.root), *args],
        capture_output=True,
        text=True,
        check=False,
    )


# -- S-052-3, S-052-5: a write reads past the key ------------------------------------------------


def test_s052_3_author_beside_plugin_update_reads(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + 'app_id = 7\nauthor = "decider"\nplugin_update = true\n')
    identity = gh_identity(repo.root)
    assert (identity.app_id, identity.author) == (7, Author.DECIDER)


def test_s052_5_app_login_says_the_refusal_once(repo: Repo) -> None:
    # app-login reads [agents] app_id through gh_identity; without app_id it exits 2 as before
    repo.write(repo.policy_file, POLICY + AGENTS + "plugin_update = true\n")
    done = shipmill(repo, "app-login")
    assert done.returncode == 2
    assert (
        done.stderr.count("shipmill: refused: [agents] plugin_update is no key shipmill reads (spec 166); delete it\n")
        == 1
    )
    assert "app-login needs [agents] app_id" in done.stdout


# -- S-052-4: a key no release knew still fails -------------------------------------------------


@pytest.mark.parametrize(
    ("text", "key"),
    [
        (POLICY.replace('promote_from = "rc"\n', 'promote_from = "rc"\nmin_soak_day = 3\n'), "min_soak_day"),
        (soaked().replace('promote_from = "rc"\n', 'promote_from = "rc"\nsoak = 3\n'), "soak"),
        (POLICY + AGENTS + "plugin_updates = true\n", "plugin_updates"),
        (POLICY + AGENTS + "plugin_update = true\nwhen = 1\n", "when"),
    ],
    ids=["stable typo", "stable unknown beside the refused key", "agents typo", "agents unknown beside it"],
)
def test_s052_4_a_key_no_release_knew_still_exits_2_naming_it(repo: Repo, text: str, key: str) -> None:
    repo.write(repo.policy_file, text)
    done = shipmill(repo, "plan", "--dry-run", "--event", "schedule")
    assert done.returncode == 2
    assert done.stdout == ""
    assert re.search(rf"unknown keys \[.*'{key}'.*\]", done.stderr), done.stderr
    assert "refused" not in done.stderr  # the load failed before any refusal was said


# -- S-052-5: a removed key ------------------


@pytest.mark.parametrize(
    ("text", "key"),
    [(soaked(), "min_soak_days"), (POLICY + AGENTS + "plugin_update = false\n", "plugin_update")],
    ids=["min_soak_days", "plugin_update"],
)
def test_s052_5_plan_refuses_a_removed_key_naming_it(repo: Repo, text: str, key: str) -> None:
    """Spec 174: a moved command reads the config by `policy.load`, to which a removed key is one it doesn't
    know, so `plan` stops before it decides and no lane releases"""
    repo.write(repo.policy_file, text)
    done = shipmill(repo, "plan", "--dry-run", "--event", "schedule", "--now", at_day(1).isoformat())
    assert (done.returncode, done.stdout) == (2, "")
    assert re.search(rf"unknown keys \['{key}'\]", done.stderr), done.stderr


def test_s052_5_shipmills_own_config_sets_no_refused_key() -> None:
    assert settings_at(ROOT / CONFIG_PATH).refused == ()


# -- S-052-7: a stable release by hand ----------------------------------------------------------


def test_s052_7_a_stable_release_by_hand_exits_2_naming_the_key(repo: Repo) -> None:
    repo.write(repo.policy_file, soaked())
    done = shipmill(repo, "plan", "--lane", "stable", "--event", "workflow_dispatch", "--dry-run")
    assert (done.returncode, done.stdout) == (2, "")  # no plan, so no release
    assert "unknown keys ['min_soak_days']" in done.stderr


# -- S-052-13: the criteria spec 052 replaces are dropped -----------------------------------------


@pytest.mark.parametrize(
    ("spec", "criterion", "replaced_by"),
    [
        ("029-stable-every-batch.md", "S-029-9", ("S-052-2", "S-052-5", "S-052-6", "S-052-7")),
        ("031-plugin-pinned-release.md", "S-031-22", ("S-052-3", "S-052-5")),
    ],
)
def test_s052_13_specs_029_and_031_mark_the_exit_2_dropped(
    spec: str, criterion: str, replaced_by: tuple[str, ...]
) -> None:
    text = (ROOT / "docs" / "specs" / spec).read_text(encoding="utf-8")
    criteria = text.split("## Acceptance criteria", 1)[1].split("\n## ", 1)[0]
    [line] = [ln for ln in criteria.splitlines() if ln.startswith(f"- {criterion}: ")]
    assert line.startswith(f"- {criterion}: dropped in #859, see "), line
    for replacement in replaced_by:
        assert replacement in line


@pytest.mark.parametrize("skill", sorted((ROOT / "skills").glob("*/SKILL.md")), ids=lambda p: p.parent.name)
def test_s052_5_no_skill_tells_an_agent_a_refused_key_exits_2(skill: Path) -> None:
    # an agent reading a skill expects the config to load with the key dropped, not exit 2
    text = " ".join(skill.read_text(encoding="utf-8").split())
    for key in ("min_soak_days", "plugin_update"):
        assert not re.search(rf"{key}[^|]{{0,120}}exits? 2", text), (skill, key)
