"""The checkout's [agents.roles] for the gate and `status` (spec 036). The roles themselves are
`policy.roles`'s since spec 169, slice 23, and every name is imported back; `shipmill roles` is
`commands/roles.py`"""

from pathlib import Path

from shipmill import refused
from shipmill.agents import AgentsConfig, RolesConfig
from shipmill.config import CONFIG_PATH, Table, config_path, read
from shipmill.policy.roles import GATE_MAINTAINER as GATE_MAINTAINER
from shipmill.policy.roles import LoginReader as LoginReader
from shipmill.policy.roles import ResolvedRole as ResolvedRole
from shipmill.policy.roles import arguments as arguments
from shipmill.policy.roles import resolve as resolve


def configured(root: Path) -> RolesConfig:
    """The checkout's [agents.roles]: none with no config file, no [agents], or no roles table;
    a malformed [agents] still fails"""
    if not (root / CONFIG_PATH).is_file():
        return RolesConfig()
    path = config_path(root)
    raw = read(path)
    if "agents" not in raw:
        return RolesConfig()
    agents = AgentsConfig.parse(Table(raw, path.name).table("agents"))
    refused.report(agents.refused)
    return agents.roles
