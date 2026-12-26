"""The open pull requests a gate's change check listed, as the tick's rules read them (spec 173, slice 16)"""

from collections.abc import Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_check import Changes
from shipmill.domain.gate.depends import ListedPull
from shipmill.domain.items.label import Labels
from shipmill.domain.reference import ItemRef


def open_pulls(changes: Changes) -> tuple[ListedPull, ...]:
    """None from a source that reads none"""
    listed = changes.known.get("prs", [])
    if not isinstance(listed, list):
        raise ShipmillError(f"the change check's pull requests are {str(listed)[:200]}, not a list")
    return tuple(_open_pull(node) for node in listed)


def _open_pull(node: Mapping[str, Any]) -> ListedPull:
    return ListedPull(
        int(node["number"]),
        () if node["isDraft"] or node["isCrossRepository"] else _depends(node),
        Labels.of(str(label["name"]) for label in node["labels"]),
        tuple(str(assignee["login"]) for assignee in node["assignees"]),
    )


def _depends(node: Mapping[str, Any]) -> tuple[ItemRef, ...]:
    """As its reading and its waits-on pairs name them (S-160-23)"""
    found = node["depends"]
    if not isinstance(found, list) or not all(isinstance(ref, str) for ref in found):
        raise ShipmillError(f"the change check's #{node['number']} depends on {str(found)[:200]}, not a list of items")
    return tuple(ItemRef.parse(ref) for ref in found)
