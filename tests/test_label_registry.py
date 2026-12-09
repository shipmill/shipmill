"""Spec 128: the label registry"""

import pytest

from shipmill.label_registry import (
    DESCRIPTION_LIMIT,
    NOBODY,
    REGISTRY,
    Color,
    ConfigKey,
    Description,
    Label,
    LabelName,
    Prefix,
    Registry,
    Wanted,
    Writer,
    WriterKind,
)

# The spec's survey table ("What is on main today"): each row's names, prefixes and config keys
SURVEY_NAMES = (
    "postponed",
    "blocked",
    "shipmill-hold",
    "release-blocker",
    "needs-decision",
    "decided",
    "human",
    "upstream",
    "shipmill-upgrade",
    "shipmill-upgrade-later",
    "shipmill-direction",
    "shipmill-proposal",
    "shipmill-permission",
    "shipmill-ready",
    "expedite",
    "fixed-date",
    "opportunity",
    "planned",
    "goal-plan",
    "goal-proposal",
    "goal-review",
    "project",
    "focus",
    "held",
    "rule-proposal",
    "incident",
    "land-queued",
    "revert",
    "bug",
    "duplicate",
    "roadmap",
    "milestone-proposal",
)
SURVEY_PREFIXES = ("role:", "holder:", "step:", "zone:")
SURVEY_KEYS = {
    ("gates", "blocker_label"): "release-blocker",
    ("operate", "incident_label"): "incident",
    ("land.window", "queued_label"): "land-queued",
    ("land.window", "labels"): None,
    ("land.window", "bypass_labels"): None,
}
EXAMPLES = ("rollout:high", "full-ci")
# Landed on main after the survey: spec 126's build created and writes text-wait and leaves it
# to spec 128's build to add to the registry (docs/specs/126-native-waits.md)
LATER_NAMES = ("text-wait",)


def survey_records() -> list[Label]:
    return [
        *(REGISTRY.by_name(name) for name in SURVEY_NAMES + LATER_NAMES),
        *(REGISTRY.by_prefix(prefix) for prefix in SURVEY_PREFIXES),
        *(REGISTRY.by_key(section, key) for section, key in SURVEY_KEYS),
        *(REGISTRY.by_name(name) for name in EXAMPLES),
    ]


def test_s128_1_every_survey_row_and_example_has_a_full_record() -> None:
    for label in survey_records():
        assert label.meaning.strip(), label.identity
        assert isinstance(label.writer, Writer)
        assert label.readers and all(reader.strip() for reader in label.readers), label.identity
        assert isinstance(label.public, bool)
        assert isinstance(label.color, Color)
        assert 0 < len(label.description.value) <= DESCRIPTION_LIMIT, label.identity
        assert all(len(former.value) <= DESCRIPTION_LIMIT for former in label.former)
    # every record in the registry is a survey row or an example, and nothing more
    assert len(REGISTRY) == len({id(label) for label in survey_records()})


def test_s128_1_config_keys_keep_their_defaults() -> None:
    for (section, key), default in SURVEY_KEYS.items():
        identity = REGISTRY.by_key(section, key).identity
        assert isinstance(identity, ConfigKey)
        assert (identity.default.value if identity.default else None) == default


def test_s128_1_examples_are_marked_and_never_wanted() -> None:
    for name in EXAMPLES:
        label = REGISTRY.by_name(name)
        assert label.example and label.wanted is Wanted.NEVER
    assert not any(label.example for label in REGISTRY if str(label.identity) not in EXAMPLES)


def test_s128_1_where_writers_disagree_the_spec_picks_the_description() -> None:
    revert = REGISTRY.by_name("revert")
    assert revert.description.value == "Backs out merges that turned the default branch red (spec 079)"
    assert Description("Backs out the merge that turned the default branch red") in revert.former
    assert REGISTRY.by_name("shipmill-proposal").description.value == (
        "Opened by shipmill: a release or deploy waiting for a person"
    )
    assert REGISTRY.by_prefix("role:").description.value == "A step for the {name} role: its people do it"
    assert REGISTRY.by_name("human").writer == NOBODY
    assert REGISTRY.by_name("human").wanted is Wanted.AGENTS  # legacy, still created (S-017-21)
    assert all(label.deprecated is None for label in REGISTRY)  # spec 126 deprecates blocked later


def test_s128_10_the_registry_holds_every_name_on_main_before_the_build() -> None:
    missing = [name for name in SURVEY_NAMES + LATER_NAMES if REGISTRY.covering(name) is None]
    missing += [prefix for prefix in SURVEY_PREFIXES if REGISTRY.covering(prefix + "x") is None]
    assert missing == []
    assert REGISTRY.covering("role:maintainer") is REGISTRY.by_prefix("role:")
    assert REGISTRY.covering("holder:agent") is REGISTRY.by_prefix("holder:")
    assert REGISTRY.covering("Release-Blocker") is REGISTRY.by_key("gates", "blocker_label")
    assert REGISTRY.covering("Role:Maintainer") is REGISTRY.by_prefix("role:")  # GitHub ignores case


def test_lookups_refuse_what_no_record_holds() -> None:
    assert REGISTRY.covering("no-such-label") is None
    assert REGISTRY.covering("role:") is None  # a prefix alone names no label
    with pytest.raises(KeyError):
        REGISTRY.by_name("no-such-label")
    with pytest.raises(KeyError):
        REGISTRY.by_prefix("nope:")
    with pytest.raises(KeyError):
        REGISTRY.by_key("gates", "nope")


@pytest.mark.parametrize("value", ["", "B60205", "b6020", "#b60205", "zzzzzz"])
def test_a_color_is_six_lowercase_hex_digits(value: str) -> None:
    with pytest.raises(ValueError, match="no label color"):
        Color(value)


def test_a_description_fits_github_limit() -> None:
    assert Description("x" * DESCRIPTION_LIMIT)
    with pytest.raises(ValueError, match="no label description"):
        Description("x" * (DESCRIPTION_LIMIT + 1))
    with pytest.raises(ValueError, match="no label description"):
        Description(" padded")


def test_names_prefixes_and_keys_are_validated() -> None:
    with pytest.raises(ValueError, match="no label name"):
        LabelName("x" * 51)
    with pytest.raises(ValueError, match="no label prefix"):
        Prefix("role")
    with pytest.raises(ValueError, match="no config key"):
        ConfigKey("Gates", "blocker_label", None)
    with pytest.raises(ValueError, match="names no writer"):
        Writer(frozenset(), ("moves.py",))


def label(name: str, *, wanted: Wanted = Wanted.ALWAYS, example: bool = False) -> Label:
    return Label(
        LabelName(name),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=wanted,
        example=example,
    )


def test_two_records_never_claim_one_name() -> None:
    with pytest.raises(ValueError, match="two records"):
        Registry((label("same"), label("Same")))
    default = Label(
        ConfigKey("gates", "blocker_label", LabelName("same")),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=Wanted.ALWAYS,
    )
    with pytest.raises(ValueError, match="two records"):
        Registry((label("same"), default))
    group = Label(
        Prefix("Role:"),
        "A test label.",
        Writer(frozenset({WriterKind.PERSON}), ()),
        ("test",),
        public=False,
        color=Color("ededed"),
        description=Description("A test label"),
        wanted=Wanted.ALWAYS,
    )
    with pytest.raises(ValueError, match="two records"):
        Registry((group, REGISTRY.by_prefix("role:")))


def test_an_example_is_never_wanted() -> None:
    with pytest.raises(ValueError, match="never wanted"):
        label("full-ci", example=True)
    assert label("full-ci", wanted=Wanted.NEVER, example=True).example
