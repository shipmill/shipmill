"""Spec 049, Doctor and the docs: doctor's credit row, and the setup skill and docs/flow.md
naming [agents] credit, its default, and what its trailer means"""

from pathlib import Path

import pytest

from shipmill.commands._doctor.row import Row
from shipmill.commands.doctor import REFUSED
from shipmill.policy.table import CONFIG_PATH

from .conftest import Repo
from .doctoring import a_row, doctor

ROOT = Path(__file__).resolve().parents[1]
AGENTS = '\n[agents]\nprompt = "/t"\n'


def configure(repo: Repo, text: str) -> None:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + text)


def credit_rows(repo: Repo) -> list[Row]:
    return [c for c in doctor(repo.root, repo.github) if c.name == "credit"]


@pytest.mark.parametrize("credit", ["decider", "off"])
def test_s175_24_doctor_refuses_credit_and_says_off(repo: Repo, credit: str) -> None:
    configure(repo, AGENTS + f'credit = "{credit}"\n')
    assert credit_rows(repo) == [a_row("PASS", "credit", "off")]  # read by nothing, as a config without it
    [refused] = [c for c in doctor(repo.root, repo.github) if c.name == REFUSED]
    assert refused.status == "FAIL" and refused.detail.startswith("[agents] credit was removed")


@pytest.mark.parametrize(
    ("config", "names"),
    [
        ('credit = "decider"\n', True),
        ('credit = "off"\n', False),
        ("credit = 5\n", False),
        ('credit = "decider"\nauthor = "app"\n', False),
    ],
)
def test_s175_24_a_credit_that_merges_go_by_says_so_and_names_the_upgrade_alone(
    repo: Repo, config: str, names: bool
) -> None:
    """Merges still name the decider by credit alone (S-051-4), and deleting it by hand would stop that"""
    configure(repo, AGENTS + "app_id = 123\n" + config)
    [refused] = [c for c in doctor(repo.root, repo.github) if c.name == REFUSED]
    assert refused.status == "FAIL" and "upgrade --apply drop-agents-credit`" in refused.detail
    assert ("delete it" not in refused.detail) is names
    [credit] = credit_rows(repo)
    assert credit.status == "PASS" and credit.detail.endswith('([agents] credit = "decider", spec 049)') is names


def test_s049_11_doctor_says_off_when_credit_is_unset(repo: Repo) -> None:
    configure(repo, AGENTS)
    assert credit_rows(repo) == [a_row("PASS", "credit", "off")]


def test_s049_11_no_credit_row_without_agents(repo: Repo) -> None:
    assert credit_rows(repo) == []  # D-9: no line for a section the config doesn't have


def folded(*parts: str) -> str:
    """A doc with its line wrapping folded, so a statement reads as one line"""
    return " ".join(ROOT.joinpath(*parts).read_text(encoding="utf-8").split())


@pytest.mark.parametrize("doc", [("skills", "shipmill-setup", "SKILL.md"), ("docs", "flow.md")])
def test_s049_12_the_docs_name_the_key_its_default_and_what_the_trailer_means(doc: tuple[str, ...]) -> None:
    text = folded(*doc)
    assert '`[agents] credit = "decider"`' in text
    assert 'The default is `"off"`' in text
    assert "the trailer means the person decided the change, not that they wrote it" in text.lower()
