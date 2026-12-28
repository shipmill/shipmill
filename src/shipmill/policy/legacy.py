"""The old reader's entry points (spec 166 section 6). No command reads `policy.load` in 4.0: the
old tree's commands call `Settings.load`, `Settings.parse`, `AgentsConfig.parse` and
`AgentsConfig.load` as before, and each hands its work here, to
`refused.py`, the old reader's wrapper, which drops the catalogued keys with their refusals and
reads the deprecated keys and readings (D-63, D-64) around the strict parsers. So `policy/` holds
no catalogued key, and the settings types are declared once.

The one module of `policy` that reaches the old tree, inside each function and through `ALLOWED`;
it goes with the old reader at 4.6"""

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from shipmill.policy.agents import AgentsConfig
    from shipmill.policy.refused_key import RefusedKey
    from shipmill.policy.settings import Settings
    from shipmill.policy.table import Table


def policy(raw: Mapping[str, Any], where: str, platform: str = sys.platform) -> Settings:
    """`Settings.parse`: the old reader's parse of a config's TOML"""
    from shipmill import refused

    return refused.policy(raw, where, platform)


def policy_load(path: Path, platform: str = sys.platform) -> Settings:
    """`Settings.load`: the old reader's read of the file at path"""
    from shipmill import refused

    return refused.policy_load(path, platform)


def removed(raw: Mapping[str, Any]) -> tuple[RefusedKey, ...]:
    """The keys of the old reader's catalogue the config sets, each with its spec and its fix (spec 052)"""
    from shipmill import refused

    return refused.found(raw)


def deprecated() -> frozenset[tuple[str, str]]:
    """The keys, each after its table, that `policy.load` no longer declares and the old reader still takes"""
    from shipmill import refused

    return frozenset(
        [("", key) for key in refused.DEPRECATED] + [("[agents]", key) for key in refused.DEPRECATED_AGENTS]
    )


def agents(table: Table, platform: str = sys.platform) -> AgentsConfig:
    """`AgentsConfig.parse`: the old reader's [agents]"""
    from shipmill import refused

    return refused.agents(table, platform)


def agents_load(root: Path, repo: str | None, platform: str = sys.platform) -> AgentsConfig:
    """`AgentsConfig.load`: the old reader's [agents] of the checkout's config, alone"""
    from shipmill import refused

    return refused.agents_load(root, repo, platform)


def soak_removed() -> str:
    """`policy.SOAK_REMOVED`: the line a load raised for [lanes.stable] min_soak_days before spec
    052, which the old reader's catalogue holds"""
    from shipmill import refused

    return refused.MIN_SOAK_DAYS.removed
