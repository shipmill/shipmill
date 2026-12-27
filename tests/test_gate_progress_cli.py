"""Spec 157 (S-157-6): `shipmill gate` hands its tick the writer of a limit end's status comments,
spec 147's `shipmill progress` path made as `shipmill gh` writes: as the App, or the host's login
where [agents] identity = "host", and none in a repo with neither (D-14, D-54)"""

import re
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.policy.table import CONFIG_PATH

from .conftest import Repo
from .gate_wiring import wiring
from .test_claim import gate_at

SLUG = "acme/web"


@pytest.fixture
def checkout(repo: Repo) -> Repo:
    repo.git.run("remote", "set-url", "origin", f"https://github.com/{SLUG}.git")
    return repo


def with_agents(checkout: Repo, agents: str) -> None:
    checkout.write(str(CONFIG_PATH), checkout.read(str(CONFIG_PATH)) + f'\n[agents]\nprompt = "/t"\n{agents}\n')


@pytest.mark.parametrize("agents", ["", 'identity = "none"'])
def test_s157_6_a_gate_on_a_repo_with_no_writer_gets_no_progress_writer(
    checkout: Repo, tmp_path: Path, agents: str
) -> None:
    with_agents(checkout, agents)
    assert wiring(checkout.root, SLUG, machine=gate_at({"PATH": ""}, tmp_path)).progress() is None


@pytest.mark.parametrize("agents", ["app_id = 4242", 'identity = "host"'])
def test_s157_6_a_gate_writing_as_the_app_or_the_host_gets_the_progress_path(
    checkout: Repo, tmp_path: Path, agents: str
) -> None:
    with_agents(checkout, agents)
    made = wiring(checkout.root, SLUG, machine=gate_at({"PATH": ""}, tmp_path)).progress()
    assert made is not None  # made only; nothing is written


def test_s157_6_the_gate_command_hands_its_tick_the_progress_writer_with_its_app_key(
    checkout: Repo, tmp_path: Path
) -> None:
    """The writer its tick is given names the key `--app-key` does, as its claims' does"""
    with_agents(checkout, "app_id = 4242")
    key = tmp_path / "gate.pem"
    given = wiring(checkout.root, SLUG, "--app-key", str(key), machine=gate_at({"PATH": ""}, tmp_path)).tick(None)
    assert given.progress is not None
    write = given.progress()
    assert write is not None
    with pytest.raises(ShipmillError, match=re.escape(f"no App private key at {key}")):
        write(7, "paused")
