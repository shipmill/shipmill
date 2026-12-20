"""The [agents] section of the config: what `shipmill gate` starts a Claude Code session
for, and with which prompt. The prompt carries the scope the user grants ("merge when
green" or not), so it is a reviewed, committed decision like [autonomy]. Where the session
runs (which machine, which scheduler) is not here: that belongs to the host"""

import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from shipmill import cli_command, model
from shipmill import refused as catalogue
from shipmill.autonomy import AutonomyPolicy
from shipmill.claim_lease import CLAIM_MINUTES, MINUTES_MAX, MINUTES_MIN
from shipmill.config import CONFIG_PATH, Table, config_path, loads_unchecked, read, read_unchecked
from shipmill.errors import ReleaseError
from shipmill.model import is_plain_repo
from shipmill.sandbox import SandboxConfig

_MAX_HOURS = 7 * 24  # a week
_PRUNE_HOURS = 6  # the gate's prune runs this often by default (spec 045, D-56)
_SWEEP_HOURS = 6  # the gate reads the timed sections this often by default (spec 046, D-57)
_MAX_WAIT_MINUTES = 15
_STALL_MINUTES = 30  # a headless session whose log is silent this long is stopped (spec 048)
_MAX_STALL_MINUTES = 24 * 60  # a day
_MAX_WIP = 100
MAX_SESSIONS = 8  # [agents] max_sessions' ceiling: the most gate sessions at once in a repo (S-116-1)
_IDLE_DAYS = 3  # an idle subject that names nothing to wait on is handed once more after this (spec 092)
_PARKED_DAYS = 7  # a TRIAGED issue with nothing new on it goes back to triage after this (spec 092)
_MAX_DAYS = 90
CACHE_DAYS = 7  # S-158-19: the item cache's age bound by default, a reader's max_age with none stated
# deprecated and ignored in 0.60.0 (S-031-21), refused since: dropped on load, it turns nothing
# off (spec 052, D-64)
PLUGIN_UPDATE_REMOVED = catalogue.PLUGIN_UPDATE.removed


class Mode(StrEnum):
    """How a gate session meets a decision for the user (spec 005)"""

    INTERACTIVE = "interactive"  # `claude --bg`: it asks you and waits
    HEADLESS = "headless"  # `claude -p`: it asks on GitHub and ends (D-17)


class Plugin(StrEnum):
    """Where the shipmill plugin is turned on (spec 033): per person, or for the whole repo"""

    HOST = "host"  # each person installs it on their own host; nothing in the repo turns it on
    REPO = "repo"  # .claude/settings.json enables it, so every session in the repo loads it


def plugin_of(table: Table) -> Plugin:
    """[agents] plugin: "host" when absent; any other value, or one that isn't a string, exits 2"""
    value = table.raw.get("plugin", Plugin.HOST.value)
    if not isinstance(value, str) or value not in {p.value for p in Plugin}:
        raise ReleaseError(f'{CONFIG_PATH}: [agents] plugin must be "host" (the default) or "repo", got {value!r}')
    return Plugin(value)


class WriteAs(StrEnum):
    """[agents] identity: whom a write through `shipmill gh` goes as (spec 037, spec 082)"""

    APP = "app"  # the App, when app_id is set; refused when it isn't
    HOST = "host"  # the host's gh login, as the repo chose; never with app_id (D-14)
    NONE = "none"  # nobody: the repo's owner chose that agents don't write to GitHub here; never with app_id


def identity_of(table: Table) -> WriteAs:
    """[agents] identity: "app" when absent; any other value, or one that isn't a string, exits 2"""
    value = table.raw.get("identity", WriteAs.APP.value)
    if not isinstance(value, str) or value not in {i.value for i in WriteAs}:
        raise ReleaseError(
            f'{CONFIG_PATH}: [agents] identity must be "app" (the default), "host", or "none", got {value!r}'
        )
    return WriteAs(value)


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


class Credit(StrEnum):
    """[agents] credit: whom a merge through `shipmill gh` names in Co-authored-by (spec 049)"""

    OFF = "off"  # nobody: every merge is written as GitHub writes it
    DECIDER = "decider"  # the trusted people a record shows decided the change


def credit_of(table: Table) -> Credit | None:
    """[agents] credit: None when absent, which reads as "off"; any other value, or one that
    isn't a string, exits 2. Deprecated by spec 051's author, and still read as spec 049 reads
    it while author is unset (D-63)"""
    if "credit" not in table.raw:
        return None
    value = table.raw["credit"]
    if not isinstance(value, str) or value not in {c.value for c in Credit}:
        raise ReleaseError(f'{CONFIG_PATH}: [agents] credit must be "off" (the default) or "decider", got {value!r}')
    return Credit(value)


class Author(StrEnum):
    """[agents] author: whose account an agent's issue, pull request, and merge go out as
    (spec 051, D-65); either value names the decider in a merge's Co-authored-by"""

    APP = "app"  # autonomous: the App writes, and names the decider (spec 049's trailer)
    DECIDER = "decider"  # assisted: the decider who authorized the App, else the App


def author_of(table: Table, app_id: int | None) -> Author | None:
    """[agents] author: None when absent; any other value, one that isn't a string, or author
    without app_id exits 2 naming the key and both values (S-051-1)"""
    if "author" not in table.raw:
        return None
    value = table.raw["author"]
    if not isinstance(value, str) or value not in {a.value for a in Author}:
        raise ReleaseError(f'{CONFIG_PATH}: [agents] author must be "app" or "decider", got {value!r}')
    if app_id is None:
        raise ReleaseError(
            f'{CONFIG_PATH}: [agents] author = "{value}" needs [agents] app_id: "app" and "decider" both choose '
            "how the App writes (spec 051); set app_id, or delete author"
        )
    return Author(value)


def trailer_setting(author: Author | None, credit: Credit | None) -> str | None:
    """The setting that makes a merge through `shipmill gh` name its deciders in Co-authored-by,
    as a refusal names it: author when set, whatever credit says (S-051-3), else credit =
    "decider" (S-051-4); None when neither does, and the merge runs as before (S-051-2)"""
    if author is not None:
        return f'[agents] author = "{author}"'
    if credit is Credit.DECIDER:
        return '[agents] credit = "decider"'
    return None


class MergeMethod(StrEnum):
    """[agents] merge: the method a pull request lands with (spec 072, D-96); a stack's base
    takes a merge commit under either"""

    SQUASH = "squash"  # the default, and with no key (D-63)
    MERGE = "merge"  # a merge commit, so each of the branch's commits reaches the default branch


def merge_method_of(table: Table) -> MergeMethod | None:
    """[agents] merge: None when absent, which reads as "squash"; any other value, or one that
    isn't a string, exits 2 naming the key and both values (S-072-1)"""
    if "merge" not in table.raw:
        return None
    value = table.raw["merge"]
    if not isinstance(value, str) or value not in {m.value for m in MergeMethod}:
        raise ReleaseError(f'{CONFIG_PATH}: [agents] merge must be "squash" or "merge", got {value!r}')
    return MergeMethod(value)


def verify_of(table: Table) -> tuple[str, ...]:
    """[agents] verify (spec 064): the commands a headless session relies on for verification,
    one Bash line each, in the order the check runs them; () when absent. A value that isn't a
    list of strings, an empty or blank string, one holding a newline, or one given twice exits 2
    naming the key (S-064-1)"""
    if "verify" not in table.raw:
        return ()
    value = table.raw["verify"]
    key = f"{CONFIG_PATH}: [agents] verify"
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ReleaseError(f"{key} must be a list of command strings, got {value!r}")
    seen: set[str] = set()
    for command in value:
        if not command.strip():
            raise ReleaseError(f"{key} holds an empty command; delete it, or write the command")
        if "\n" in command or "\r" in command:
            raise ReleaseError(f"{key} holds {command!r}, which spans lines; give each command as one line")
        if command in seen:
            raise ReleaseError(f"{key} lists {command!r} twice")
        seen.add(command)
    return tuple(value)


ROLES = "[agents.roles]"
MAINTAINER = "maintainer"  # the role every step an agent can't do falls back to (spec 036)
_ROLE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,44}")  # its label, role:<name>, stays within GitHub's 50
_ORG = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"  # an organization's login, as GitHub allows one
_TEAM = re.compile(rf"@(?P<org>{_ORG})/(?P<slug>[A-Za-z0-9][A-Za-z0-9_-]{{0,99}})")  # as triage_state.py


class RolesError(ReleaseError):
    """A malformed [agents.roles] (S-036-2): every reader of the config exits 2 with it, and
    doctor too, rather than reporting it as a failed check"""


@dataclass(frozen=True, slots=True)
class RoleName:
    """A role's name, such as infra: lowercase letters, digits, and '-', at most 45 characters"""

    value: str

    def __post_init__(self) -> None:
        if not _ROLE_NAME.fullmatch(self.value):
            raise RolesError(
                f"{ROLES} {self.value!r}: a role name is lowercase letters, digits, and '-', starting with a "
                "letter or digit, at most 45 characters"
            )

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Login:
    """A GitHub user's login, such as octocat; never an App's bot, name[bot]"""

    value: str

    def __post_init__(self) -> None:
        if self.value.lower().endswith("[bot]"):
            raise ReleaseError(f"{self.value!r} is an App's bot; a role is filled by people")
        if model.LOGIN.fullmatch(self.value) is None:
            raise ReleaseError(f"{self.value!r} is neither a GitHub login nor a team as @org/team")

    @property
    def key(self) -> str:
        """Logins compare case-insensitively"""
        return self.value.lower()

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Team:
    """A GitHub team, written @org/team-slug: mentioned, since a team can't be assigned"""

    org: str
    slug: str

    @classmethod
    def parse(cls, text: str) -> Team:
        m = _TEAM.fullmatch(text)
        if m is None:
            raise ReleaseError(f"{text!r} is neither a GitHub login nor a team as @org/team")
        return cls(m["org"], m["slug"])

    @property
    def key(self) -> str:
        """Teams compare case-insensitively"""
        return f"@{self.org}/{self.slug}".lower()

    def __str__(self) -> str:
        return f"@{self.org}/{self.slug}"


type Filler = Login | Team


def filler(text: str) -> Filler:
    """A role's filler as the config writes it: a login, or a team as @org/team"""
    return Team.parse(text) if text.startswith("@") else Login(text)


@dataclass(frozen=True, slots=True)
class Role:
    """A role as [agents.roles] lists it; no fillers: nobody fills it yet"""

    name: RoleName
    fillers: tuple[Filler, ...]

    @property
    def users(self) -> tuple[Login, ...]:
        return tuple(f for f in self.fillers if isinstance(f, Login))

    @property
    def teams(self) -> tuple[Team, ...]:
        return tuple(f for f in self.fillers if isinstance(f, Team))

    @classmethod
    def parse(cls, key: str, value: object) -> Role:
        name = RoleName(key)
        if isinstance(value, dict):
            raise RolesError(
                f"{ROLES} {key}: agent-filled roles aren't supported yet; list GitHub logins and @org/team entries"
            )
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise RolesError(f"{ROLES} {key} must be an array of logins and @org/team entries, got {value!r}")
        fillers: list[Filler] = []
        for text in value:
            try:
                found = filler(text)
            except ReleaseError as exc:
                raise RolesError(f"{ROLES} {key}: {exc}") from None
            if any(found.key == f.key for f in fillers):
                raise RolesError(f"{ROLES} {key} lists {found} twice")
            fillers.append(found)
        role = cls(name, tuple(fillers))
        if key == MAINTAINER and role.fillers and not role.users:
            raise RolesError(
                f"{ROLES} {MAINTAINER} lists only teams; the maintainer's steps are assigned at once and a team "
                "can't be assigned, so list at least one login"
            )
        return role


@dataclass(frozen=True, slots=True)
class RolesConfig:
    """The [agents.roles] table (spec 036): each role's fillers, in the table's order. The
    table is optional; with none, the only role is maintainer, the host's gh login"""

    roles: tuple[Role, ...] = ()

    @classmethod
    def parse(cls, raw: object) -> RolesConfig:
        if not isinstance(raw, dict):
            raise RolesError(f"{ROLES} must be a table of role = [logins and @org/team entries], got {raw!r}")
        return cls(tuple(Role.parse(str(key), value) for key, value in raw.items()))

    def get(self, name: str) -> Role | None:
        return next((r for r in self.roles if r.name.value == name), None)


@dataclass(frozen=True, slots=True)
class AgentsConfig:
    prompt: str  # the session's prompt; {repo} becomes owner/name
    # deprecated by spec 040 and read by the gate no more: [autonomy] land decides whether open
    # pull requests are its work; None without the key, so doctor warns only when it is set
    prs: bool | None
    retry_hours: int  # unchanged findings start a new session after this
    prune_hours: int = _PRUNE_HOURS  # the gate prunes landed worktrees this often; 0: every tick (spec 045)
    sweep_hours: int = _SWEEP_HOURS  # the gate reads the timed sections this often (spec 046)
    idle_days: int = _IDLE_DAYS  # an idle subject naming nothing to wait on is handed again after this; 0: never
    parked_days: int = _PARKED_DAYS  # a TRIAGED issue with nothing new goes back to triage after this; 0: never
    cache_days: int = CACHE_DAYS  # S-158-19: an item cache row older than this is read again (spec 158)
    catch_up: bool = True  # each tick fast-forwards the local default branch when it can't lose work (#886, D-66)
    # deprecated by D-161 and read by nothing, as the gate sends no desktop notification; None
    # without the key, so doctor warns only when it is set
    notify: bool | None = None
    remind_hours: int | None = None
    # stop an interactive session that waited this long; 0: never. A headless gate has no
    # waiting session, so doctor warns when it is set there (#2487)
    max_wait_minutes: int = _MAX_WAIT_MINUTES
    # stop a headless session whose log was silent this long; 0: never (spec 048, STALLED)
    stall_minutes: int = _STALL_MINUTES
    app_id: int | None = None  # sessions write as this GitHub App (spec 004, D-14); None: the host's gh login
    mode: Mode = Mode.INTERACTIVE  # headless: `claude -p` (spec 005); either mode asks via needs-decision (D-21)
    wip: int | None = None  # at most this many issues in progress at once, read by triage (D-32); None: no limit
    # at most this many outcomes (open opportunities) in flight at once for the product, set in
    # its home (spec 101); None: no limit
    outcomes: int | None = None
    # at most this many projects active or in focus at once for the product, set in its home
    # (spec 106); None: no limit
    projects: int | None = None
    # the gate starts no build work while this many items or more wait on the maintainer's
    # answer in the repo (spec 120); None: no limit
    questions: int | None = None
    roles: RolesConfig = RolesConfig()  # [agents.roles]: who receives a step an agent can't do (spec 036)
    plugin: Plugin = Plugin.HOST  # [agents] plugin: per person, or committed for the repo (spec 033)
    identity: WriteAs = WriteAs.APP  # [agents] identity: who `shipmill gh` writes as without app_id (spec 037)
    # [agents] credit: whom a `shipmill gh` merge names as co-author (spec 049); None without the
    # key, which reads as off, so doctor warns only when it is set (spec 051 deprecates it)
    credit: Credit | None = None
    author: Author | None = None  # [agents] author: whose account an agent writes as (spec 051)
    verify: tuple[str, ...] = ()  # [agents] verify: the commands a headless session must be able to run (spec 064)
    merge: MergeMethod | None = None  # [agents] merge: the landing method (spec 072); None: the default, squash
    claim_minutes: int = CLAIM_MINUTES  # [agents] claim_minutes: a claim's lease, 15 to 1440 (S-102-15)
    # [agents] state_labels: deprecated by D-154 and read by nothing, as shipmill writes and reads
    # no state label (spec 131); None without the key, so doctor warns only when it is set
    state_labels: bool | None = None
    # [agents] max_sessions: the most gate sessions that run at once in the repo, 1 to 8 (spec 116);
    # 1, the default, records and checks one launch as before it (D-63)
    max_sessions: int = 1
    # [agents] fanout_usage: a session dispatches one agent at a time once a usage window is this
    # percent used, 1 to 100 (spec 157); no default (D-63), None: no threshold
    fanout_usage: int | None = None
    # [autonomy] with spec 040's legacy reading of the prompt, as `shipmill autonomy` reads it;
    # load and Policy.parse set it, parse alone can't, as it sees [agents] only
    autonomy: AutonomyPolicy = AutonomyPolicy()
    # [agents.sandbox]: what a sandboxed headless session may reach beyond the default (spec 087)
    sandbox: SandboxConfig = SandboxConfig()
    # the catalogued keys the table set, dropped before it was read (spec 052, D-64), then the
    # malformed [agents.sandbox] keys, dropped so the session runs narrower (spec 087)
    refused: tuple[catalogue.Refusal, ...] = ()

    @classmethod
    def parse(cls, table: Table, platform: str = sys.platform) -> AgentsConfig:
        """platform is the gate's host's: off macOS, [agents.sandbox]'s local_ports and tunnels
        are dropped with a refusal each (S-087-26)"""
        # a refused key, whatever its value, is dropped before the unknown-keys check (S-052-3)
        table, refusals = catalogue.drop(table, "[agents]")
        table.allow(
            "prompt",
            "prs",
            "retry_hours",
            "prune_hours",
            "sweep_hours",
            "idle_days",
            "parked_days",
            "cache_days",
            "catch_up",
            "notify",
            "remind_hours",
            "max_wait_minutes",
            "stall_minutes",
            "app_id",
            "mode",
            "wip",
            "outcomes",
            "projects",
            "questions",
            "roles",
            "plugin",
            "identity",
            "credit",
            "author",
            "verify",
            "merge",
            "claim_minutes",
            "state_labels",
            "max_sessions",
            "fanout_usage",
            "sandbox",
        )
        sandbox, malformed = (
            SandboxConfig.parse(table.raw["sandbox"], table.where) if "sandbox" in table.raw else (SandboxConfig(), ())
        )
        sandbox, off_host = sandbox.on_host(platform)
        roles = RolesConfig.parse(table.raw["roles"]) if "roles" in table.raw else RolesConfig()
        prompt = table.string("prompt").strip()
        if not prompt:
            raise ReleaseError(f"{table.where}: prompt must not be empty")
        app_id = table.integer("app_id", default=None, low=1, high=None)
        identity = identity_of(table)
        if identity is WriteAs.HOST and app_id is not None:
            raise ReleaseError(
                f'{CONFIG_PATH}: [agents] identity = "host" and [agents] app_id can\'t both be set: a repo with an '
                'App writes as the App or not at all (D-14); delete identity, or set it to "app"'
            )
        if identity is WriteAs.NONE and app_id is not None:
            raise ReleaseError(
                f'{CONFIG_PATH}: [agents] identity = "none" and [agents] app_id can\'t both be set: "none" says '
                "agents don't write to GitHub here, app_id that they write as the App; delete one of them"
            )
        retry = table.integer("retry_hours", default=24, low=1, high=_MAX_HOURS)
        prune_hours = table.integer("prune_hours", default=_PRUNE_HOURS, low=0, high=_MAX_HOURS)
        sweep_hours = table.integer("sweep_hours", default=_SWEEP_HOURS, low=1, high=_MAX_HOURS)
        remind = table.integer("remind_hours", default=None, low=1, high=_MAX_HOURS)  # deprecated, still checked
        max_wait = table.integer("max_wait_minutes", default=_MAX_WAIT_MINUTES, low=0, high=_MAX_HOURS * 60)
        stall = table.integer("stall_minutes", default=_STALL_MINUTES, low=0, high=_MAX_STALL_MINUTES)
        idle_days = table.integer("idle_days", default=_IDLE_DAYS, low=0, high=_MAX_DAYS)
        parked_days = table.integer("parked_days", default=_PARKED_DAYS, low=0, high=_MAX_DAYS)
        cache_days = table.integer("cache_days", default=CACHE_DAYS, low=1, high=_MAX_DAYS)  # S-158-19
        claim_minutes = table.integer("claim_minutes", default=CLAIM_MINUTES, low=MINUTES_MIN, high=MINUTES_MAX)
        assert retry is not None and prune_hours is not None and sweep_hours is not None  # defaults were given
        assert max_wait is not None and stall is not None
        max_sessions = table.integer("max_sessions", default=1, low=1, high=MAX_SESSIONS)  # S-116-1
        assert idle_days is not None and parked_days is not None and claim_minutes is not None
        assert cache_days is not None
        assert max_sessions is not None
        return cls(
            prompt=prompt,
            prs=table.boolean("prs", default=False) if "prs" in table.raw else None,
            retry_hours=retry,
            prune_hours=prune_hours,
            sweep_hours=sweep_hours,
            idle_days=idle_days,
            parked_days=parked_days,
            cache_days=cache_days,
            catch_up=table.boolean("catch_up", default=True),
            notify=table.boolean("notify", default=True) if "notify" in table.raw else None,
            remind_hours=remind,
            max_wait_minutes=max_wait,
            stall_minutes=stall,
            app_id=app_id,
            mode=table.enum("mode", Mode, default=Mode.INTERACTIVE),
            wip=table.integer("wip", default=None, low=1, high=_MAX_WIP),
            outcomes=table.integer("outcomes", default=None, low=1, high=_MAX_WIP),  # S-101-1: wip's ceiling
            projects=table.integer("projects", default=None, low=1, high=_MAX_WIP),  # S-106-13: wip's ceiling
            questions=table.integer("questions", default=None, low=1, high=_MAX_WIP),  # S-120-1: wip's ceiling
            roles=roles,
            plugin=plugin_of(table),
            identity=identity,
            credit=credit_of(table),
            author=author_of(table, app_id),
            verify=verify_of(table),
            merge=merge_method_of(table),
            claim_minutes=claim_minutes,
            # S-131-10: deprecated, still checked: a value that isn't a boolean is refused
            state_labels=table.boolean("state_labels", default=False) if "state_labels" in table.raw else None,
            max_sessions=max_sessions,
            # S-157-10: a whole percent, a bool or a float refused by the read, naming the key
            fanout_usage=table.integer("fanout_usage", default=None, low=1, high=100),
            sandbox=sandbox,
            refused=(*refusals, *malformed, *off_host),
        )

    @property
    def trailer(self) -> str | None:
        """The setting that names a merge's deciders in Co-authored-by; None: no trailer"""
        return trailer_setting(self.author, self.credit)

    @property
    def merge_method(self) -> MergeMethod:
        """The method a pull request lands with: [agents] merge, squash without the key (D-96)"""
        return self.merge or MergeMethod.SQUASH

    @classmethod
    def load(cls, root: Path, repo: str | None = None, platform: str = sys.platform) -> AgentsConfig:
        """The [agents] section alone: a repo may use the gate without the release keys. repo,
        the gate's, must not be named in its own [product] (S-038-3); platform, the host's, as
        parse reads it"""
        if not (root / CONFIG_PATH).is_file():
            raise ReleaseError(f"no {CONFIG_PATH} in {root}; add an [agents] section with a prompt to use the gate")
        path = config_path(root)
        raw = read(path)
        if "agents" not in raw:
            raise ReleaseError(f"{path} has no [agents] section; add one with a prompt to use the gate")
        top = Table(raw, path.name)
        agents = cls.parse(top.table("agents"), platform)
        catalogue.report(agents.refused)
        product = ProductConfig.read(top, agents.app_id)  # the gate refuses a bad [product] too
        if product is not None:
            product.refuse_self(repo)
            product.refuse_outcomes(agents.outcomes)
            product.refuse_projects(agents.projects)
        return agents.with_autonomy(AutonomyPolicy.parse(top.table("autonomy", optional=True)))

    def with_autonomy(self, autonomy: AutonomyPolicy) -> AgentsConfig:
        """The section with the config's [autonomy], read with spec 040's legacy reading of
        this prompt (S-040-6), so the gate's levels are the ones `shipmill autonomy` prints"""
        return replace(self, autonomy=autonomy.read_prompt(self.prompt))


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


@dataclass(frozen=True, slots=True)
class ProductConfig:
    """The [product] table (spec 038, D-47): a component names its home repo, the home repo
    names its components; never both. Each repo is owner/name"""

    home: str | None = None  # in a component: the product's home repo
    repos: tuple[str, ...] = ()  # in the home repo: its component repos, none twice

    @property
    def component(self) -> bool:
        return self.home is not None

    @classmethod
    def parse(cls, table: Table, app_id: int | None) -> ProductConfig | None:
        """app_id is the same file's [agents] app_id: `repos` needs it. None for a repo that
        stands alone, `standalone = true` (spec 043), which reads as no table"""
        table.allow("home", "repos", "standalone")
        if "standalone" in table.raw:
            cls._standalone(table)
            return None
        if "home" in table.raw and "repos" in table.raw:
            raise ReleaseError(
                f"{table.where}: home and repos can't both be set; a repo is the product's home (repos) "
                "or one of its components (home)"
            )
        if "home" in table.raw:
            return cls(home=_repo(table, "home", table.string("home")))
        if "repos" not in table.raw:
            raise ReleaseError(f"{table.where}: set home (in a component) or repos (in the product's home repo)")
        repos = tuple(_repo(table, "repos", r) for r in table.strings("repos"))
        if not repos:
            raise ReleaseError(f"{table.where}: repos must list at least one repo")
        seen: set[str] = set()
        for repo in repos:
            if repo.lower() in seen:
                raise ReleaseError(f"{table.where}: repos lists {repo} twice")
            seen.add(repo.lower())
        if app_id is None:
            raise ReleaseError(
                f"{table.where}: repos needs [agents] app_id; the coordinator is the home repo's gate, "
                "and its token over the product's repos comes from that App (D-47)"
            )
        return cls(repos=repos)

    @staticmethod
    def _standalone(table: Table) -> None:
        """S-043-1: standalone takes only true, alone in the table; it needs no [agents] app_id"""
        if others := sorted(set(table.raw) - {"standalone"}):
            raise ReleaseError(
                f"{table.where}: standalone can't be set beside {others[0]}; a repo that stands alone sets "
                "standalone = true alone, a product's repo sets home or repos instead"
            )
        value = table.raw["standalone"]
        if value is not True:
            raise ReleaseError(
                f"{table.where}: standalone takes only true, got {value!r}; to join a product, replace it "
                "with home (in a component) or repos (in the product's home repo)"
            )

    @classmethod
    def read(cls, top: Table, app_id: int | None) -> ProductConfig | None:
        """The config's [product] table, or None without one or for `standalone = true`"""
        return cls.parse(top.table("product"), app_id) if "product" in top.raw else None

    @classmethod
    def load(cls, root: Path) -> ProductConfig | None:
        """The checkout's [product] alone, as `app_id_of` reads [agents]: None with no config
        file or no [product] table; a malformed one, a malformed [agents], or a TOML syntax error
        still fails. The config's requires isn't checked here (S-038-4): the credential helpers
        read this on every call, and never read the config before spec 038"""
        if not (root / CONFIG_PATH).is_file():
            return None
        path = config_path(root)
        return cls._alone(read_unchecked(path), path.name)

    @classmethod
    def of_text(cls, text: str, where: str) -> ProductConfig | None:
        """Another repo's [product] alone, read as `load` reads the checkout's, from the text
        of its config; where names it in a refusal (spec 038's doctor, D-53)"""
        return cls._alone(loads_unchecked(text, where), where)

    @classmethod
    def _alone(cls, raw: Mapping[str, Any], where: str) -> ProductConfig | None:
        if "product" not in raw:
            return None
        top = Table(raw, where)
        app_id = AgentsConfig.parse(top.table("agents")).app_id if "agents" in raw else None
        return cls.read(top, app_id)

    def refuse_outside(self, repo: str, origin: str | None, what: str) -> None:
        """S-065-7: in a component, what (a gh call without --product, a token) names only the
        checkout's origin repo; another repo, or an origin that can't be told, exits 2 naming
        D-84"""
        if self.home is None or (origin is not None and repo.lower() == origin.lower()):
            return
        own = "the checkout's origin" if origin is None else origin
        raise ReleaseError(
            f"{what} names {repo}, but this repo is a component of {self.home} ([product] home), "
            f"so its session writes only {own} and reads the product's other repos only with "
            f"`{cli_command()} gh --product <their repo>` (D-84); report work for another repo in "
            "this repo, labelled upstream"
        )

    def refuse_outcomes(self, outcomes: int | None) -> None:
        """S-101-2: a product's [agents] outcomes is set once, in its home; a component that
        sets it is refused, naming the home whose config holds the limit"""
        if self.home is None or outcomes is None:
            return
        raise ReleaseError(
            f"{CONFIG_PATH}: [agents] outcomes is set in a component of {self.home} ([product] home), but a "
            f"product's limit is set once, in its home (spec 101); delete it here and set it in {self.home}'s "
            f"{CONFIG_PATH}"
        )

    def refuse_projects(self, projects: int | None) -> None:
        """S-106-28: a product's [agents] projects is set once, in its home; a component that
        sets it is refused, naming the home whose config holds the limit"""
        if self.home is None or projects is None:
            return
        raise ReleaseError(
            f"{CONFIG_PATH}: [agents] projects is set in a component of {self.home} ([product] home), but a "
            f"product's limit is set once, in its home (spec 106); delete it here and set it in {self.home}'s "
            f"{CONFIG_PATH}"
        )

    def lists(self, repo: str) -> bool:
        """Whether [product] repos lists repo, case ignored (a home's back-link, D-53, D-84)"""
        return any(listed.lower() == repo.lower() for listed in self.repos)

    def refuse_self(self, repo: str | None) -> None:
        """S-038-3: a repo never names itself, as its home or as one of its components; None (a
        repo that can't be told) has nothing to compare"""
        if repo is None:
            return
        if self.home is not None and self.home.lower() == repo.lower():
            raise ReleaseError(f"[product] home names {self.home}, this checkout's own repo; a repo never names itself")
        if any(listed.lower() == repo.lower() for listed in self.repos):
            raise ReleaseError(f"[product] repos lists {repo}, this checkout's own repo; a repo never names itself")

    def coordinated(self, repo: str, what: str) -> tuple[str, ...]:
        """S-038-5, S-038-9: the listed repos of repo's owner, which one product token covers;
        exits 2 when the config lists no repos (not the home repo) or doesn't list repo"""
        if not self.repos:
            raise ReleaseError(f"{what} needs [product] repos in {CONFIG_PATH}; only the product's home repo has them")
        if not any(listed.lower() == repo.lower() for listed in self.repos):
            raise ReleaseError(f"{what} names {repo}, which [product] repos doesn't list: {', '.join(self.repos)}")
        owner = repo.partition("/")[0].lower()
        return tuple(listed for listed in self.repos if listed.partition("/")[0].lower() == owner)

    def refuse_product(self) -> None:
        """S-065-7: the coordinator's token is the home's, so in a component `app-token --product`
        exits 2 naming D-84; a component reads other repos through `shipmill gh --product` alone"""
        if self.home is not None:
            raise ReleaseError(
                f"app-token --product is the coordinator's, in the product's home repo {self.home}; this repo is "
                "a component ([product] home), whose session prints no token over other repos: it reads them "
                f"with `{cli_command()} gh --product <their repo>` (D-84)"
            )


def _repo(table: Table, key: str, value: str) -> str:
    if not is_plain_repo(value):
        raise ReleaseError(
            f"{table.where}: {key} holds {value!r}; each repo is owner/name of letters, digits, '.', '-', or '_'"
        )
    return value
