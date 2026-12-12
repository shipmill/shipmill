"""The release policy, in .github/shipmill.toml:
which lanes a project releases on, what makes each one due, what holds it, and what a
release rewrites and publishes"""

import re
import shlex
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any

from shipmill import environments, label_registry, land_window, requires
from shipmill import refused as catalogue
from shipmill.agents import AgentsConfig, ProductConfig
from shipmill.autonomy import AutonomyPolicy
from shipmill.config import Table, TrendsConfig, branch_name, read
from shipmill.decide import DecisionPolicy
from shipmill.downstream import DownstreamConfig
from shipmill.environments import Environment, OperateConfig
from shipmill.errors import ReleaseError
from shipmill.land_window import LandWindow
from shipmill.lanes import Lane as Lane  # re-exported: most modules name a lane through the policy
from shipmill.roadmap import RoadmapConfig
from shipmill.schedule import Freeze, Window
from shipmill.version import Part

_MAX_QUIET = 300  # a GitHub job runs at most 6 hours; leave room for the rest of the run
# deprecated in 0.53.0, honoured through 0.55.0, refused since: dropped on load, it turns the
# stable lane off (spec 052, D-64)
SOAK_REMOVED = catalogue.MIN_SOAK_DAYS.removed

# When several lanes are due in one run, the first one here releases; the next run takes the rest
PRIORITY = (Lane.HOTFIX, Lane.STABLE, Lane.RC, Lane.DEV)


class Mode(StrEnum):
    OFF = "off"
    DRY_RUN = "dry-run"
    RELEASE = "release"


class Style(StrEnum):
    KEEP_A_CHANGELOG = "keep-a-changelog"  # "## [1.2.0] - 2026-10-01", category headings, compare links
    DASH = "dash"  # "## 1.2.0 — 2026-10-01", one ### block per entry


class VersionFiles(StrEnum):
    PYPROJECT = "pyproject"  # pyproject.toml's [project] version and the project's uv.lock entry
    NONE = "none"  # the version lives only in tags and the CHANGELOG


class BumpFrom(StrEnum):
    HEADINGS = "headings"  # the category headings of the pending entries
    PATHS = "paths"  # whether files matching minor_paths changed since the last stable tag


def releases_off(table: str) -> str:
    """The refusal of a release command whose table a config with releases off leaves out (#856)"""
    return f'releases off (mode = "off"): the config has no {table}, which this command reads; add {table} to release'


@dataclass(frozen=True, slots=True)
class ChangelogConfig:
    """[changelog]: the file a release stamps, its style, and its fragments folder (spec 013)"""

    path: str
    style: Style
    fragments: str | None  # the changelog fragments folder, or None

    @classmethod
    def parse(cls, t: Table) -> ChangelogConfig:
        t.allow("path", "style", "fragments")
        fragments = _fragments(t) if "fragments" in t.raw else None
        return cls(t.string("path", default="CHANGELOG.md"), t.enum("style", Style), fragments)


@dataclass(frozen=True, slots=True)
class BumpConfig:
    """[bump]: what decides the part a stable release bumps"""

    source: BumpFrom
    headings: Mapping[str, Part]
    minor_paths: tuple[str, ...]

    @classmethod
    def parse(cls, t: Table, where: str) -> BumpConfig:
        source = t.enum("from", BumpFrom)
        headings: dict[str, Part] = {}
        minor_paths: tuple[str, ...] = ()
        if source is BumpFrom.HEADINGS:
            t.allow("from", *Part)
            for part in Part:
                for heading in t.strings(part.value, default=()):
                    if heading in headings:
                        raise ReleaseError(f"{where}: [bump] lists heading {heading!r} twice")
                    headings[heading] = part
            if not headings:
                raise ReleaseError(f"{where}: [bump] from = 'headings' needs major, minor, or patch lists")
        else:
            t.allow("from", "minor_paths")
            minor_paths = t.strings("minor_paths")
            if not minor_paths:
                raise ReleaseError(f"{where}: [bump] from = 'paths' needs a non-empty minor_paths")
        return cls(source, headings, minor_paths)


@dataclass(frozen=True, slots=True)
class VersionLine:
    file: str
    pattern: re.Pattern[str]
    replace: str


@dataclass(frozen=True, slots=True)
class LaneRule:
    lane: Lane
    quiet_minutes: int | None  # due once main has been quiet this long
    schedule: tuple[Window, ...]  # due once a window opened after the lane's last release
    milestone: bool  # due once the milestone named after the version is done: no open issues, its specs built
    promote: bool  # stable only: promote the newest rc instead of releasing main's head
    marker: str  # rc only: a, b, or rc
    github_release: bool
    dispatch: tuple[str, ...]  # workflows started with -f tag=v<version>
    # workflows started the same way once each dispatch run succeeded and PyPI serves the
    # version (D-50): what moves the release's references, such as a floating major tag
    after_publish: tuple[str, ...] = ()
    # milestone lanes only: a stable release closes the milestone named after it and moves
    # what's left to the next (spec 068, D-95); false when absent (D-63)
    close_milestone: bool = False


@dataclass(frozen=True, slots=True)
class NoticesConfig:
    """[notices]: the commands the notices on fixed issues carried (spec 021), each taking
    {version}, {tag}, and {name}. Deprecated by D-69 (#921): shipmill posts no notice, so the
    section is validated as before and read by nothing (D-63), and doctor warns"""

    pin: str | None = None  # the pre-release notice's command
    install: str | None = None  # the stable notice's command

    PLACEHOLDERS = frozenset({"version", "tag", "name"})

    @classmethod
    def parse(cls, t: Table) -> NoticesConfig:
        t.allow("pin", "install")
        found: dict[str, str] = {}
        for key in ("pin", "install"):
            if key not in t.raw:
                continue
            value = t.string(key)
            if not value.strip():
                raise ReleaseError(f"{t.where}: {key} must not be empty")
            if bad := sorted(set(_PLACEHOLDER.findall(value)) - cls.PLACEHOLDERS):
                raise ReleaseError(f"{t.where}: {key} takes {{version}}, {{tag}}, and {{name}}; got {bad}")
            found[key] = value
        return cls(found.get("pin"), found.get("install"))


_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


@dataclass(frozen=True, slots=True)
class HooksConfig:
    """[hooks]: the switches of the plugin's delivery hooks (spec 026, D-36); validated here,
    read by hooks/delivery.py with tomllib, since the plugin can't import shipmill"""

    default_branch: bool = True  # default-branch-push: refuse a push to the default branch
    private: tuple[str, ...] = ()  # private-paths: globs, relative to the repo root, whose files never leave it
    uv_run: tuple[str, ...] = ()  # uv-run: programs a gate session's uv run may start besides the built-in (D-82)

    @classmethod
    def parse(cls, t: Table) -> HooksConfig:
        t.allow("default_branch", "private", "uv_run")
        return cls(
            t.boolean("default_branch", default=True), t.strings("private", default=()), t.strings("uv_run", default=())
        )


@dataclass(frozen=True, slots=True)
class Policy:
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
    roadmap: RoadmapConfig | None = None  # the deprecated [roadmap] section (D-32): validated, read by nothing
    notices: NoticesConfig | None = None  # the deprecated [notices] section (D-69): validated, read by nothing
    hooks: HooksConfig = HooksConfig()  # [hooks]: validated here, read by the plugin's hook (spec 026)
    downstream: DownstreamConfig | None = None  # [downstream]: the repos tested on a pull request (spec 032)
    product: ProductConfig | None = None  # [product]: the product's home or components (spec 038, D-47)
    decisions: DecisionPolicy = DecisionPolicy()  # [decisions]: each zone's level, or its default (spec 030, D-48)
    land_window: LandWindow | None = None  # [land.window]: the hours held pull requests merge in (spec 056)
    trends: TrendsConfig | None = None  # [trends]: the series trends.py compares (spec 078); off without it
    # the catalogued keys the config sets, [agents]'s included, each dropped on load (spec 052, D-64)
    refused: tuple[catalogue.Refusal, ...] = ()

    def lane_off(self, lane: Lane) -> catalogue.Refusal | None:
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
            raise ReleaseError(releases_off("[changelog]"))
        return self.changelog_config

    @property
    def _bump(self) -> BumpConfig:
        if self.bump_config is None:
            raise ReleaseError(releases_off("[bump]"))
        return self.bump_config

    @property
    def version_files(self) -> VersionFiles:
        if self.version_files_config is None:
            raise ReleaseError(releases_off("version_files"))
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
    def load(cls, path: Path, platform: str = sys.platform) -> Policy:
        if not path.is_file():
            raise ReleaseError(f"no release policy at {path}")
        policy = cls.parse(read(path), path.name, platform)
        catalogue.report(policy.refused)  # once per command, on stderr (S-052-5)
        return policy

    @classmethod
    def parse(cls, raw: Mapping[str, Any], where: str, platform: str = sys.platform) -> Policy:
        """platform is the host's, which [agents.sandbox] local_ports and tunnels depend on (S-087-26)"""
        requires.check(raw)  # first: a config newer than this CLI says so, not "unknown keys" (spec 031)
        top = Table(raw, where)
        top.allow(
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
            "lanes",
            "version_lines",
            "environments",
            "autonomy",
            "agents",
            "operate",
            "roadmap",
            "notices",
            "hooks",
            "downstream",
            "product",
            "decisions",
            "land",
            "trends",
        )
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
        lanes: dict[Lane, LaneRule] = {}
        refusals: list[catalogue.Refusal] = []
        if needed or "lanes" in raw:
            lanes_table = top.table("lanes")
            lanes_table.allow(*Lane)
            for k in lanes_table.raw:
                # a refused key, whatever its value, is dropped and its refusal kept (S-052-2)
                lane_table, found = catalogue.drop(lanes_table.table(k), f"[lanes.{k}]")
                refusals += found
                lanes[Lane(k)] = _lane(Lane(k), lane_table)
            if not lanes:
                raise ReleaseError(f"{where}: [lanes] enables no lane")
        if Lane.STABLE in lanes and lanes[Lane.STABLE].promote and Lane.RC not in lanes:
            raise ReleaseError(f"{where}: lanes.stable promotes from rc, but lanes.rc is not enabled")
        declared = environments.parse(top.table("environments", optional=True), lanes)
        operate = OperateConfig.parse(top.table("operate", optional=True))
        autonomy_table = top.table("autonomy", optional=True)
        autonomy = AutonomyPolicy.parse(autonomy_table)
        autonomy.require_environments(declared.keys(), autonomy_table.where)
        agents = AgentsConfig.parse(top.table("agents"), platform) if "agents" in raw else None
        if agents is not None:  # spec 040's legacy reading; a config without [agents] has no prompt
            agents = agents.with_autonomy(autonomy)
            autonomy = agents.autonomy
        product = ProductConfig.read(top, None if agents is None else agents.app_id)
        if product is not None and agents is not None:
            product.refuse_outcomes(agents.outcomes)  # S-101-2: the limit is set in the home
            product.refuse_projects(agents.projects)  # S-106-28: so is the projects limit
        roadmap = RoadmapConfig.parse(top.table("roadmap")) if "roadmap" in raw else None
        notices = NoticesConfig.parse(top.table("notices")) if "notices" in raw else None
        hooks = HooksConfig.parse(top.table("hooks", optional=True))
        downstream = DownstreamConfig.parse(top.table("downstream")) if "downstream" in raw else None
        decisions = DecisionPolicy.parse(top.table("decisions", optional=True))
        window = land_window.read(top)
        return cls(
            name=top.string("name"),
            mode=mode,
            branch=branch_name(top.string("branch", default="main"), where),
            version_files_config=version_files,
            changelog_config=changelog,
            bump_config=bump,
            lanes=lanes,
            blocker_label=gates.string("blocker_label", default=label_registry.BLOCKER) or None,
            blocker_lanes=frozenset(gates.enums("blocker_lanes", Lane, default=(Lane.RC, Lane.STABLE))),
            freezes=tuple(Freeze.parse(f) for f in gates.strings("freeze", default=())),
            freeze_lanes=frozenset(gates.enums("freeze_lanes", Lane, default=(Lane.DEV, Lane.RC, Lane.STABLE))),
            veto_lanes=_veto_lanes(gates),
            version_lines=tuple(_version_line(i, t) for i, t in enumerate(top.tables("version_lines"))),
            after_stamp=tuple(_command(c, where) for c in top.strings("after_stamp", default=())),
            tag_message=publish.string("tag_message", default="{name} {version}"),
            release_title=publish.string("release_title", default="{name} {version}"),
            bot_name=bot.string("name", default="github-actions[bot]"),
            bot_email=bot.string("email", default="41898282+github-actions[bot]@users.noreply.github.com"),
            environments=declared,
            autonomy=autonomy,
            agents=agents,
            operate=operate,
            roadmap=roadmap,
            notices=notices,
            hooks=hooks,
            downstream=downstream,
            product=product,
            decisions=decisions,
            land_window=window,
            trends=TrendsConfig.parse(top.table("trends")) if "trends" in raw else None,
            refused=(*refusals, *(agents.refused if agents is not None else ())),
        )

    def rule(self, lane: Lane) -> LaneRule:
        if not self.lanes:  # only under mode = "off" without [lanes]
            raise ReleaseError(releases_off("[lanes]"))
        if lane not in self.lanes:
            raise ReleaseError(f"lane {lane} is not enabled in the policy's [lanes]")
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


def _veto_lanes(gates: Table) -> frozenset[Lane]:
    """[gates] veto_lanes, empty by default (D-63); hotfix is refused, since a hotfix is
    started by hand, which never waits (S-059-1)"""
    lanes = frozenset(gates.enums("veto_lanes", Lane, default=()))
    if Lane.HOTFIX in lanes:
        raise ReleaseError(
            f"{gates.where}: veto_lanes can't hold hotfix: a hotfix is started by hand, which never waits"
        )
    return lanes


def _lane(lane: Lane, t: Table) -> LaneRule:
    triggers = ("quiet_minutes", "schedule", "milestone")
    extra = {Lane.RC: ("marker",), Lane.STABLE: ("promote_from",)}.get(lane, ())
    if lane is Lane.HOTFIX:
        t.allow("github_release", "dispatch", "after_publish")  # a hotfix is cut by hand only
    else:
        t.allow(*triggers, *extra, "close_milestone", "github_release", "dispatch", "after_publish")
    milestone = t.boolean("milestone", default=False)
    close_milestone = t.boolean("close_milestone", default=False)
    if close_milestone and not milestone:
        raise ReleaseError(f"{t.where}: close_milestone = true needs milestone = true on the lane")
    quiet = t.integer("quiet_minutes", default=None, low=0, high=_MAX_QUIET)
    promote_from = t.string("promote_from", default="") if lane is Lane.STABLE else ""
    if promote_from not in ("", "rc"):
        raise ReleaseError(f"{t.where}: promote_from is 'rc' or absent, got {promote_from!r}")
    marker = t.string("marker", default="rc")
    if marker not in ("a", "b", "rc"):
        raise ReleaseError(f"{t.where}: marker is a, b, or rc, got {marker!r}")
    dispatch = t.strings("dispatch", default=())
    after_publish = t.strings("after_publish", default=())
    for key, workflows in (("dispatch", dispatch), ("after_publish", after_publish)):
        for workflow in workflows:
            if "/" in workflow or not workflow.endswith((".yml", ".yaml")):
                raise ReleaseError(f"{t.where}: {key} names a file in .github/workflows, got {workflow!r}")
    if len(set(after_publish)) != len(after_publish):
        raise ReleaseError(f"{t.where}: after_publish names a workflow twice: {list(after_publish)}")
    if after_publish and not dispatch:
        raise ReleaseError(f"{t.where}: after_publish waits on the lane's dispatch runs, and dispatch is empty")
    if both := sorted(set(dispatch) & set(after_publish)):
        raise ReleaseError(f"{t.where}: {both} in both dispatch and after_publish; a workflow runs once")
    return LaneRule(
        lane=lane,
        quiet_minutes=quiet,
        schedule=tuple(Window.parse(w) for w in t.strings("schedule", default=())),
        milestone=milestone,
        promote=bool(promote_from),
        marker=marker,
        github_release=t.boolean("github_release", default=False),
        dispatch=dispatch,
        after_publish=after_publish,
        close_milestone=close_milestone,
    )


def _fragments(t: Table) -> str:
    """[changelog] fragments: a folder relative to the repo root, as git names it"""
    text = t.string("fragments")
    path = PurePosixPath(text)
    if not text or text == "." or path.is_absolute() or ".." in path.parts or path.as_posix() != text:
        raise ReleaseError(
            f"{t.where}: fragments is a folder relative to the repo root, such as 'changelog.d'; got {text!r}"
        )
    return text


def _version_line(i: int, t: Table) -> VersionLine:
    t.allow("file", "pattern", "replace")
    try:
        pattern = re.compile(t.string("pattern"), re.MULTILINE)
    except re.error as exc:
        raise ReleaseError(f"{t.where}.pattern: {exc}") from None
    return VersionLine(t.string("file"), pattern, t.string("replace"))


def _command(text: str, where: str) -> tuple[str, ...]:
    argv = tuple(shlex.split(text))
    if not argv:
        raise ReleaseError(f"{where}: after_stamp holds an empty command")
    return argv
