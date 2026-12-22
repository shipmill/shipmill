"""The old reader's entry points (spec 166 section 6). No command reads `policy.load` in 4.0: the
old tree's commands call `Settings.load`, `Settings.parse`, `AgentsConfig.parse`,
`AgentsConfig.load` and `AutonomyPolicy.read_prompt` as before, and each hands its work here, to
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
    from shipmill.policy.autonomy import AutonomyPolicy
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


def agents(table: Table, platform: str = sys.platform) -> AgentsConfig:
    """`AgentsConfig.parse`: the old reader's [agents]"""
    from shipmill import refused

    return refused.agents(table, platform)


def agents_load(root: Path, repo: str | None, platform: str = sys.platform) -> AgentsConfig:
    """`AgentsConfig.load`: the old reader's [agents] of the checkout's config, alone"""
    from shipmill import refused

    return refused.agents_load(root, repo, platform)


def with_autonomy(agents: AgentsConfig, autonomy: AutonomyPolicy) -> AgentsConfig:
    """`AgentsConfig.with_autonomy`: [autonomy] with spec 040's reading of the prompt"""
    from shipmill import refused

    return refused.with_autonomy(agents, autonomy)


def read_prompt(autonomy: AutonomyPolicy, prompt: str) -> AutonomyPolicy:
    """`AutonomyPolicy.read_prompt`: spec 040's legacy reading of [agents] prompt (S-040-6)"""
    from shipmill import refused

    return refused.read_prompt(autonomy, prompt)


def soak_removed() -> str:
    """`policy.SOAK_REMOVED`: the line a load raised for [lanes.stable] min_soak_days before spec
    052, which the old reader's catalogue holds"""
    from shipmill import refused

    return refused.MIN_SOAK_DAYS.removed
