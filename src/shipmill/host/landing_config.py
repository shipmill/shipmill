"""The config at the head of the branch releases land on"""

from collections.abc import Mapping
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.host.git import Git
from shipmill.policy.table import CONFIG_PATH, loads


def head_config(git: Git) -> Mapping[str, Any]:
    """S-047-2: the config at the head of the branch releases land on (Git.landing_branch, the
    branch the gate's refresh moves to), fetched first and read from git at that ref, never
    from the working tree, which a session may have left on another branch"""
    branch = git.landing_branch()
    where = f"{CONFIG_PATH} at origin/{branch}"
    text = git.config_at(branch)  # fetched and read once a tick (D-158); the branch only inside a refspec (#889)
    if text is None:
        raise ShipmillError(f"no {where} to propose config upgrades from")
    return loads(text, where)
