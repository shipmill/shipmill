"""Spec 128: doctor's labels block, driven by the label registry: a WARN per label the registry
wants under the config and the repository lacks (S-128-6), per label still described as
shipmill once described it (S-128-7), and per deprecated label open items carry (S-128-8)"""

import dataclasses
import json

import pytest

from shipmill import cli_command
from shipmill.commands._doctor.row import Row
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label_registry import REGISTRY, Deprecation, Registry
from shipmill.domain.items.repo_labels import LabelledItems, RepoLabel
from shipmill.forge.doctor_hub import parse_labelled_items, parse_repo_labels
from shipmill.policy.table import CONFIG_PATH

from .conftest import Repo
from .doctoring import a_row, doctor

AGENTS = '\n[agents]\nprompt = "/t"\n'
APP = '\n[agents]\nprompt = "/t"\napp_id = 7\n\n[agents.roles]\nqa = ["amy"]\n'
# every name the registry holds outright, and the role labels APP's config wants
EVERY = {name for label in REGISTRY for name in label.names} | {"role:maintainer", "role:qa"}
ND = "needs-decision"
ND_DESCRIPTION = "A shipmill session asked a question here; waits for a reply"


def configure(repo: Repo, text: str) -> None:
    repo.write(str(CONFIG_PATH), repo.read(str(CONFIG_PATH)) + text)


def block(repo: Repo, registry: Registry | None = None) -> list[Row]:
    return [c for c in doctor(repo.root, repo.github, registry=registry) if c.name == "labels"]


def test_s128_6_a_wanted_label_the_repo_lacks_warns_with_the_registry_create_command(repo: Repo) -> None:
    configure(repo, APP)
    repo.github.repo_labels = EVERY - {ND, "role:qa"}
    assert block(repo) == [
        a_row(
            "WARN",
            "labels",
            f"no {ND} label, which shipmill reads or writes: create it with `{cli_command()} gh label create {ND}"
            f" --color d876e3 --description '{ND_DESCRIPTION}'`, or run shipmill-setup's setup_state.py --fix",
        ),
        a_row(
            "WARN",
            "labels",
            "no role:qa label, which shipmill reads or writes: create it with"
            f" `{cli_command()} gh label create role:qa --color 0e8a16 --description"
            " 'A step for the qa role: its people do it'`, or run shipmill-setup's setup_state.py --fix",
        ),
    ]
    assert repo.github.described_reads == 1  # one read of the labels


def test_s128_6_without_the_app_the_create_command_is_the_person_gh(repo: Repo) -> None:
    configure(repo, AGENTS)
    repo.github.repo_labels = EVERY - {ND}
    (warned,) = block(repo)
    assert f"`gh label create {ND} --color d876e3 --description '{ND_DESCRIPTION}'`" in warned.detail


def test_s128_6_decided_is_left_to_the_decisions_block(repo: Repo) -> None:
    configure(repo, APP)
    repo.github.repo_labels = EVERY - {"decided"}
    assert [c.status for c in block(repo)] == ["PASS"]
    assert any(c.name == "decisions" and "no decided label" in c.detail for c in doctor(repo.root, repo.github))


def test_s128_6_a_label_wanted_only_under_another_config_is_not_warned(repo: Repo) -> None:
    # no [agents]: the labels wanted always, and none of the agents' own
    repo.github.repo_labels = {"postponed", "blocked", "release-blocker"}
    assert block(repo) == [
        a_row(
            "WARN",
            "labels",
            "no shipmill-hold label, which shipmill reads or writes: create it with `gh label create shipmill-hold"
            " --color 000000 --description 'While open, no lane releases except a hotfix started by hand'`,"
            " or run shipmill-setup's setup_state.py --fix",
        )
    ]
    repo.github.repo_labels.add("shipmill-hold")
    assert block(repo) == [a_row("PASS", "labels", "all 4 wanted labels exist")]


def test_s128_6_a_config_key_label_is_wanted_by_the_name_the_config_gives_it(repo: Repo) -> None:
    window = 'timezone = "UTC"\nopen = ["Mon-Fri 10:00-18:00"]\nlabels = ["rollout:high"]\nqueued_label = "merge-later"'
    configure(repo, f"\n[land.window]\n{window}\n")
    repo.github.repo_labels = {"postponed", "blocked", "release-blocker", "shipmill-hold"}
    (warned,) = block(repo)
    assert warned.detail.startswith("no merge-later label")
    assert "--color fef2c0" in warned.detail


def test_s128_6_a_failed_read_warns_and_no_gh_checks_none(repo: Repo) -> None:
    repo.github.described_error = "HTTP 401: Bad credentials"
    assert block(repo) == [
        a_row(
            "WARN",
            "labels",
            "can't read the labels: gh api --paginate repos/o/demo/labels failed: HTTP 401: Bad credentials",
        )
    ]
    assert [c for c in doctor(repo.root, None) if c.name == "labels"] == []


def test_s128_7_a_former_description_warns_and_a_person_own_passes(repo: Repo) -> None:
    configure(repo, AGENTS)
    repo.github.repo_labels = set(EVERY)
    repo.github.label_descriptions = {
        "project": "A project's head issue (spec 106)",  # a former description of shipmill's
        "postponed": "Not now; we look again next quarter",  # the repo's own words
    }
    assert block(repo) == [
        a_row(
            "WARN",
            "labels",
            "the project label's description \"A project's head issue (spec 106)\" is one shipmill wrote before;"
            " the registry's is 'A project head the maintainer added (spec 106)': update it with"
            " `gh label edit project --description 'A project head the maintainer added (spec 106)'`",
        )
    ]


def test_s128_7_no_warning_for_the_registry_description(repo: Repo) -> None:
    configure(repo, AGENTS)
    repo.github.repo_labels = set(EVERY)
    repo.github.label_descriptions = {"project": "A project head the maintainer added (spec 106)"}
    assert [c.status for c in block(repo)] == ["PASS"]


def deprecating_blocked() -> Registry:
    blocked = REGISTRY.by_name("blocked")
    deprecated = dataclasses.replace(blocked, deprecated=Deprecation("126", 2351))
    return Registry(tuple(deprecated if label is blocked else label for label in REGISTRY))


def test_s128_8_open_items_carrying_a_deprecated_label_warn_naming_its_spec_and_numbers(repo: Repo) -> None:
    configure(repo, AGENTS)
    repo.github.repo_labels = set(EVERY)
    repo.github.labelled = {"blocked": (9, 4)}
    assert block(repo, deprecating_blocked()) == [
        a_row("WARN", "labels", "2 open items carry the blocked label, deprecated by spec 126 (#2351, D-249): #4, #9")
    ]
    assert repo.github.labelled_reads == ["blocked"] * 2  # the deprecated label's and S-126-16's, none for the rest


def test_s128_8_past_ten_items_the_row_counts_the_rest(repo: Repo) -> None:
    repo.github.repo_labels = set(EVERY)
    repo.github.labelled = {"blocked": tuple(range(1, 13))}
    (warned,) = block(repo, deprecating_blocked())
    assert warned.detail.endswith(": #1, #2, #3, #4, #5, #6, #7, #8, #9, #10 and 2 more")
    assert warned.detail.startswith("12 open items carry the blocked label, deprecated by spec 126")


def test_s128_8_no_open_item_carrying_it_warns_none(repo: Repo) -> None:
    repo.github.repo_labels = set(EVERY)
    assert [c.status for c in block(repo, deprecating_blocked())] == ["PASS"]
    assert repo.github.labelled_reads == ["blocked"]
    repo.github.labelled_reads.clear()
    assert [c.status for c in block(repo)] == ["PASS"]
    assert repo.github.labelled_reads == []  # shipmill's registry deprecates none yet


def test_parse_repo_labels_reads_each_page_line_and_fails_on_a_malformed_one() -> None:
    lines = "\n".join(
        json.dumps(x) for x in ({"name": "bug", "description": None}, {"name": "a b", "description": "d"})
    )
    assert parse_repo_labels(lines + "\n") == (RepoLabel("bug", ""), RepoLabel("a b", "d"))
    with pytest.raises(ShipmillError, match="no named label"):
        parse_repo_labels('{"description": "d"}')


def test_parse_labelled_items_fails_loudly_on_an_incomplete_or_malformed_answer() -> None:
    answer = {"total_count": 3, "incomplete_results": False, "items": [{"number": 2}, {"number": 1}]}
    assert parse_labelled_items(answer, "blocked") == LabelledItems((2, 1), 3)
    with pytest.raises(ShipmillError, match="incomplete"):
        parse_labelled_items({**answer, "incomplete_results": True}, "blocked")
    with pytest.raises(ShipmillError, match="no count"):
        parse_labelled_items({"items": []}, "blocked")
    with pytest.raises(ShipmillError, match="no numbered items"):
        parse_labelled_items({**answer, "items": [{"title": "x"}]}, "blocked")
