"""The [agents] section of the config: what `shipmill gate` starts a Claude Code session
for, and with which prompt. The settings and their parsers are `policy.agents`'s since spec 166
section 1; every name is imported back, so its importers keep working. This module keeps what
`shipmill gh` reads of the checkout's config, through the old reader (R-2), until it moves"""

from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command
from shipmill import refused as catalogue
from shipmill.claim_lease import CLAIM_MINUTES
from shipmill.config import CONFIG_PATH, Table, config_path, read
from shipmill.model import is_plain_repo
from shipmill.policy.agents import _IDLE_DAYS as _IDLE_DAYS
from shipmill.policy.agents import _MAX_DAYS as _MAX_DAYS
from shipmill.policy.agents import _MAX_HOURS as _MAX_HOURS
from shipmill.policy.agents import _MAX_STALL_MINUTES as _MAX_STALL_MINUTES
from shipmill.policy.agents import _MAX_WAIT_MINUTES as _MAX_WAIT_MINUTES
from shipmill.policy.agents import _MAX_WIP as _MAX_WIP
from shipmill.policy.agents import _ORG as _ORG
from shipmill.policy.agents import _PARKED_DAYS as _PARKED_DAYS
from shipmill.policy.agents import _PRUNE_HOURS as _PRUNE_HOURS
from shipmill.policy.agents import _ROLE_NAME as _ROLE_NAME
from shipmill.policy.agents import _STALL_MINUTES as _STALL_MINUTES
from shipmill.policy.agents import _SWEEP_HOURS as _SWEEP_HOURS
from shipmill.policy.agents import _TEAM as _TEAM
from shipmill.policy.agents import CACHE_DAYS as CACHE_DAYS
from shipmill.policy.agents import MAINTAINER as MAINTAINER
from shipmill.policy.agents import MAX_SESSIONS as MAX_SESSIONS
from shipmill.policy.agents import ROLES as ROLES
from shipmill.policy.agents import AgentsConfig as AgentsConfig
from shipmill.policy.agents import Author as Author
from shipmill.policy.agents import Credit as Credit
from shipmill.policy.agents import Filler as Filler
from shipmill.policy.agents import Login as Login
from shipmill.policy.agents import MergeMethod as MergeMethod
from shipmill.policy.agents import Mode as Mode
from shipmill.policy.agents import Plugin as Plugin
from shipmill.policy.agents import ProductConfig as ProductConfig
from shipmill.policy.agents import Role as Role
from shipmill.policy.agents import RoleName as RoleName
from shipmill.policy.agents import RolesConfig as RolesConfig
from shipmill.policy.agents import RolesError as RolesError
from shipmill.policy.agents import Team as Team
from shipmill.policy.agents import WriteAs as WriteAs
from shipmill.policy.agents import _repo as _repo
from shipmill.policy.agents import author_of as author_of
from shipmill.policy.agents import credit_of as credit_of
from shipmill.policy.agents import filler as filler
from shipmill.policy.agents import identity_of as identity_of
from shipmill.policy.agents import merge_method_of as merge_method_of
from shipmill.policy.agents import plugin_of as plugin_of
from shipmill.policy.agents import read_agents as read_agents
from shipmill.policy.agents import trailer_setting as trailer_setting
from shipmill.policy.agents import verify_of as verify_of

# deprecated and ignored in 0.60.0 (S-031-21), refused since: dropped on load, it turns nothing
# off (spec 052, D-64)
PLUGIN_UPDATE_REMOVED = catalogue.PLUGIN_UPDATE.removed


def identity_choices(repo: str) -> list[str]:
    """S-082-4, S-082-10: the three choices of whom agents write as, and the setup that records
    one; the setup line names owner/name, a placeholder where the repo has none"""
    command = cli_command()  # #236: the form the person can run, as every hint names it
    slug = repo if is_plain_repo(repo) else "<owner/name>"
    return [
        f"choose whom agents write as here, in [agents] of {CONFIG_PATH}: the App (app_id = <id>, from "
        f'`{command} app-create`), your own login (identity = "host"), or nobody (identity = "none")',
        f"or let setup ask once and record it: /shipmill:shipmill-setup {slug}",
    ]


def app_id_of(root: Path) -> int | None:
    """The checkout's [agents] app_id, or None with no config file, no [agents] section, or no
    app_id; a malformed [agents] section still fails"""
    return gh_identity_of(root).app_id


@dataclass(frozen=True, slots=True)
class GhIdentity:
    """What `shipmill gh` reads of a checkout's config (spec 037): [agents] app_id, identity,
    credit (spec 049), author (spec 051), and merge (spec 072), and whether the config file
    exists, which the refusal names"""

    config: bool  # .github/shipmill.toml exists
    app_id: int | None = None
    identity: WriteAs = WriteAs.APP
    credit: Credit | None = None
    author: Author | None = None
    merge: MergeMethod | None = None  # None: no key, which reads as squash
    claim_minutes: int = CLAIM_MINUTES  # [agents] claim_minutes, `shipmill claim`'s lease (S-102-15)
    questions: int | None = None  # [agents] questions: queue's limit line from the labels too (S-120-10, S-123-9)
    fanout_usage: int | None = None  # [agents] fanout_usage, `shipmill usage`'s threshold (spec 157)

    @property
    def trailer(self) -> str | None:
        """The setting that names a merge's deciders in Co-authored-by; None: no trailer"""
        return trailer_setting(self.author, self.credit)

    @property
    def merge_method(self) -> MergeMethod:
        """The method a pull request lands with: [agents] merge, squash without the key (D-96)"""
        return self.merge or MergeMethod.SQUASH


def gh_identity_of(root: Path) -> GhIdentity:
    """The checkout's [agents] app_id and identity, parsed once; the defaults with no config
    file or no [agents] section. A malformed [agents] section still fails"""
    if not (root / CONFIG_PATH).is_file():
        return GhIdentity(config=False)
    path = config_path(root)
    raw = read(path)
    if "agents" not in raw:
        return GhIdentity(config=True)
    agents = AgentsConfig.parse(Table(raw, path.name).table("agents"))
    catalogue.report(agents.refused)
    return GhIdentity(
        True,
        agents.app_id,
        agents.identity,
        agents.credit,
        agents.author,
        agents.merge,
        agents.claim_minutes,
        agents.questions,
        agents.fanout_usage,
    )
