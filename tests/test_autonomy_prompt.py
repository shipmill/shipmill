"""[agents] prompt sets no level (#3490), and the agent-autonomy upgrade that writes the agent
stages' defaults into [autonomy]"""

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli_command
from shipmill.agents import AgentsConfig
from shipmill.autonomy import Autonomy, AutonomyPolicy, Hold, Stage, StageKind
from shipmill.cli import main
from shipmill.config import CONFIG_PATH, land_autonomy_toml
from shipmill.doctor import doctor
from shipmill.errors import ReleaseError
from shipmill.github import UPGRADE_LABEL
from shipmill.ops.config_zones import stage_policy
from shipmill.ops.upgrade_issue import propose
from shipmill.policy import Policy, load
from shipmill.upgrades import UpgradeId, body, find, title

from .conftest import POLICY, FakeGitHub, Repo
from .test_autonomy_cli import levels
from .test_decide_cli import commit, zone_levels

LAND = Stage(StageKind.LAND)
FRAGMENTS = POLICY.replace("[changelog]\n", '[changelog]\nfragments = "changelog.d"\n')  # no other upgrade pending


def agents(prompt: str) -> str:
    return f"\n[agents]\nprompt = {json.dumps(prompt)}\n"


def parsed(text: str) -> AutonomyPolicy:
    return Policy.parse(tomllib.loads(POLICY + text), "shipmill.toml").autonomy


def write(root: Path, text: str) -> Path:
    path = root / CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


# -- the prompt's words set no level (#3490, D-232) ------------------------------------------

LANDING = [
    "/shipmill:github-issue-triage {repo} triage the new issues; merge when green",
    "/shipmill:github-issue-triage {repo} Merge  When\tGreen",
    "/shipmill:github-issue-triage {repo} triage and land",
    "/shipmill:github-issue-triage {repo} LAND the green ones, then tag 2.4.0",
    "/shipmill:github-issue-triage {repo} do not land anything",
]
OTHER = [
    "/shipmill:github-issue-triage {repo} triage the new issues; do not merge",
    "/shipmill:github-issue-triage {repo} keep landing pages; the landed fix; island; it lands",
    "/shipmill:github-issue-triage {repo} merge when CI is green",
]


@pytest.mark.parametrize("prompt", LANDING + OTHER)
def test_s040_6_every_reader_gives_land_its_default_whatever_the_prompt_says(tmp_path: Path, prompt: str) -> None:
    text = POLICY + agents(prompt)
    path = write(tmp_path, text)
    old = Policy.parse(tomllib.loads(text), "shipmill.toml")
    new = load(text, "shipmill.toml")
    assert old.agents is not None and new.agents is not None
    read = [old.autonomy, old.agents.autonomy, new.autonomy, new.agents.autonomy, AgentsConfig.load(tmp_path).autonomy]
    read.append(stage_policy(tomllib.loads(text), "shipmill.toml")[0])
    assert {a.configured(LAND) for a in read} == {Autonomy.PROPOSE}
    assert {r.source.value for a in read for r in a.levels(Hold()) if r.stage == "land"} == {"default"}
    assert land_autonomy_toml(tomllib.loads(text), path) == "propose"


@pytest.mark.parametrize("prompt", LANDING)
def test_s040_6_doctor_warns_that_the_words_set_no_level(repo: Repo, prompt: str) -> None:
    repo.write(repo.policy_file, POLICY + agents(prompt))
    found = [(c.status, c.detail) for c in doctor(repo.root, repo.github) if c.name == "autonomy"]
    assert found[0][0] == "PASS" and "land propose in agent sessions" in found[0][1]
    assert found[1:] == [
        (
            "WARN",
            'land is propose: "merge when green" or "land" in [agents] prompt sets no level any more. For the gate'
            ' to merge, add land = "act" to [autonomy]; to keep propose, run'
            f" `{cli_command()} upgrade --apply agent-autonomy`",
        )
    ]


@pytest.mark.parametrize("text", [agents(p) for p in OTHER] + [agents(LANDING[0]) + '\n[autonomy]\nland = "act"\n'])
def test_s040_6_doctor_is_quiet_without_the_words_or_with_a_level_set(repo: Repo, text: str) -> None:
    repo.write(repo.policy_file, POLICY + text)
    assert [c.status for c in doctor(repo.root, repo.github) if c.name == "autonomy"] == ["PASS"]


def test_s169_8_autonomy_and_decide_levels_read_no_level_from_the_prompt(
    repo: Repo,
) -> None:
    commit(repo, POLICY + agents("/shipmill:github-issue-triage {repo} merge when green"))
    stages = {s["stage"]: s for s in levels(repo)["stages"]}
    assert stages["land"] == {"stage": "land", "configured": "propose", "effective": "propose", "source": "default"}
    zones = {z["zone"]: z for z in zone_levels(repo)["zones"]}
    assert (zones["land"]["level"], zones["land"]["source"]) == ("ask", "autonomy")


# -- [agents] prs, deprecated (S-040-9) ------------------------------------------------------


@pytest.mark.parametrize(("value", "land"), [("true", "propose"), ("false", "propose"), ("true", "observe")])
def test_s040_9_prs_in_the_config_makes_doctor_warn_naming_autonomy_land(repo: Repo, value: str, land: str) -> None:
    text = POLICY + agents("triage {repo}") + f"prs = {value}\n" + f'\n[autonomy]\nland = "{land}"\n'
    repo.write(repo.policy_file, text)
    found = [(c.status, c.detail) for c in doctor(repo.root, repo.github) if c.name == "autonomy"]
    assert found[1:] == [
        (
            "WARN",
            f"[agents] prs is deprecated and ignored: [autonomy] land ({land}) decides whether the gate works on"
            " open pull requests, under propose or act, not under observe; delete prs",
        )
    ]
    repo.write(repo.policy_file, POLICY + agents("triage {repo}") + f'\n[autonomy]\nland = "{land}"\n')
    assert [c.status for c in doctor(repo.root, repo.github) if c.name == "autonomy"] == ["PASS"]


def test_s040_9_prs_is_accepted_and_ignored() -> None:
    policy = Policy.parse(tomllib.loads(POLICY + agents("triage {repo}") + "prs = true\n"), "shipmill.toml")
    assert policy.agents is not None and policy.agents.prs is True
    assert policy.agents.autonomy == policy.autonomy  # the gate reads the levels doctor and status read


@pytest.mark.parametrize("value", ["true", "false"])
def test_d63_a_config_from_before_spec_040_keeps_loading(tmp_path: Path, value: str) -> None:
    # a connected repo that never took the agent-autonomy upgrade: prs set, and no level (#3490)
    write(tmp_path, POLICY + agents("/shipmill:github-issue-triage {repo} merge when green") + f"prs = {value}\n")
    loaded = AgentsConfig.load(tmp_path)
    assert loaded.autonomy.configured(LAND) is Autonomy.PROPOSE


ROOT = Path(__file__).parent.parent
_TELLS_THE_PROMPT_READING = (
    ROOT / "src" / "shipmill" / "autonomy.py",
    ROOT / "src" / "shipmill" / "doctor.py",
    ROOT / "src" / "shipmill" / "upgrades.py",
    ROOT / "skills" / "github-ship-watch" / "scripts" / "watch_state.py",
    ROOT / "skills" / "shipmill-setup" / "scripts" / "setup_state.py",
    ROOT / "docs" / "specs" / "040-agent-autonomy.md",
)


@pytest.mark.parametrize("path", _TELLS_THE_PROMPT_READING, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_d63_nothing_promises_the_prompt_reading_ends_on_a_release_count(path: Path) -> None:
    text = " ".join(path.read_text(encoding="utf-8").split()).lower()
    assert "for one minor release" not in text
    assert "next minor" not in text


# -- the agent-autonomy upgrade (S-040-7) ----------------------------------------------------


def listed(root: Path, capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    assert main(["--repo", str(root), "upgrade", "--json"], github=FakeGitHub()) == 0
    found: list[dict[str, Any]] = json.loads(capsys.readouterr().out)
    return found


def test_s040_7_upgrade_lists_agent_autonomy_for_a_config_without_the_three_keys(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path, FRAGMENTS + agents("triage {repo}; merge when green"))
    [record] = listed(tmp_path, capsys)
    assert record["id"] == "agent-autonomy" and record["table"] == "autonomy"
    assert record["lines"] == ['triage = "act"', 'fix = "act"', 'land = "propose"']  # never the prompt's
    write(tmp_path, FRAGMENTS + agents("triage {repo}") + '\n[autonomy]\nrelease = "act"\n')
    [record] = listed(tmp_path, capsys)
    assert record["lines"] == ['triage = "act"', 'fix = "act"', 'land = "propose"']
    for key in ("triage", "fix", "land"):  # any of the three keys decides it
        write(tmp_path, FRAGMENTS + agents("triage {repo}") + f'\n[autonomy]\n{key} = "observe"\n')
        assert listed(tmp_path, capsys) == [], key
    write(tmp_path, FRAGMENTS)  # no [agents]: nothing reads the agent stages, so nothing to propose
    assert listed(tmp_path, capsys) == []


def test_s040_7_upgrade_text_lists_each_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(tmp_path, FRAGMENTS + agents("triage {repo}; land"))
    assert main(["--repo", str(tmp_path), "upgrade"], github=FakeGitHub()) == 0
    out = capsys.readouterr().out
    assert out.startswith("agent-autonomy (shipmill 0.78.0): ")  # the release that adds it, not 0.77.0
    assert (
        '  adds: [autonomy] triage = "act"\n  adds: [autonomy] fix = "act"\n  adds: [autonomy] land = "propose"\n'
        in out
    )


ODD = (
    "# the release policy  (two spaces, kept)\r\n"
    + FRAGMENTS.replace("\n", "\r\n").replace('name = "demo"', 'name   =   "demo"   # odd spacing')
    + "\r\n[autonomy]   # how far shipmill goes\r\n"
    + 'release = "propose"  # a person releases\r\n'
    + "deploy.production   = 'act'\r\n"
    + "# a comment about [agents], left above it\r\n"
    + "\r\n[agents]\r\n"
    + 'prompt = """\r\n/shipmill:github-issue-triage {repo}\r\n[autonomy]\r\nmerge when green"""\r\n'
)


def test_s040_7_apply_writes_the_three_keys_and_keeps_every_other_byte(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    environment = "\r\n[environments.production]\r\nlane = 'stable'\r\nworkflow = 'd.yml'\r\n"
    text = ODD.replace("\r\n[agents]\r\n", environment + "\r\n[agents]\r\n", 1)
    path = write(tmp_path, text)
    assert main(["--repo", str(tmp_path), "upgrade", "--apply", "agent-autonomy", "--json"]) == 0
    record = json.loads(capsys.readouterr().out)
    assert record["lines"] == ['triage = "act"', 'fix = "act"', 'land = "propose"']
    after = path.read_bytes().decode("utf-8")
    added = 'triage = "act"\r\nfix = "act"\r\nland = "propose"\r\n'
    anchor = "deploy.production   = 'act'\r\n"
    assert after == text.replace(anchor, anchor + added, 1)  # after the table's last line, the comment below it kept
    autonomy = Policy.parse(tomllib.loads(after), "shipmill.toml").autonomy
    assert (autonomy.triage, autonomy.fix, autonomy.land) == (Autonomy.ACT, Autonomy.ACT, Autonomy.PROPOSE)
    with pytest.raises(ReleaseError, match="agent-autonomy is already decided"):
        main(["--repo", str(tmp_path), "upgrade", "--apply", "agent-autonomy"])


def test_s040_7_apply_creates_autonomy_at_the_end_when_the_file_has_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = FRAGMENTS + agents("triage {repo}; do not merge").rstrip("\n")  # no newline at the end of the file
    path = write(tmp_path, text)
    assert main(["--repo", str(tmp_path), "upgrade", "--apply", "agent-autonomy"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [
        f"added {line} to [autonomy] in {CONFIG_PATH}" for line in ('triage = "act"', 'fix = "act"', 'land = "propose"')
    ]
    assert path.read_bytes().decode("utf-8") == (
        text + '\n\n[autonomy]\ntriage = "act"\nfix = "act"\nland = "propose"\n'
    )


def test_s040_7_apply_adds_autonomy_beside_a_sub_table_only(tmp_path: Path) -> None:
    environments = "\n[environments.production]\nlane = 'stable'\nworkflow = 'd.yml'\n"
    text = FRAGMENTS + environments + "\n[autonomy.deploy]\nproduction = 'propose'\n" + agents("triage {repo}")
    path = write(tmp_path, text)
    assert main(["--repo", str(tmp_path), "upgrade", "--apply", "agent-autonomy"]) == 0
    after = path.read_bytes().decode("utf-8")
    assert after == text + '\n[autonomy]\ntriage = "act"\nfix = "act"\nland = "propose"\n'
    assert Policy.parse(tomllib.loads(after), "x").autonomy.deploy  # the deploy level is kept


def test_s040_7_apply_refuses_a_config_without_agents(tmp_path: Path) -> None:
    write(tmp_path, FRAGMENTS)
    with pytest.raises(ReleaseError, match=r"agent-autonomy doesn't apply: \.github/shipmill\.toml has no \[agents\]"):
        main(["--repo", str(tmp_path), "upgrade", "--apply", "agent-autonomy"])


def test_s040_7_a_decided_issue_closes_naming_the_key_the_config_sets() -> None:
    upgrade = find(UpgradeId("agent-autonomy"))
    github = FakeGitHub()
    number = github.create_issue(title(upgrade), body(upgrade), (UPGRADE_LABEL,))
    raw = tomllib.loads(FRAGMENTS + agents("triage {repo}") + '\n[autonomy]\nland = "propose"\n')
    assert [p.issue for p in propose(raw, Autonomy.PROPOSE, github, "")] == [number]
    assert github.closed[number] == (
        "`[autonomy]` in `.github/shipmill.toml` sets `land`: agent-autonomy is decided, so this issue is done."
    )


def test_s040_7_the_issue_body_carries_the_configs_values() -> None:
    upgrade = find(UpgradeId("agent-autonomy"))
    raw = tomllib.loads(FRAGMENTS + agents("triage {repo}; merge when green"))
    text = body(upgrade, raw)
    assert '```toml\n[autonomy]\ntriage = "act"\nfix = "act"\nland = "propose"\n```' in text
    assert "It adds these lines under `[autonomy]` (the table too, when the file has none)" in text
    assert "sets any of `triage`, `fix`, `land`, to any value" in text
