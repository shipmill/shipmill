"""`state setup --fix`: the parts of a repository's setup that need no decision. It writes the plugin's lines
of the Claude settings file, the labels the repository lacks and the setting that deletes a merged branch,
and nothing else. The identity is checked before the first write"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.plugin_settings import FILE, PluginSettings
from shipmill.ops.effect import RETRY
from shipmill.policy.agents import Plugin
from shipmill.policy.wanted_labels import WantedLabel


class Hub(Protocol):
    """The repository on GitHub"""

    def ready(self, labels: Sequence[WantedLabel]) -> None:
        """Refuse, before any write, where no identity may write here or a label's text may not be sent"""

    def create_label(self, label: WantedLabel) -> None:
        """Create the label as the identity [agents] names, or as the person with no [agents]"""

    def delete_merged_branches(self) -> None:
        """Turn on deleting a merged pull request's branch, as the person: the App has no right to"""


class Tree(Protocol):
    """The repository's checkout"""

    def write_settings(self, text: str | None) -> None:
        """The Claude settings file with this text; None deletes it"""


@dataclass(frozen=True, slots=True)
class Lacking:
    """What the repository lacks: the settings file as it should be, None where it is; the labels; and
    whether merged branches stay"""

    settings: PluginSettings | None
    labels: tuple[WantedLabel, ...]
    branches: bool


def settings_fix(mode: Plugin, settings: PluginSettings) -> PluginSettings | None:
    """The settings file as [agents] plugin says it should be, None when --fix leaves it: the plugin added
    under "repo", a committed one taken out under "host". One turned off on purpose stays off"""
    if mode is Plugin.REPO and settings.enabled is None:
        return settings.with_plugin()
    return settings.without_plugin() if mode is Plugin.HOST and settings.enabled else None


def fix(hub: Hub, tree: Tree, lacking: Lacking) -> None:
    """Make what is lacking. A failure after a write names what was made; a second run makes the rest"""
    hub.ready(lacking.labels)
    made: list[str] = []
    try:
        if lacking.settings is not None:
            tree.write_settings(lacking.settings.text)
            made.append(f"written {FILE}")
        for label in lacking.labels:
            hub.create_label(label)
            made.append(f"created the label {label.name}")
        if lacking.branches:
            hub.delete_merged_branches()
    except ShipmillError as exc:
        if not made:
            raise
        raise ShipmillError(f"{exc}; before that, --fix had {', '.join(made)}", RETRY) from exc
