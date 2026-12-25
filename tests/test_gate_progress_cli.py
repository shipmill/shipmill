"""Spec 157 (S-157-6): `shipmill gate` hands its tick the writer of a limit end's status comments,
spec 147's `shipmill progress` path made as `shipmill gh` writes: as the App, or the host's login
where [agents] identity = "host", and none in a repo with neither (D-14, D-54)"""

import ast
import inspect
import textwrap
from pathlib import Path

import pytest

from shipmill import cli
from shipmill.cli import _gate_progress
from shipmill.policy.table import CONFIG_PATH

from .conftest import Repo
from .test_claim import gate_path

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
    assert _gate_progress(checkout.root, SLUG, gate_path({"PATH": ""}, tmp_path))() is None


@pytest.mark.parametrize("agents", ["app_id = 4242", 'identity = "host"'])
def test_s157_6_a_gate_writing_as_the_app_or_the_host_gets_the_progress_path(
    checkout: Repo, tmp_path: Path, agents: str
) -> None:
    with_agents(checkout, agents)
    made = _gate_progress(checkout.root, SLUG, gate_path({"PATH": ""}, tmp_path))()
    assert made is not None  # made only; nothing is written


def test_s157_6_the_gate_command_hands_its_tick_the_progress_writer_with_its_app_key() -> None:
    """_gate passes gate() progress=_gate_progress(root, args.slug, _gate_writes(through,
    args.app_key)), the path its claims are written through"""
    tree = ast.parse(textwrap.dedent(inspect.getsource(cli._gate)))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "gate"]
    [call] = calls
    [given] = [k.value for k in call.keywords if k.arg == "progress"]
    assert ast.unparse(given) == "_gate_progress(root, args.slug, _gate_writes(through, args.app_key))"
