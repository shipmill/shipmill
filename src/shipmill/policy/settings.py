"""The settings (spec 166 section 6): the whole of .github/shipmill.toml read into one typed
`Settings`, which was `policy.Policy` and keeps that name. `load` reads strictly (R-2, R-4): a key
no parser declares, at any level, fails with `Invalid` naming the key and the fix, the keys and
readings spec 052 removed or D-63 deprecated included; [autonomy] alone sets the levels (R-9); a
malformed [agents.sandbox] key is a `RefusedKey` in `refused`, and the rest loads (O-10, R-5).

No command reads `load` in 4.0. The old tree's commands read `Settings.load` and `Settings.parse`,
the old reader, which keeps D-63's and D-64's path (`refused.py`) until it goes at 4.6"""

import sys
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from shipmill import cli_command
from shipmill.domain import ShipmillError
from shipmill.domain.items.label import BLOCKER
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.version import Part
from shipmill.policy import environments, land_window, legacy, requires
from shipmill.policy.agents import AgentsConfig, ProductConfig, read_agents
from shipmill.policy.autonomy import AutonomyPolicy
from shipmill.policy.decide import DecisionPolicy
from shipmill.policy.downstream import DownstreamConfig
from shipmill.policy.environments import Environment, OperateConfig
from shipmill.policy.land_window import LandWindow
from shipmill.policy.refused_key import NOTHING, RefusedKey
from shipmill.policy.release import (
    BumpConfig,
    BumpFrom,
    ChangelogConfig,
    HooksConfig,
    LaneRule,
    Mode,
    NoticesConfig,
    Style,
    VersionFiles,
    VersionLine,
    _command,
    _lane,
    _template,
    _version_line,
    _veto_lanes,
    releases_off,
)
from shipmill.policy.roadmap import RoadmapConfig
from shipmill.policy.schedule import Freeze
from shipmill.policy.table import Invalid, LooseTable, Table, UnknownKeys, branch_name, near_miss, raw
from shipmill.policy.trends import TrendsConfig

KEYS = (
    requires.KEY,
    "name",
    "mode",
    "branch",
    "version_files",
    "after_stamp",
    "changelog",
    "bump",
    "gates",
    "publish",
    "bot",
    "release",
    "lanes",
    "version_lines",
    "environments",
    "autonomy",
    "agents",
    "operate",
    "hooks",
    "downstream",
    "product",
    "decisions",
    "land",
    "trends",
)
"""The top-level keys the settings declare"""

JUDGED = (
    requires.KEY,
    "name",
    "mode",
    "branch",
    "version_files",
    "changelog",
    "bump",
    "lanes",
    "environments",
    "autonomy",
    "agents",
    "operate",
    "decisions",
)
"""The top-level keys a change is judged by, and those their parsers need"""


@dataclass(frozen=True, slots=True)
class Settings:
    name: str
    mode: Mode
    branch: str
    # the release side's settings: None, and no lane, only under mode = "off" without the
    # table (#856); the properties below read them and refuse a command that needs one
    version_files_config: VersionFiles | None
    changelog_config: ChangelogConfig | None
    bump_config: BumpConfig | None
    lanes: Mapping[Lane, LaneRule]
    blocker_label: str | None
    blocker_lanes: frozenset[Lane]
    freezes: tuple[Freeze, ...]
    freeze_lanes: frozenset[Lane]
    veto_lanes: frozenset[Lane]  # [gates] veto_lanes: a release waits for the veto windows it ships (spec 059)
    version_lines: tuple[VersionLine, ...]
    after_stamp: tuple[tuple[str, ...], ...]
    tag_message: str
    release_title: str
    bot_name: str
    bot_email: str
    environments: Mapping[str, Environment]
    operate: OperateConfig  # the [operate] section, or its defaults
    autonomy: AutonomyPolicy = AutonomyPolicy()
    agents: AgentsConfig | None = None  # the gate's [agents] section; validated here, read by the gate
    # the deprecated [roadmap] section (D-32): validated by the old reader, read by nothing; None
    # from `load`, which refuses it (R-4)
    roadmap: RoadmapConfig | None = None
    # the deprecated [notices] section (D-69): validated by the old reader, read by nothing; None
    # from `load`, which refuses it (R-4)
    notices: NoticesConfig | None = None
    hooks: HooksConfig = HooksConfig()  # [hooks]: validated here, read by the plugin's hook (spec 026)
    downstream: DownstreamConfig | None = None  # [downstream]: the repos tested on a pull request (spec 032)
    product: ProductConfig | None = None  # [product]: the product's home or components (spec 038, D-47)
    decisions: DecisionPolicy = DecisionPolicy()  # [decisions]: each zone's level, or its default (spec 030, D-48)
    land_window: LandWindow | None = None  # [land.window]: the hours held pull requests merge in (spec 056)
    trends: TrendsConfig | None = None  # [trends]: the series trends.py compares (spec 078); off without it
    # the keys dropped with a coded refusal (R-5): the malformed [agents.sandbox] keys; the old
    # reader puts the catalogued keys the config sets before them, [agents]'s included (spec 052)
    refused: tuple[RefusedKey, ...] = ()
    # the top-level branch as the config sets it, None without the key: the watch then reads GitHub's
    # default branch (#694), where `branch` reads main
    set_branch: str | None = None
    release_app_id: int | None = None  # [release] app_id: the App releases land as (spec 172)

    @property
    def land_app_id(self) -> int | None:
        """The App a release pushes protected branches as (spec 172): [release] app_id, else
        [agents] app_id; None with neither"""
        if self.release_app_id is not None:
            return self.release_app_id
        return None if self.agents is None else self.agents.app_id

    def lane_off(self, lane: Lane) -> RefusedKey | None:
        """The refusal that turns the lane off, configured as it is (S-052-6), or None"""
        return next((r for r in self.refused if r.lane is lane), None)

    @property
    def incident_label(self) -> str | None:
        """The label of the incident issues shipmill operate opens, a health or a compare
        incident (spec 084); None when no environment has a health URL or declares probes, so
        no incident can open"""
        if not any(e.health or e.probes for e in self.environments.values()):
            return None
        return self.operate.incident_label

    @property
    def push_health(self) -> bool:
        """Whether a push environment sets health: its rollback moves shipmill/rollback/<env>,
        a branch, so operate's job needs contents: write there and only there (spec 125, D-9,
        D-143)"""
        return any(e.push and e.health for e in self.environments.values())

    @property
    def _changelog(self) -> ChangelogConfig:
        if self.changelog_config is None:
            raise ShipmillError(releases_off("[changelog]"))
        return self.changelog_config

    @property
    def _bump(self) -> BumpConfig:
        if self.bump_config is None:
            raise ShipmillError(releases_off("[bump]"))
        return self.bump_config

    @property
    def version_files(self) -> VersionFiles:
        if self.version_files_config is None:
            raise ShipmillError(releases_off("version_files"))
        return self.version_files_config

    @property
    def changelog(self) -> str:
        return self._changelog.path

    @property
    def style(self) -> Style:
        return self._changelog.style

    @property
    def fragments(self) -> str | None:
        """[changelog] fragments: the changelog fragments folder, or None (spec 013)"""
        return self._changelog.fragments

    @property
    def bump_from(self) -> BumpFrom:
        return self._bump.source

    @property
    def bump_headings(self) -> Mapping[str, Part]:
        return self._bump.headings

    @property
    def minor_paths(self) -> tuple[str, ...]:
        return self._bump.minor_paths

    @classmethod
    def load(cls, path: Path, platform: str = sys.platform) -> Settings:
        """The old reader (D-63, D-64): the file at path, its catalogued keys dropped with a
        refusal each, said once per command on stderr (S-052-5), and its deprecated keys and
        readings read. `policy.load` is the strict read"""
        return legacy.policy_load(path, platform)

    @classmethod
    def parse(cls, raw: Mapping[str, Any], where: str, platform: str = sys.platform) -> Settings:
        """The old reader's parse of a config's TOML, as `load` reads it, saying nothing.
        platform is the host's, which [agents.sandbox] local_ports and tunnels depend on
        (S-087-26)"""
        return legacy.policy(raw, where, platform)

    def rule(self, lane: Lane) -> LaneRule:
        if not self.lanes:  # only under mode = "off" without [lanes]
            raise ShipmillError(releases_off("[lanes]"))
        if lane not in self.lanes:
            raise ShipmillError(f"lane {lane} is not enabled in the policy's [lanes]")
        return self.lanes[lane]

    @property
    def major_headings(self) -> frozenset[str]:
        """The headings whose entries bump the major part: a stable candidate holding one is
        breaking and waits for the maintainer (spec 029); none under from = 'paths' or without [bump]"""
        if self.bump_config is None or self.bump_config.source is not BumpFrom.HEADINGS:
            return frozenset()
        return frozenset(h for h, part in self.bump_config.headings.items() if part is Part.MAJOR)

    @property
    def can_break(self) -> bool:
        """Whether the stable lane can have a breaking candidate, which a proposal issue holds
        until a person releases it"""
        return Lane.STABLE in self.lanes and bool(self.major_headings)

    @property
    def quiet_minutes(self) -> int:
        """The longest quiet trigger across the lanes"""
        return max((r.quiet_minutes or 0 for r in self.lanes.values()), default=0)

    @property
    def settle_minutes(self) -> int:
        """How long the settle job waits after a push: none when the mode is off, since plan then skips"""
        return 0 if self.mode is Mode.OFF else self.quiet_minutes


Policy = Settings
"""The settings under the name the old tree imports them by (S-166-1)"""


def read_settings(
    raw: Mapping[str, Any],
    where: str,
    platform: str = sys.platform,
    table: Callable[[Mapping[str, Any], str], Table] = Table,
) -> Settings:
    """A config's TOML read strictly into settings (R-2): every table through its parser, a key
    no parser declares refused naming it, [autonomy] alone setting the levels (R-9). Raises the
    parser's own error, whose message the old reader keeps; `load` turns it into `Invalid`.
    platform is the host's, which [agents.sandbox] local_ports and tunnels depend on (S-087-26);
    table is how the tables are read, `Table` refusing a key no parser declares"""
    requires.check(raw)  # first: a config newer than this CLI says so, not "unknown keys" (spec 031)
    top = table(raw, where)
    top.allow(*KEYS)
    mode = top.enum("mode", Mode)
    # releases off: the release side's tables may be left out, and one that is there is read as ever (#856)
    needed = mode is not Mode.OFF
    changelog = ChangelogConfig.parse(top.table("changelog")) if needed or "changelog" in raw else None
    bump = BumpConfig.parse(top.table("bump"), where) if needed or "bump" in raw else None
    version_files = top.enum("version_files", VersionFiles) if needed or "version_files" in raw else None
    gates = top.table("gates", optional=True)
    gates.allow("blocker_label", "blocker_lanes", "freeze", "freeze_lanes", "veto_lanes")
    publish = top.table("publish", optional=True)
    publish.allow("tag_message", "release_title")
    bot = top.table("bot", optional=True)
    bot.allow("name", "email")
    release = top.table("release", optional=True)
    release.allow("app_id")
    lanes: dict[Lane, LaneRule] = {}
    if needed or "lanes" in raw:
        lanes_table = top.table("lanes")
        lanes_table.allow(*Lane)
        for k in lanes_table.raw:
            lanes[Lane(k)] = _lane(Lane(k), lanes_table.table(k))
        if not lanes:
            raise ShipmillError(f"{where}: [lanes] enables no lane")
    if Lane.STABLE in lanes and lanes[Lane.STABLE].promote and Lane.RC not in lanes:
        raise ShipmillError(f"{where}: lanes.stable promotes from rc, but lanes.rc is not enabled")
    declared = environments.parse(top.table("environments", optional=True), lanes)
    operate = OperateConfig.parse(top.table("operate", optional=True))
    autonomy_table = top.table("autonomy", optional=True)
    autonomy = AutonomyPolicy.parse(autonomy_table)
    autonomy.require_environments(declared.keys(), autonomy_table.where)
    agents = read_agents(top.table("agents"), platform) if "agents" in raw else None
    if agents is not None:  # R-9: the gate's levels are [autonomy]'s alone
        agents = replace(agents, autonomy=autonomy)
    product = ProductConfig.read(top, None if agents is None else agents.app_id)
    if product is not None and agents is not None:
        product.refuse_outcomes(agents.outcomes)  # S-101-2: the limit is set in the home
        product.refuse_projects(agents.projects)  # S-106-28: so is the projects limit
    hooks = HooksConfig.parse(top.table("hooks", optional=True))
    downstream = DownstreamConfig.parse(top.table("downstream")) if "downstream" in raw else None
    decisions = DecisionPolicy.parse(top.table("decisions", optional=True))
    window = land_window.read(top)
    name = top.string("name")
    return Settings(
        name=name,
        mode=mode,
        branch=branch_name(top.string("branch", default="main"), where),
        version_files_config=version_files,
        changelog_config=changelog,
        bump_config=bump,
        lanes=lanes,
        blocker_label=gates.string("blocker_label", default=BLOCKER) or None,
        blocker_lanes=frozenset(gates.enums("blocker_lanes", Lane, default=(Lane.RC, Lane.STABLE))),
        freezes=tuple(Freeze.parse(f) for f in gates.strings("freeze", default=())),
        freeze_lanes=frozenset(gates.enums("freeze_lanes", Lane, default=(Lane.DEV, Lane.RC, Lane.STABLE))),
        veto_lanes=_veto_lanes(gates),
        version_lines=tuple(_version_line(i, t) for i, t in enumerate(top.tables("version_lines"))),
        after_stamp=tuple(_command(c, where) for c in top.strings("after_stamp", default=())),
        tag_message=_template(publish, "tag_message", name),
        release_title=_template(publish, "release_title", name),
        bot_name=bot.string("name", default="github-actions[bot]"),
        bot_email=bot.string("email", default="41898282+github-actions[bot]@users.noreply.github.com"),
        environments=declared,
        autonomy=autonomy,
        agents=agents,
        operate=operate,
        hooks=hooks,
        downstream=downstream,
        product=product,
        decisions=decisions,
        land_window=window,
        trends=TrendsConfig.parse(top.table("trends")) if "trends" in raw else None,
        refused=() if agents is None else agents.refused,
        set_branch=top.string("branch") if "branch" in raw else None,
        release_app_id=release.integer("app_id", default=None, low=1, high=None),
    )


def load(text: str, where: str = requires.FILE, platform: str = sys.platform) -> Settings:
    """The whole config, read strictly into one `Settings` (spec 166 section 6, S-166-16): any
    fault, a syntax error, an unmet `requires`, a key no parser declares or a bad value, raises
    `Invalid` naming the key and the fix, which exits 2. where names the file, or the ref it was
    read at; platform is the host's (S-087-26). Every command reads this, save one the merge gate
    judges a pull request by, which reads `judged`"""
    try:
        return read_settings(raw(text, where), where, platform)
    except UnknownKeys as exc:
        named = ", ".join(exc.unknown)
        fix = f"take {named} out of {exc.where}; for a key shipmill once read, `{cli_command()} upgrade` lists the edit"
        raise Invalid(str(exc), fix) from None
    except ShipmillError as exc:
        raise Invalid(str(exc), exc.fix or f"correct the value the message names in {where}") from None


DECISIONS = "decisions"
UNKNOWN = "is no key shipmill reads"
RETIRED = frozenset(
    {("", "roadmap"), ("", "notices")}
    | {("[agents]", key) for key in ("prs", "notify", "remind_hours", "credit", "state_labels")}
)
"""The keys, each after its table, that `load` no longer declares and the old reader still takes: `refused`'s
two lists of deprecated keys, until it goes at 4.6"""


def judged(text: str, where: str, platform: str = sys.platform, tables: Collection[str] = ()) -> Settings:
    """The settings of the default branch, for a command the merge gate judges a pull request by, and for the
    merge; every other command reads `load`. A key no parser declares is dropped and listed in `refused`,
    since refusing it would hold every pull request, the one that removes it included (spec 171 section 5).
    A malformed value of `JUDGED` still raises `Invalid`, and so does a typo that would lose a protection
    unseen (#3550): a key of [decisions] that is no zone, a mistyped name of the table [decisions] or
    [land.window], and an unknown key of [land.window] when tables names "land". tables are the tables a
    command reads beyond `JUDGED`; the others aren't read"""
    dropped: list[tuple[str, str]] = []
    try:
        found = raw(text, where)
        strays = [("", key) for key in sorted(set(found) - set(KEYS))]
        _refuse_lost_tables(found, where)
        kept = {key: value for key, value in found.items() if key in JUDGED or key in tables}
        settings = read_settings(kept, where, platform, lambda table, name: LooseTable(table, name, dropped))
    except ShipmillError as exc:
        fix = f"correct it in {where}; the merge gate reads this too, so the maintainer merges the fix by hand"
        meant = []
        if isinstance(exc, UnknownKeys):
            meant = [f"did you mean {name}?" for key in exc.unknown if (name := near_miss(key, exc.allowed))]
        raise Invalid("; ".join([str(exc), *meant]), exc.fix or fix) from None
    return replace(settings, refused=settings.refused + _read_past(found, where, strays, dropped))


WHO = ("app_id", "identity", "author")
"""The keys of [agents] that say whom a write goes out as"""


def agents_alone(text: str, where: str) -> tuple[AgentsConfig | None, tuple[RefusedKey, ...]]:
    """The [agents] table alone and its keys that were read past, for `shipmill gh` and the writes, which a key
    shipmill removed doesn't stop (D-234), nor any other table, nor an unmet `requires` (S-038-4). None
    without the table; a malformed value of it still raises, and so does a key that was probably meant to be
    one of `WHO`, since reading past it would change whom the write goes out as"""
    found = raw(text, where)
    if "agents" not in found:
        return None, ()
    table, dropped = Table(found, where).table("agents"), list[tuple[str, str]]()
    agents = read_agents(LooseTable(table.raw, table.where, dropped))
    for name, key in dropped:
        if name == table.where and (meant := near_miss(key, WHO)) is not None:
            raise Invalid(f"{name} {key} {UNKNOWN}; did you mean {meant}?", f"correct {key} in {where}")
    return agents, agents.refused + _read_past(found, where, [], dropped)


def _read_past(
    found: Mapping[str, Any], where: str, strays: list[tuple[str, str]], dropped: list[tuple[str, str]]
) -> tuple[RefusedKey, ...]:
    """The refusals of the keys no parser declares: strays from the top level, dropped from its tables"""
    every = strays + [(table.removeprefix(where).strip().replace("] [", "."), key) for table, key in dropped]
    known = {(key.table, key.key): key for key in legacy.removed(found)}
    return tuple(known.get(stray) or _stray(*stray) for stray in every)


def _refuse_lost_tables(found: Mapping[str, Any], where: str) -> None:
    """Refuse a mistyped name of the table [decisions] or [land.window], whose levels or hours would be lost
    unseen: a near miss of the first, and for the second any other key of [land] or a `window` table of a
    top-level table shipmill doesn't know"""
    land = found.get("land")
    for key in sorted(set(land) - {"window"}) if isinstance(land, dict) else ():
        raise ShipmillError(f"{where}: [land] {key} {UNKNOWN}; did you mean {land_window.SECTION}?")
    for name in sorted(set(found) - set(KEYS)):
        table = found[name]
        if not isinstance(table, dict):
            continue
        if near_miss(name, [DECISIONS]):
            raise ShipmillError(f"{where}: [{name}] is no table shipmill knows; did you mean [{DECISIONS}]?")
        if isinstance(table.get("window"), dict):
            raise ShipmillError(
                f"{where}: [{name}.window] is no table shipmill knows; did you mean {land_window.SECTION}?"
            )


def _stray(table: str, key: str) -> RefusedKey:
    why = "" if (table, key) in RETIRED else UNKNOWN
    return RefusedKey(table or "top level", key, "166", NOTHING, "delete it", why=why)
