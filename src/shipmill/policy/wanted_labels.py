"""The labels a repository wants under its settings (spec 128): the registry's records whose condition
the config meets, each by the name the repository holds it under"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label import ROLE, LabelName
from shipmill.domain.items.label_registry import REGISTRY, ConfigKey, Label, Prefix, Registry, Wanted
from shipmill.policy.agents import MAINTAINER
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.settings import Settings


@dataclass(frozen=True, slots=True)
class WantedLabel:
    """A label the repository wants, as it is created"""

    name: LabelName
    color: str
    description: str


def conditions(settings: Settings | None) -> frozenset[Wanted]:
    """The conditions the settings meet; without a config, the labels every repository wants"""
    met = {Wanted.ALWAYS}
    if settings is not None:
        if settings.agents is not None:
            met.add(Wanted.AGENTS)
            if settings.agents.app_id is not None:
                met.add(Wanted.APP_ID)
        if settings.land_window is not None:
            met.add(Wanted.LAND_WINDOW)
        if settings.autonomy.revert is not Autonomy.OBSERVE:
            met.add(Wanted.REVERT)
    return frozenset(met)


def wanted_labels(settings: Settings | None, registry: Registry = REGISTRY) -> tuple[WantedLabel, ...]:
    """The labels, in the registry's order, each name once: a config key's by the name the config gives
    it, and the `role:` prefix as the maintainer's and one per role [agents.roles] defines (spec 036). A
    label its writer creates is none of them"""
    met = conditions(settings)
    found: dict[LabelName, WantedLabel] = {}
    for label in registry:
        if label.wanted in met:
            for name, description in _names(label, settings):
                found.setdefault(name, WantedLabel(name, str(label.color), description))
    return tuple(found.values())


def _names(label: Label, settings: Settings | None) -> list[tuple[LabelName, str]]:
    """The names a record stands for under the settings, each with its description"""
    identity, description = label.identity, str(label.description)
    if isinstance(identity, LabelName):
        return [(identity, description)]
    if isinstance(identity, ConfigKey):
        name = _configured(identity, settings)
        return [] if name is None else [(name, description)]
    if identity == Prefix(ROLE) and settings is not None and settings.agents is not None:
        roles = dict.fromkeys([MAINTAINER, *(role.name.value for role in settings.agents.roles.roles)])
        return [(LabelName(f"{ROLE}{role}"), description.replace("{name}", role)) for role in roles]
    raise ShipmillError(f"no reading of the {identity} labels a repository wants")


def _configured(key: ConfigKey, settings: Settings | None) -> LabelName | None:
    """The label a config key names; None where the config turns it off"""
    if settings is None:
        return key.default
    match key.section, key.key:
        case "gates", "blocker_label":
            name = settings.blocker_label
        case "land.window", "queued_label":
            name = None if settings.land_window is None else settings.land_window.queued_label
        case _:
            raise ShipmillError(f"no reading of {key} for the label it names")
    return None if name is None else LabelName(name)
