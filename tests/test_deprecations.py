"""Spec 047, Deprecations, catalogued: every deprecated key and reading D-63 keeps alive is an
entry of src/shipmill/deprecations.py; doctor names each removed key by the upgrade that takes it out"""

import tomllib
from collections import Counter

import pytest

from shipmill import cli_command, refused
from shipmill.commands._doctor.row import Row
from shipmill.deprecations import CATALOGUE, DeprecationId, find, relied_on
from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import Version
from shipmill.policy import Policy
from shipmill.policy.upgrade import UpgradeId
from shipmill.policy.upgrade_catalogue import find as find_upgrade

from .conftest import POLICY, Repo
from .doctoring import doctor

# what a config writes to rely on each entry, beside an [agents] table whose prompt is "/t"
RELIES = {
    "agents-prs": ("", "prs = true\n", ""),
    "agents-prompt-land": (" merge when green", "", ""),
    "roadmap": ("", "", "\n[roadmap]\nwip = 3\n"),
    "notices": ("", "", "\n[notices]\ninstall = 'uv add demo'\n"),  # D-69 (#921)
    "agents-credit": ("", 'credit = "off"\n', ""),
    "agents-notify": ("", "notify = false\n", ""),  # D-161 (#2487)
    "agents-remind-hours": ("", "remind_hours = 4\n", ""),
    "agents-state-labels": ("", "state_labels = true\n", ""),  # D-154 (#2419)
}


def config(*ids: str) -> str:
    """POLICY with [agents], and the settings that rely on each id"""
    prompt = "".join(RELIES[i][0] for i in ids)
    keys = "".join(RELIES[i][1] for i in ids)
    tables = "".join(RELIES[i][2] for i in ids)
    return POLICY + f'\n[agents]\nprompt = "/t{prompt}"\n{keys}{tables}'


def parsed(text: str) -> Policy:
    return Policy.parse(tomllib.loads(text), "shipmill.toml")


UPGRADES = {
    "agents-prs": "drop-agents-prs",
    "roadmap": "drop-roadmap",
    "notices": "drop-notices",
    "agents-credit": "drop-agents-credit",
    "agents-notify": "drop-agents-notify",
    "agents-remind-hours": "drop-agents-remind-hours",
    "agents-state-labels": "drop-agents-state-labels",
}


def rows(repo: Repo, text: str) -> Counter[Row]:
    repo.write(repo.policy_file, text)
    return Counter(doctor(repo.root, repo.github))


def test_s047_11_the_catalogue_holds_each_deprecation_with_its_replacement_and_upgrade() -> None:
    entries = {str(d.id): (d.subject, d.since, d.replacement, d.upgrade) for d in CATALOGUE}
    autonomy = UpgradeId("agent-autonomy")
    assert entries == {
        "agents-prs": ("[agents] prs", Version.parse("0.79.0"), "[autonomy] land", UpgradeId("drop-agents-prs")),
        "agents-prompt-land": (
            '[agents] prompt says "merge when green" or "land", with no level in [autonomy]',
            Version.parse("0.78.0"),
            "[autonomy] land",
            autonomy,
        ),
        "roadmap": ("[roadmap]", Version.parse("0.50.0"), "[agents] wip", UpgradeId("drop-roadmap")),
        "notices": (
            "[notices]",
            Version.parse("0.116.0"),
            "shipped.py --json, read by a layer outside shipmill's core",
            UpgradeId("drop-notices"),
        ),
        "agents-credit": (
            "[agents] credit",
            Version.parse("0.102.0"),
            "[agents] author",
            UpgradeId("drop-agents-credit"),
        ),
        "agents-notify": (
            "[agents] notify",
            Version.parse("0.286.0"),
            "nothing: the gate sends no desktop notification",
            UpgradeId("drop-agents-notify"),
        ),
        "agents-remind-hours": (
            "[agents] remind_hours",
            Version.parse("0.286.0"),
            "nothing: the gate sends no desktop notification",
            UpgradeId("drop-agents-remind-hours"),
        ),
        "agents-state-labels": (
            "[agents] state_labels",
            Version.parse("0.290.0"),
            "nothing: shipmill writes and reads no state labels",
            UpgradeId("drop-agents-state-labels"),
        ),
    }
    for deprecation in CATALOGUE:  # each migrating upgrade is one the upgrades catalogue offers
        if deprecation.upgrade is not None:
            assert find_upgrade(deprecation.upgrade).id == deprecation.upgrade
    # a refused key has no entry (D-64): its config fails to load, so nothing relies on it
    keys = {f"{r.table} {r.key}" for r in refused.CATALOGUE}
    assert not keys & {d.subject for d in CATALOGUE}


@pytest.mark.parametrize("ids", [(), *((i,) for i in RELIES), tuple(RELIES)])
def test_s175_24_doctor_names_each_removed_key_once_and_keeps_every_other_row(repo: Repo, ids: tuple[str, ...]) -> None:
    """S-175-24: a FAIL row per removed key, with the upgrade that takes it out, and no other row gone or new; the
    prompt's words are no key, and keep their warning (D-232)"""
    text = config(*ids)
    assert [str(d.id) for d in relied_on(parsed(text))] == [str(d.id) for d in CATALOGUE if str(d.id) in ids]
    plain, found = rows(repo, config()), rows(repo, text)
    words = [c.status for c in found - plain if c.name == "autonomy"]
    assert words == ["WARN"] * ("agents-prompt-land" in ids)
    # beside the pending upgrades, which are offered as ever
    named = {c.detail: c.status for c in found - plain if c.name not in ("upgrade", "autonomy")}
    keys = [d for d in CATALOGUE if str(d.id) in ids and str(d.id) != "agents-prompt-land"]
    assert set(named.values()) <= {"FAIL"} and len(named) == len(keys)
    for d in keys:
        key = d.subject if d.subject.startswith("[agents]") else f"top level {d.subject.strip('[]')}"
        [detail] = [line for line in named if line.startswith(f"{key} was removed")]
        assert detail.endswith(f"`{cli_command()} upgrade --apply {UPGRADES[str(d.id)]}` takes it out")
    assert plain - found == Counter()


def test_s047_11_the_check_reads_a_parsed_config_with_no_checkout() -> None:
    # spec 047's report reads configs through the contents API, so the check takes no path
    policy = parsed(config("agents-prs", "roadmap"))
    assert [str(d.id) for d in relied_on(policy)] == ["agents-prs", "roadmap"]
    assert find(DeprecationId("roadmap")).relies(policy)
    assert not find(DeprecationId("agents-credit")).relies(policy)


def test_a_deprecation_id_is_checked_and_an_unknown_one_named() -> None:
    with pytest.raises(ShipmillError, match="lowercase words joined by '-'"):
        DeprecationId("Agents PRS")
    with pytest.raises(ShipmillError, match="unknown deprecation nope; known: agents-prs, agents-prompt-land"):
        find(DeprecationId("nope"))
