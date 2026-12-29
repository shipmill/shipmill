"""Spec 036, #638: [agents.roles] in .github/shipmill.toml and `shipmill roles`, which prints
who receives each step an agent can't do (S-036-1 to S-036-4)"""

import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from shipmill.commands import roles as roles_command
from shipmill.domain.errors import ShipmillError
from shipmill.host.checkout import gate_agents, gh_identity
from shipmill.policy.agents import RolesConfig
from shipmill.policy.roles import GATE_MAINTAINER

from .conftest import POLICY, Repo, at_origin_head
from .doctoring import doctor
from .moved_commands import Ran, answer, command, refused_by, text

ROOT = Path(__file__).resolve().parents[1]
AGENTS = '\n[agents]\nprompt = "/shipmill:github-issue-triage {repo} triage the new issues"\n'
SPEC = """
[agents.roles]
maintainer = ["octocat"]
infra = ["octocat", "hubot"]
legal = ["@example-org/legal"]
accounting = []
"""


def host(login: str) -> Callable[[], str]:
    return lambda: login


HOST = host("hostuser")


def unreadable() -> str:
    raise ShipmillError("gh api user -q failed: HTTP 401: Bad credentials")


def ran(repo: Repo, *flags: str, login: Callable[[], str] = HOST, environ: dict[str, str] | None = None) -> Ran:
    at_origin_head(repo.root)
    return command(roles_command, "--repo", str(repo.root), *flags, login=login, environ=environ or {})


def roles(repo: Repo, *flags: str, login: Callable[[], str] = HOST) -> str:
    return text(ran(repo, *(flags or ("--text",)), login=login))


def roles_json(repo: Repo, login: Callable[[], str] = HOST) -> dict[str, object]:
    found: dict[str, object] = answer(ran(repo, "--json", login=login))["roles"]
    return found


def cli(repo: Repo, name: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    at_origin_head(repo.root)
    return subprocess.run(
        [sys.executable, "-c", "from shipmill.commands.entry import run; run()", "--repo", str(repo.root), name],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def git_alone(tmp_path: Path) -> str:
    """A PATH that finds git, which names the checkout's top (#3489), and no gh"""
    found = shutil.which("git")
    assert found is not None
    folder = tmp_path / "git-alone"
    folder.mkdir()
    (folder / "git").symlink_to(found)
    return str(folder)


# -- S-036-1: the table loads, and `shipmill roles --json` prints each role --------------------


def test_s036_1_the_specs_table_loads_and_roles_json_prints_each_role(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + SPEC)
    config = repo.policy.agents
    assert config is not None
    assert [str(r.name) for r in config.roles.roles] == ["maintainer", "infra", "legal", "accounting"]
    assert roles_json(repo) == {
        "maintainer": {"users": ["octocat"], "teams": [], "fallback": False},
        "infra": {"users": ["octocat", "hubot"], "teams": [], "fallback": False},
        "legal": {"users": [], "teams": ["@example-org/legal"], "fallback": False},
        "accounting": {"users": ["octocat"], "teams": [], "fallback": True},
    }


def test_s036_1_maintainer_is_present_when_the_table_doesnt_name_it(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + '\n[agents.roles]\ninfra = ["hubot", "@acme/ops"]\n')
    assert roles_json(repo) == {
        "maintainer": {"users": ["hostuser"], "teams": [], "fallback": False},
        "infra": {"users": ["hubot"], "teams": ["@acme/ops"], "fallback": False},
    }


@pytest.mark.parametrize("config", [POLICY, POLICY + AGENTS], ids=["no-agents", "no-roles"])
def test_s036_1_a_config_without_roles_loads_as_before_with_only_the_maintainer(repo: Repo, config: str) -> None:
    repo.write(repo.policy_file, config)
    if "[agents]" in config:
        assert gate_agents(repo.root, "acme/app").roles == RolesConfig()
    assert roles_json(repo) == {"maintainer": {"users": ["hostuser"], "teams": [], "fallback": False}}


def test_s036_1_roles_prints_one_line_per_role_maintainer_first(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + SPEC.replace('maintainer = ["octocat"]\n', ""))
    assert roles(repo) == (
        "maintainer: @hostuser\ninfra: @octocat @hubot\nlegal: @example-org/legal\naccounting: @hostuser (fallback)\n"
    )


def test_s036_1_roles_flags_prints_the_role_arguments_triage_state_takes(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + SPEC)
    assert roles(repo, "--flags") == (
        "--role maintainer=octocat --role infra=octocat,hubot --role legal=@example-org/legal"
        " --role accounting=octocat\n"
    )


def test_s036_1_shipmills_own_config_loads() -> None:
    gate_agents(ROOT, "acme/app")


# -- S-036-2: a malformed table exits 2 from doctor and roles, naming [agents.roles] and the key -


MALFORMED = {
    "not-a-table": ('roles = "octocat"', "[agents.roles] must be a table"),
    "role-name": ('[agents.roles]\nInfra = ["octocat"]', "[agents.roles] 'Infra': a role name is"),
    "role-name-long": (f'[agents.roles]\n{"a" * 46} = ["octocat"]', f"[agents.roles] '{'a' * 46}'"),
    "a-string": ('[agents.roles]\ninfra = "octocat"', "[agents.roles] infra must be an array"),
    "a-number": ("[agents.roles]\ninfra = 3", "[agents.roles] infra must be an array"),
    "a-number-in-array": ('[agents.roles]\ninfra = ["octocat", 3]', "[agents.roles] infra must be an array"),
    "inline-table": (
        '[agents.roles]\ninfra = { agent = "ops" }',
        "[agents.roles] infra: agent-filled roles aren't supported yet",
    ),
    "filler": ('[agents.roles]\ninfra = ["octo cat"]', "[agents.roles] infra: 'octo cat' is neither a GitHub login"),
    "slash": ('[agents.roles]\ninfra = ["octo/cat"]', "[agents.roles] infra: 'octo/cat' is neither"),
    "bad-team": ('[agents.roles]\nlegal = ["@example-org"]', "[agents.roles] legal: '@example-org' is neither"),
    "team-dot": ('[agents.roles]\nlegal = ["@acme/le.gal"]', "[agents.roles] legal: '@acme/le.gal' is neither"),
    "bot": (
        '[agents.roles]\ninfra = ["shipmill-bot[bot]"]',
        "[agents.roles] infra: 'shipmill-bot[bot]' is an App's bot",
    ),
    "twice": ('[agents.roles]\ninfra = ["octocat", "OctoCat"]', "[agents.roles] infra lists OctoCat twice"),
    "team-twice": (
        '[agents.roles]\nlegal = ["@acme/legal", "@ACME/Legal"]',
        "[agents.roles] legal lists @ACME/Legal twice",
    ),
    "maintainer-teams-only": (
        '[agents.roles]\nmaintainer = ["@acme/core"]',
        "[agents.roles] maintainer lists only teams",
    ),
}


@pytest.mark.parametrize("case", sorted(MALFORMED))
def test_s036_2_doctor_and_roles_exit_2_naming_agents_roles_and_the_key(repo: Repo, case: str) -> None:
    table, message = MALFORMED[case]
    repo.write(repo.policy_file, POLICY + AGENTS + table + "\n")
    done = cli(repo, "doctor")
    assert done.returncode == 2, (done.stdout, done.stderr)
    assert json.loads(done.stdout)["refusals"][0]["message"].startswith(message), done.stdout
    assert refused_by(ran(repo)).startswith(message)


@pytest.mark.parametrize("case", sorted(MALFORMED))
def test_s036_2_every_reader_of_agents_refuses_it(repo: Repo, case: str) -> None:
    table, message = MALFORMED[case]
    repo.write(repo.policy_file, POLICY + AGENTS + table + "\n")
    readers = (
        lambda: gate_agents(repo.root, "acme/app"),
        lambda: gh_identity(repo.root),
        lambda: doctor(repo.root),
        lambda: repo.policy,
    )
    for read in readers:
        with pytest.raises(ShipmillError) as caught:
            read()
        assert str(caught.value).startswith(message)


def test_s036_2_well_formed_fillers_are_accepted(repo: Repo) -> None:
    table = '[agents.roles]\nmaintainer = ["a", "a-b-c", "@acme/core"]\nops = ["@my-org/team_1-x", "Z9"]\n'
    repo.write(repo.policy_file, POLICY + AGENTS + table)
    assert roles_json(repo) == {
        "maintainer": {"users": ["a", "a-b-c"], "teams": ["@acme/core"], "fallback": False},
        "ops": {"users": ["Z9"], "teams": ["@my-org/team_1-x"], "fallback": False},
    }


# -- S-036-3: an empty role falls back to the maintainer ---------------------------------------


def test_s036_3_an_empty_role_resolves_to_the_maintainers_fillers_marked_fallback(repo: Repo) -> None:
    table = '[agents.roles]\nmaintainer = ["octocat", "@acme/core"]\naccounting = []\n'
    repo.write(repo.policy_file, POLICY + AGENTS + table)
    assert roles_json(repo)["accounting"] == {"users": ["octocat"], "teams": ["@acme/core"], "fallback": True}
    assert roles(repo).splitlines()[1] == "accounting: @octocat @acme/core (fallback)"
    assert "--role accounting=octocat,@acme/core\n" in roles(repo, "--flags")


# -- S-036-4: an unset or empty maintainer is the host's gh login --------------------------------


@pytest.mark.parametrize("maintainer", ["", "maintainer = []\n"], ids=["unset", "empty"])
def test_s036_4_the_maintainer_is_the_hosts_gh_login(repo: Repo, maintainer: str) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + "[agents.roles]\n" + maintainer + "infra = []\n")
    assert roles_json(repo, login=host("monalisa")) == {
        "maintainer": {"users": ["monalisa"], "teams": [], "fallback": False},
        "infra": {"users": ["monalisa"], "teams": [], "fallback": True},
    }


def test_s036_4_a_listed_maintainer_never_reads_the_login(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + SPEC)
    assert roles_json(repo, login=unreadable)["maintainer"] == {
        "users": ["octocat"],
        "teams": [],
        "fallback": False,
    }


@pytest.mark.parametrize("maintainer", ["", "maintainer = []\n"], ids=["unset", "empty"])
def test_s036_4_an_unreadable_login_exits_2(repo: Repo, maintainer: str) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + "[agents.roles]\n" + maintainer)
    said = refused_by(ran(repo, login=unreadable))
    assert "the maintainer is the host's gh login, which can't be read" in said
    assert "HTTP 401" in said


def test_s036_4_roles_exits_2_without_gh_when_the_maintainer_is_unset(repo: Repo, tmp_path: Path) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    done = cli(repo, "roles", env={"PATH": git_alone(tmp_path)})
    said = refused_by(Ran(done.returncode, done.stdout, done.stderr))
    assert said.startswith("[agents.roles] maintainer lists nobody"), said
    assert "gh is not on PATH" in said


# -- #1314: in a gate session the maintainer is the gate's SHIPMILL_MAINTAINER -------------------


def gate_roles(repo: Repo, environ: dict[str, str], *flags: str) -> str:
    return text(ran(repo, *(flags or ("--text",)), login=unreadable, environ=environ))


@pytest.mark.parametrize("maintainer", ["", "maintainer = []\n"], ids=["unset", "empty"])
def test_1314_the_gates_maintainer_is_read_before_the_host_login(repo: Repo, maintainer: str) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + "[agents.roles]\n" + maintainer + "infra = []\n")
    environ = {GATE_MAINTAINER: "monalisa"}
    assert json.loads(gate_roles(repo, environ, "--json"))["roles"] == {
        "maintainer": {"users": ["monalisa"], "teams": [], "fallback": False},
        "infra": {"users": ["monalisa"], "teams": [], "fallback": True},
    }
    assert gate_roles(repo, environ, "--flags") == "--role maintainer=monalisa --role infra=monalisa\n"


def test_1314_a_listed_maintainer_wins_over_the_gates(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + SPEC)
    assert gate_roles(repo, {GATE_MAINTAINER: "monalisa"}).startswith("maintainer: @octocat\n")


@pytest.mark.parametrize("environ", [{}, {GATE_MAINTAINER: ""}], ids=["unset", "empty"])
def test_1314_without_the_gates_maintainer_the_host_login_is_read(repo: Repo, environ: dict[str, str]) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    assert text(ran(repo, "--text", environ=environ)) == "maintainer: @hostuser\n"
    said = refused_by(ran(repo, login=unreadable, environ=environ))
    assert "the maintainer is the host's gh login, which can't be read" in said


@pytest.mark.parametrize("value", ["octo cat", "octo/cat", "shipmill-bot[bot]", "@acme/core"])
def test_1314_a_malformed_gate_maintainer_exits_2_naming_the_variable(repo: Repo, value: str) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    assert refused_by(ran(repo, environ={GATE_MAINTAINER: value})).startswith(
        f"[agents.roles] maintainer lists nobody, so the maintainer is the gate's {GATE_MAINTAINER}, which is malformed"
    )


def test_1314_roles_runs_without_gh_in_a_gate_session(repo: Repo, tmp_path: Path) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    done = cli(repo, "roles", env={"PATH": git_alone(tmp_path), GATE_MAINTAINER: "monalisa"})
    found = answer(Ran(done.returncode, done.stdout, done.stderr))
    assert found["roles"] == {"maintainer": {"users": ["monalisa"], "teams": [], "fallback": False}}
