"""Spec 031: `[agents] plugin_update`, deprecated and ignored in 0.60.0 (S-031-21), is a key shipmill
doesn't read since: a write reads past it, naming it, and any other command stops (D-234); and the docs
describe the pinned release without a gate paused on a stale plugin"""

import re
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.host.checkout import gate_agents, gh_identity
from shipmill.policy.table import CONFIG_PATH

from .conftest import POLICY, Repo
from .doctoring import doctor
from .settings_files import settings_at

ROOT = Path(__file__).resolve().parents[1]
AGENTS = '\n[agents]\nprompt = "/shipmill:github-issue-triage {repo} triage the new issues"\n'
VALUES = ["true", "false", '"yes"', "1"]  # either bool, and a value of the wrong type too


@pytest.mark.parametrize("value", VALUES)
def test_the_strict_readers_name_the_key_and_shipmill_ghs_identity_reads_past_it(repo: Repo, value: str) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS + f"plugin_update = {value}\n")
    assert gh_identity(repo.root).app_id is None
    for read in (lambda: gate_agents(repo.root, "acme/app"), lambda: settings_at(repo.root / CONFIG_PATH)):
        with pytest.raises(ShipmillError, match=r"unknown keys \['plugin_update'\]"):
            read()


def test_a_config_without_the_key_reads_as_before(repo: Repo) -> None:
    repo.write(repo.policy_file, POLICY + AGENTS)
    agents = gate_agents(repo.root, "acme/app")
    assert agents.prompt.startswith("/shipmill:github-issue-triage")
    assert agents.refused == ()
    assert "plugin_update" not in {c.name for c in doctor(repo.root)}


def test_shipmills_own_config_sets_no_plugin_update() -> None:
    assert gate_agents(ROOT, "acme/app").refused == ()


# -- S-031-23: the docs ----------------------------------------------------------------------

INSTALL = ROOT / "docs" / "install.md"
LANES = ROOT / "docs" / "release-lanes.md"
SETUP = ROOT / "skills" / "shipmill-setup" / "SKILL.md"
WATCH = ROOT / "skills" / "github-ship-watch" / "SKILL.md"
DOCS = (INSTALL, LANES, SETUP, WATCH)

# What each topic reads as, and the docs that carry it (spec 031's Docs section)
TOPICS = {
    "the pinned CLI": (r"uvx shipmill==(?:\d+\.\d+\.\d+|<version>)", (INSTALL, SETUP, WATCH)),
    "the marketplace serving releases": (r"marketplace[^.]*release tag", (INSTALL,)),
    "gate sessions loading the installed plugin": (r"load the installed plugin", (INSTALL, SETUP, WATCH)),
    "requires": (r'requires = ">=', (INSTALL, LANES)),
    # the deprecation's end: the docs say the key was removed and is refused (S-031-22)
    "the plugin_update deprecation": (r"plugin_update`? was removed", (INSTALL, LANES, SETUP, WATCH)),
}
# what a gate paused on a stale plugin reads as (D-35, superseded by D-44)
PAUSED = re.compile(r"PLUGIN_STALE|\bD-35\b|starts no session (?:while|until)|no session stops or starts until")


@pytest.mark.parametrize("topic", sorted(TOPICS))
def test_s031_23_the_docs_describe_the_pinned_release(topic: str) -> None:
    pattern, docs = TOPICS[topic]
    for doc in docs:
        text = " ".join(doc.read_text(encoding="utf-8").split())  # a phrase may wrap
        assert re.search(pattern, text), f"{doc.relative_to(ROOT)} doesn't describe {topic}"


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_s031_23_no_doc_describes_a_gate_paused_on_a_stale_plugin(doc: Path) -> None:
    text = " ".join(doc.read_text(encoding="utf-8").split())
    assert PAUSED.search(text) is None, PAUSED.search(text)
