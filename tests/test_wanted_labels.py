"""The labels a repository wants under its config (spec 128), which `state setup` compares with those it has"""

import pytest

from shipmill import policy
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.label_registry import REGISTRY, ConfigKey, Label, Prefix, Wanted
from shipmill.policy.wanted_labels import wanted_labels

CONFIG = 'name = "demo"\nmode = "off"\n'
AGENTS = CONFIG + '\n[agents]\nprompt = "/t"\n'
APP = AGENTS + "app_id = 7\n"
WINDOW = '\n[land.window]\ntimezone = "UTC"\nlabels = ["rollout:high"]\n'
BASE = {"postponed", "blocked", "shipmill-hold", "text-wait", "release-blocker"}
OF_AGENTS = {
    "needs-decision",  # S-005-16, D-21
    "human",  # S-017-21
    "shipmill-upgrade-later",  # S-014-11
    "upstream",  # S-038-24
    "decided",  # S-030-20
    "shipmill-direction",  # S-034-11
    "opportunity",  # S-068-13
    "planned",  # S-068-13
    "expedite",  # S-070-14
    "fixed-date",  # S-070-14
    "rule-proposal",  # S-077-14
    "role:maintainer",  # S-036-15
}


def looks(text: str | None) -> dict[str, tuple[str, str]]:
    """Each wanted label's color and description, by its name"""
    found = wanted_labels(None if text is None else policy.load(text))
    return {str(label.name): (label.color, label.description) for label in found}


# proves: S-030-20, S-034-11, S-036-15, S-056-13, S-060-10, S-068-13, S-070-14, S-079-1, S-126-18
@pytest.mark.parametrize("text", [None, CONFIG, CONFIG + '\n[autonomy]\nrevert = "observe"\n'])
def test_s005_16_without_agents_only_the_labels_of_every_repo_are_wanted(text: str | None) -> None:
    """S-005-16, S-030-20, S-034-11, S-036-15, S-056-13, S-060-10, S-068-13, S-070-14, S-079-1, S-126-18"""
    assert set(looks(text)) == BASE


# proves: S-014-11, S-017-21, S-030-20, S-034-11, S-036-15, S-038-24, S-068-13, S-070-14, S-077-14
@pytest.mark.parametrize("mode", ["", 'mode = "interactive"\n', 'mode = "headless"\n'])
def test_s005_16_agents_in_either_mode_want_theirs(mode: str) -> None:
    """S-005-16, D-21, S-014-11, S-017-21, S-030-20, S-034-11, S-036-15, S-038-24, S-068-13, S-070-14, S-077-14"""
    assert set(looks(AGENTS + mode)) == BASE | OF_AGENTS


def test_s060_10_the_permission_label_is_wanted_with_app_id_alone() -> None:
    """S-060-10"""
    assert set(looks(APP)) - set(looks(AGENTS)) == {"shipmill-permission"}


def test_s036_15_each_role_of_agents_roles_is_wanted_once_the_maintainer_first() -> None:
    """S-036-15"""
    found = looks(AGENTS + '\n[agents.roles]\ninfra = ["octocat"]\nmaintainer = ["octocat"]\nlegal = ["hubot"]\n')
    roles = [name for name in found if name.startswith("role:")]
    assert roles == ["role:maintainer", "role:infra", "role:legal"]
    assert found["role:infra"] == ("0e8a16", "A step for the infra role: its people do it")


def test_s036_15_a_malformed_role_is_refused() -> None:
    """S-036-15"""
    with pytest.raises(ShipmillError, match="Infra"):
        looks(AGENTS + '\n[agents.roles]\nInfra = ["a"]\n')


@pytest.mark.parametrize(
    ("key", "name"), [("", "land-queued"), ('queued_label = "rollout:queued"\n', "rollout:queued")]
)
def test_s056_13_the_queued_label_goes_with_the_land_window(key: str, name: str) -> None:
    """S-056-13"""
    found = looks(CONFIG + WINDOW + key)
    assert set(found) == BASE | {name}
    assert found[name] == ("fef2c0", "A held pull request queued for the land window; it merges once the window allows")


@pytest.mark.parametrize("level", ["propose", "act"])
def test_s079_1_the_revert_label_is_wanted_once_the_key_isnt_observe(level: str) -> None:
    """S-079-1"""
    assert set(looks(CONFIG + f'\n[autonomy]\nrevert = "{level}"\n')) == BASE | {"revert"}


@pytest.mark.parametrize(("name", "want"), [("stop-ship", {"stop-ship"}), ("", set())])
def test_the_blocker_label_follows_the_config(name: str, want: set[str]) -> None:
    found = looks(CONFIG + f'\n[gates]\nblocker_label = "{name}"\n')
    assert set(found) == BASE - {"release-blocker"} | want


def named(label: Label) -> dict[str, tuple[str, str]]:
    """A record's name under EVERY, with the look the registry gives it"""
    look = (str(label.color), str(label.description))
    if isinstance(label.identity, LabelName):
        return {str(label.identity): look}
    if isinstance(label.identity, ConfigKey):
        assert label.identity.default is not None
        return {str(label.identity.default): look}
    assert label.identity == Prefix("role:")
    return {"role:maintainer": (look[0], look[1].replace("{name}", "maintainer"))}


EVERY = APP + WINDOW + '\n[autonomy]\nrevert = "act"\n'


def test_s128_4_the_labels_and_their_looks_are_the_registrys() -> None:
    """S-128-4: with every condition met, each record but those its writer creates and those never made"""
    want: dict[str, tuple[str, str]] = {}
    for label in REGISTRY:
        if label.wanted not in (Wanted.BY_WRITER, Wanted.NEVER):
            want |= named(label)
    assert looks(EVERY) == want and set(want) > BASE | OF_AGENTS
