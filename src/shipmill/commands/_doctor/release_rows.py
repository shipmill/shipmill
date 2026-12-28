"""The rows of a release: its workflow and schedule, the changelog, the version and its tags, and the config's
pending upgrades"""

import datetime as dt
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill.commands._doctor.decision_rows import BREAKING
from shipmill.commands._doctor.reads import Hub
from shipmill.commands._doctor.row import Row, Status, judged
from shipmill.commands._doctor.texts import BOT_WORKFLOWS, LOCAL_USES, calls, job_grants, takes_input, uncommented
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.label_registry import UPGRADE as UPGRADE_LABEL
from shipmill.domain.release.caller import CALLER, land_environment
from shipmill.domain.release.changelog import Changelog
from shipmill.domain.release.fragments import Fragment, entries
from shipmill.domain.release.land_job import LOCAL_LAND, calls_local_land
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_file import WORKFLOWS_DIR
from shipmill.policy import ticks
from shipmill.policy.autonomy import Autonomy
from shipmill.policy.release import BumpFrom, VersionFiles
from shipmill.policy.requires import running
from shipmill.policy.settings import Settings
from shipmill.policy.table import Unparsed
from shipmill.policy.table import raw as raw_table
from shipmill.policy.upgrade_catalogue import pending
from shipmill.policy.upgrade_issue import offers
from shipmill.policy.workflows_major import Workflows, WorkflowsMajor

RELEASES_OFF = 'releases off (mode = "off")'  # a check's note on what an agents-only repo needs no more (#852, #856)


def schedule_row(settings: Settings, caller: str, today: dt.date, cli: str) -> Row:
    """Spec 015: a WARN naming each cron the policy's triggers need that the caller lacks,
    with the fix; an extra tick costs minutes, not releases, so it is never warned about (D-9)"""
    needs = ticks.needed(settings, today)
    lacks = ticks.missing(needs, ticks.crons(caller))
    if lacks:
        listed = ", ".join(f'"{line}"' for line in lacks)
        # the rewrite keeps the land job's opt-in, which it would otherwise drop (spec 054)
        opt_in = "" if land_environment(caller) is None else " --land-as-app"
        detail = (
            f"{CALLER} lacks the cron{'' if len(lacks) == 1 else 's'} {listed} the policy's triggers need,"
            " so a due lane waits for the next push:"
            f" rewrite it with `{cli} init --caller --force{opt_in}`"
        )
        return Row(Status.WARN, "schedule", detail)
    if needs.hourly:
        return Row(Status.PASS, "schedule", f"{CALLER} has the hourly tick the policy's triggers need")
    if needs.windows:
        return Row(Status.PASS, "schedule", f"{CALLER} has a cron for each window time: {', '.join(needs.lines())}")
    return Row(Status.PASS, "schedule", "the policy needs no scheduled tick: a push or a person starts each run")


def land_grant_row(settings: Settings, upgrades: int, caller: Path) -> Row | None:
    """One WARN naming every reason the caller's land job needs `issues: write` and lacks it
    (D-9): closing a proposal issue, under release = "propose" or for a breaking stable
    candidate (spec 029), proposing the upgrades pending under propose or act (spec 014), and
    closing the milestone of a lane that sets close_milestone (spec 068)"""
    # None, no land job at all, is the workflow check's failure, not this one's
    if not caller.is_file():
        return None
    text = caller.read_text("utf-8")
    grants = job_grants(text, "land.yml", "issues")
    if grants is None:  # S-121-10: the job calling the local land job
        grants = job_grants(text, LOCAL_LAND.name, "issues")
    if grants is not False:
        return None
    reasons = []
    if settings.autonomy.release is Autonomy.PROPOSE:
        reasons.append("release autonomy is propose, so a release closes its lane's proposal issue")
    elif settings.can_break:
        reasons.append(f"{BREAKING}, so a release closes its lane's proposal issue")
    if closing := [str(rule.lane) for rule in settings.lanes.values() if rule.close_milestone]:
        lanes = ", ".join(f"lanes.{lane}" for lane in closing)
        verb = "sets" if len(closing) == 1 else "set"
        reasons.append(f"{lanes} {verb} close_milestone, so a release closes its milestone and moves what's left")
    if upgrades:
        reasons.append(f"upgrade autonomy is {settings.autonomy.upgrade} and {upgrades} upgrade(s) pending")
    if not reasons:
        return None
    job = f"the land job in {CALLER}" + (", whose grant proposes them," if upgrades else "")
    return Row(Status.WARN, "permissions", f"{'; '.join(reasons)}, but {job} grants no `issues: write`: add it")


def upgrade_rows(
    settings: Settings, raw: Mapping[str, Any], hub: Hub | None, repo: str | None, workflows: Workflows, cli: str
) -> tuple[list[Row], int]:
    """Spec 014: each pending upgrade with its fix, the open issue's link or the --apply
    command, as a PASS: an upgrade is an offer, never a failure; a WARN when the issues can't
    be read. With the count of pending upgrades land.yml's upgrade job proposes, under
    `upgrade` propose or act, whose grant land_grant_row checks"""
    major = WorkflowsMajor.of(running(), workflows)
    if not pending(raw) and (major is None or not major.pending):
        return [], 0
    if hub is None:
        return [Row(Status.WARN, "upgrades", f"can't read the {UPGRADE_LABEL} issues: gh isn't installed")], 0
    try:
        found = offers(raw, hub.labelled_issues(UPGRADE_LABEL), major)
    except ShipmillError as exc:
        return [Row(Status.WARN, "upgrades", f"can't read the {UPGRADE_LABEL} issues: {exc}")], 0
    rows = []
    for offer in found:
        upgrade = offer.upgrade
        if offer.issue is None:
            fix = f"{cli} upgrade --apply {upgrade.id}"
        else:
            fix = f"https://github.com/{repo}/issues/{offer.issue}" if repo else f"#{offer.issue}"
        detail = f"{upgrade.id} pending (shipmill {upgrade.version}): {upgrade.changes}; fix: {fix}"
        rows.append(Row(Status.PASS, "upgrade", detail))
    return rows, 0 if settings.autonomy.upgrade is Autonomy.OBSERVE else len(found)


def tag_rows(settings: Settings, stable: Sequence[Version]) -> list[Row]:
    """The latest stable tag, and the one a bump read from paths needs"""
    rows = [
        judged(
            bool(stable),
            "tags",
            f"latest stable {max(stable).tag}" if stable else "no stable vX.Y.Z tag yet",
            warn=True,
        )
    ]
    if settings.bump_config is not None and settings.bump_from is BumpFrom.PATHS and not stable:
        rows.append(Row(Status.FAIL, "bump", "bump from = 'paths' diffs against the last stable tag; tag one first"))
    return rows


def changelog_rows(root: Path, settings: Settings, fragments: Callable[[], Sequence[Fragment]]) -> list[Row]:
    """The pending entries, and each fragment a released section already holds. D-9: releases off may leave out
    the tables only a release reads (#856)"""
    if settings.changelog_config is None:
        return [Row(Status.PASS, "changelog", f"{RELEASES_OFF}: no [changelog]")]
    if settings.fragments is not None and not (root / settings.fragments).is_dir():
        # S-013-2: a config naming a folder that isn't there is broken, not a row to report
        raise ShipmillError(f"[changelog] fragments names {settings.fragments}, which is not a folder in {root}")
    path = root / settings.changelog
    if not path.is_file():
        return [Row(Status.FAIL, "changelog", f"no {settings.changelog}")]
    rows = []
    try:
        changelog = Changelog(path.read_text(encoding="utf-8"), settings.style)
        pieces = fragments()
        waiting = changelog.pending(entries(pieces))
        unknown = (
            sorted({str(e.heading) for e in waiting if e.heading not in settings.bump_headings})
            if settings.bump_config is not None and settings.bump_from is BumpFrom.HEADINGS
            else []
        )
        held = (
            ""
            if settings.fragments is None
            else f" (Unreleased and {len(pieces)} fragment{'' if len(pieces) == 1 else 's'} in {settings.fragments})"
        )
        missing = f"; headings missing from [bump]: {unknown}" if unknown else ""
        rows.append(judged(not unknown, "changelog", f"{len(waiting)} pending entries{held}{missing}"))
        released = changelog.released()
        for fragment in pieces:
            if all(e in released for e in fragment.entries):
                detail = f"{fragment.path}: a released section holds every entry; delete it: git rm {fragment.path}"
                rows.append(Row(Status.WARN, "fragments", detail))
    except ShipmillError as exc:
        rows.append(Row(Status.FAIL, "changelog", str(exc)))
    return rows


def version_rows(
    root: Path,
    settings: Settings,
    tagged: Sequence[Version],
    stable: Sequence[Version],
    declared: Callable[[str], Version],
) -> list[Row]:
    """The version pyproject.toml declares against the tags, its sources a release can't take, and each of the
    config's version lines"""
    rows = []
    pyproject = root / "pyproject.toml"
    if settings.version_files_config is None:
        rows.append(Row(Status.PASS, "version", f"{RELEASES_OFF}: no version_files"))
    elif settings.version_files is VersionFiles.PYPROJECT:
        try:
            version = declared(pyproject.read_text(encoding="utf-8"))
        except (ShipmillError, OSError) as exc:
            rows.append(Row(Status.FAIL, "version", str(exc)))
        else:
            newest = {max(tagged), max(stable)} if stable else set()
            named = ", ".join(sorted(v.tag for v in newest)) or "none"
            detail = f"pyproject.toml declares {version}; tags: {named}"
            rows.append(judged(not newest or version in newest, "version", detail, warn=True))
    if pyproject.is_file():
        try:
            local = local_sources(raw_table(pyproject.read_text(encoding="utf-8"), pyproject.name))
        except Unparsed as exc:
            rows.append(Row(Status.FAIL, "sources", str(exc)))
        else:
            where = "[tool.uv.sources] points at a local checkout, which CI and users don't have"
            detail = f"{where}: {', '.join(local)}" if local else "no path or editable [tool.uv.sources]"
            rows.append(judged(not local, "sources", detail))
    for line in settings.version_lines:
        target = root / line.file
        hits = len(line.pattern.findall(target.read_text(encoding="utf-8"))) if target.is_file() else 0
        rows.append(judged(hits == 1, "version_lines", f"{line.file}: {line.pattern.pattern!r} matches {hits} time(s)"))
    return rows


def local_sources(pyproject: Mapping[str, Any]) -> list[str]:
    """The [tool.uv.sources] packages taken from a local path, editable or not"""
    sources = pyproject.get("tool", {}).get("uv", {}).get("sources", {})
    local = []
    for name, source in sources.items():
        # a package may list several sources, one per marker
        given = source if isinstance(source, list) else [source]
        if any(isinstance(e, dict) and ("path" in e or e.get("editable")) for e in given):
            local.append(name)
    return sorted(local)


def workflow_rows(root: Path, settings: Settings, text: str, today: dt.date, cli: str) -> list[Row]:
    """The release workflow's own rows: the jobs it calls, its schedule, and the CI it runs before a release"""
    # S-121-10: the local land job, .github/workflows/shipmill-land.yml, is a land job too
    copied = calls_local_land(uncommented(text))
    land_name = f"{LOCAL_LAND.name}, the local land job" if copied else "land.yml"
    ready = calls(text, "prepare.yml") and (copied or calls(text, "land.yml"))
    rows = [
        judged(ready, "workflow", f"{CALLER} calls prepare.yml and {land_name}"),
        schedule_row(settings, text, today, cli),
    ]
    for m in LOCAL_USES.finditer(text):
        if m["file"] in BOT_WORKFLOWS or m["file"] == LOCAL_LAND.name:  # shipmill's own, or its local copy
            continue
        ci = root / WORKFLOWS_DIR / m["file"]
        ok = ci.is_file() and takes_input(ci.read_text(encoding="utf-8"), "workflow_call", "ref")
        rows.append(judged(ok, "ci", f"{m['file']} runs on workflow_call with a 'ref' input to check out"))
    return rows


def started_rows(root: Path, settings: Settings) -> list[Row]:
    """The workflows a lane starts with its tag"""
    rows = []
    for rule in settings.lanes.values():
        for key, workflows in (("dispatch", rule.dispatch), ("after_publish", rule.after_publish)):
            for workflow in workflows:
                target = root / WORKFLOWS_DIR / workflow
                ok = target.is_file() and takes_input(target.read_text(encoding="utf-8"), "workflow_dispatch", "tag")
                rows.append(judged(ok, key, f"{workflow} ({rule.lane}) runs on workflow_dispatch with a 'tag' input"))
    return rows
