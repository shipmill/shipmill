"""The release side of .github/shipmill.toml: which lanes a project releases on, what makes
each one due, what holds it, and what a release rewrites and publishes. The section types and
their parsers, lifted from `policy.py` (spec 166 section 6); `settings.py` assembles them"""

import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath

from shipmill.domain import ShipmillError
from shipmill.domain.release.lane import Lane as Lane  # re-exported: most modules name a lane through the policy
from shipmill.domain.release.version import Part, Version
from shipmill.policy.schedule import Window
from shipmill.policy.table import Table

_MAX_QUIET = 300  # a GitHub job runs at most 6 hours; leave room for the rest of the run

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
                        raise ShipmillError(f"{where}: [bump] lists heading {heading!r} twice")
                    headings[heading] = part
            if not headings:
                raise ShipmillError(f"{where}: [bump] from = 'headings' needs major, minor, or patch lists")
        else:
            t.allow("from", "minor_paths")
            minor_paths = t.strings("minor_paths")
            if not minor_paths:
                raise ShipmillError(f"{where}: [bump] from = 'paths' needs a non-empty minor_paths")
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
                raise ShipmillError(f"{t.where}: {key} must not be empty")
            if bad := sorted(set(_PLACEHOLDER.findall(value)) - cls.PLACEHOLDERS):
                raise ShipmillError(f"{t.where}: {key} takes {{version}}, {{tag}}, and {{name}}; got {bad}")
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


def _veto_lanes(gates: Table) -> frozenset[Lane]:
    """[gates] veto_lanes, empty by default (D-63); hotfix is refused, since a hotfix is
    started by hand, which never waits (S-059-1)"""
    lanes = frozenset(gates.enums("veto_lanes", Lane, default=()))
    if Lane.HOTFIX in lanes:
        raise ShipmillError(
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
        raise ShipmillError(f"{t.where}: close_milestone = true needs milestone = true on the lane")
    quiet = t.integer("quiet_minutes", default=None, low=0, high=_MAX_QUIET)
    promote_from = t.string("promote_from", default="") if lane is Lane.STABLE else ""
    if promote_from not in ("", "rc"):
        raise ShipmillError(f"{t.where}: promote_from is 'rc' or absent, got {promote_from!r}")
    marker = t.string("marker", default="rc")
    if marker not in ("a", "b", "rc"):
        raise ShipmillError(f"{t.where}: marker is a, b, or rc, got {marker!r}")
    dispatch = t.strings("dispatch", default=())
    after_publish = t.strings("after_publish", default=())
    for key, workflows in (("dispatch", dispatch), ("after_publish", after_publish)):
        for workflow in workflows:
            if "/" in workflow or not workflow.endswith((".yml", ".yaml")):
                raise ShipmillError(f"{t.where}: {key} names a file in .github/workflows, got {workflow!r}")
    if len(set(after_publish)) != len(after_publish):
        raise ShipmillError(f"{t.where}: after_publish names a workflow twice: {list(after_publish)}")
    if after_publish and not dispatch:
        raise ShipmillError(f"{t.where}: after_publish waits on the lane's dispatch runs, and dispatch is empty")
    if both := sorted(set(dispatch) & set(after_publish)):
        raise ShipmillError(f"{t.where}: {both} in both dispatch and after_publish; a workflow runs once")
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
        raise ShipmillError(
            f"{t.where}: fragments is a folder relative to the repo root, such as 'changelog.d'; got {text!r}"
        )
    return text


def _version_line(i: int, t: Table) -> VersionLine:
    t.allow("file", "pattern", "replace")
    try:
        pattern = re.compile(t.string("pattern"), re.MULTILINE)
    except re.error as exc:
        raise ShipmillError(f"{t.where}.pattern: {exc}") from None
    return VersionLine(t.string("file"), pattern, t.string("replace"))


_SAMPLES = (Version(1, 2, 3), Version(1, 2, 3, "rc", 1, 1))  # a stable version, and one with every part


def _template(t: Table, key: str, name: str) -> str:
    """A [publish] template, formatted here as `land` formats it, since `land` does so only once
    the release commit is pushed (#3345)"""
    text = t.string(key, default="{name} {version}")
    try:
        for version in _SAMPLES:
            text.format(name=name, version=version)
    except LookupError, ValueError, AttributeError, TypeError:
        raise ShipmillError(f"{t.where}: {key} takes {{name}} and {{version}}; got {text!r}") from None
    return text


def _command(text: str, where: str) -> tuple[str, ...]:
    try:
        argv = tuple(shlex.split(text))
    except ValueError as exc:
        raise ShipmillError(
            f"{where}: after_stamp holds a command that doesn't split into words, got {text!r}: {exc}"
        ) from None
    if not argv:
        raise ShipmillError(f"{where}: after_stamp holds an empty command")
    return argv
