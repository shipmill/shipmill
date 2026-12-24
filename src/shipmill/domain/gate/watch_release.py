"""Spec 169 slice 19 (S-169-30): the watch's rows of what the release code answers: a plan that
failed, PyPI's wait for the pinned shipmill, `shipmill milestones`' rows, and the order of two release
tags with the latest one, the marketplace's. Lifted from `state/watch.py`, which imports each name back
and runs the commands.
"""

import json
import shlex
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.grammar import RELEASE_REF, RELEASE_TAG

SHIPMILL_REPO = "shipmill/shipmill"  # where shipmill releases
PLUGIN = "shipmill@shipmill"  # the Claude Code plugin, in its marketplace
# The latest release is the marketplace's: the ref its shipmill entry names on the default branch
MARKETPLACE_FILE = ".claude-plugin/marketplace.json"
PRE_RANK = {"a": 1, "b": 2, "rc": 3}


def version_key(tag: str) -> tuple[int, int, int, int, int, int] | None:
    """A release tag's order, as shipmill's Version sorts it (PEP 440: X.Y.Z.devN < X.Y.ZaN <
    X.Y.ZbN < X.Y.ZrcN < X.Y.Z); None when the tag names no release"""
    found = RELEASE_TAG.fullmatch(tag)
    if found is None:
        return None
    major, minor, patch, pre, pre_n, dev = found.groups()
    if pre is None:
        phase, n = (0, 0) if dev is not None else (4, 0)
    else:
        phase, n = PRE_RANK[pre], int(pre_n)
    return int(major), int(minor), int(patch), phase, n, int(dev) if dev is not None else 2**62


def marketplace_release(text: str) -> str:
    """The latest release's tag: the ref of the marketplace entry named shipmill, from the text
    of shipmill/shipmill's .claude-plugin/marketplace.json. An entry whose source isn't a
    github object with a ref vX.Y.Z is refused, naming the file and the entry (S-031-2)"""
    where = f"{SHIPMILL_REPO}:{MARKETPLACE_FILE}"
    name = PLUGIN.partition("@")[0]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"{where} is not JSON: {exc}") from None
    plugins = data.get("plugins") if isinstance(data, dict) else None
    if not isinstance(plugins, list):
        raise WatchRefused(f"{where} has no plugins list")
    found = [p for p in plugins if isinstance(p, dict) and p.get("name") == name]
    if len(found) != 1:
        raise WatchRefused(f"{where} lists the plugin {name!r} {len(found)} times, want exactly 1")
    source = found[0].get("source")
    ref = source.get("ref") if isinstance(source, dict) and source.get("source") == "github" else None
    if not isinstance(ref, str) or not RELEASE_REF.match(ref):
        raise WatchRefused(
            f"{where}: the plugins entry {name!r} has source {json.dumps(source)},"
            ' not {"source": "github", "repo": ..., "ref": "vX.Y.Z"}'
        )
    return ref


class PlanFailed(Exception):
    """`shipmill plan` itself refused the default branch: its last stderr line, its `shipmill: `
    error"""


def plan_failed_row(failed: PlanFailed, workflow: str, repo_dir: Path, branch: str, cli: Sequence[str]) -> WatchRow:
    """The plan's failure as the bot's row: its error line, and the same plan run in the
    checkout, which shows the error once the checkout is at origin's default branch; cli is the
    shipmill it ran"""
    checkout = shlex.quote(str(repo_dir))
    plan = f"{shlex.join(cli)} --repo {checkout} plan --event schedule --dry-run"
    return made("BOT_PLAN_FAILED", workflow, f"shipmill plan failed: {failed}", f"on an up-to-date {branch}: {plan}")


def pypi_wait_row(version: str, what: str) -> WatchRow:
    """PYPI_WAIT: the reads the pinned CLI owed this pass, in place of their rows (#597). Report
    only, never an agent's: the next pass reads them once PyPI serves the release. The fix is
    doctor's and status's for a version PyPI doesn't serve, the release's publish.yml run"""
    tag = f"v{version}"
    fix = (
        f"check the publish.yml run for {tag}: gh run list --repo {SHIPMILL_REPO} --workflow publish.yml;"
        f" if none passed, publish it: gh workflow run publish.yml --repo {SHIPMILL_REPO} -f tag={tag}"
    )
    return made("PYPI_WAIT", f"shipmill=={version}", f"waits for PyPI; not read: {what}", fix)


def merged_waits(rows: list[WatchRow]) -> list[WatchRow]:
    """The rows with one PYPI_WAIT row per version, where its first stood, naming every read"""
    waits: dict[str, list[str]] = {}
    for row in rows:
        if row.state == "PYPI_WAIT":
            waits.setdefault(row.subject, []).append(row.detail.partition("; not read: ")[2])
    merged = []
    for row in rows:
        if row.state != "PYPI_WAIT":
            merged.append(row)
        elif row.subject in waits:
            merged.append(pypi_wait_row(row.subject.partition("==")[2], ", ".join(waits.pop(row.subject))))
    return merged


MILESTONE_STATES = ("MILESTONE_WAITING", "MILESTONE_OVERTAKEN", "MILESTONE_RELEASED", "MILESTONE_MISSING")


def milestone_rows(text: str) -> tuple[list[WatchRow], str | None]:
    """`shipmill milestones --json`'s rows (#475, spec 022): MILESTONE_WAITING, report only,
    and MILESTONE_OVERTAKEN, an action whose fix is the rename; spec 068's MILESTONE_RELEASED,
    an action whose fix is the close, and MILESTONE_MISSING, reported with the create, the
    maintainer's (D-32). Anything else it prints stops
    the watch (exit 2); a read the planner failed is the second value, a warning, with no row,
    since the release's own plan reports its errors as BOT_PLAN_FAILED"""
    try:
        report = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"shipmill milestones --json printed no JSON: {exc}") from None
    if not isinstance(report, dict) or not {"milestones", "error"} <= set(report):
        raise WatchRefused(f"shipmill milestones --json printed {text[:200]!r}, not milestones and an error")
    found, error = report["milestones"], report["error"]
    if not isinstance(found, list) or not (error is None or isinstance(error, str) and error):
        raise WatchRefused(f"shipmill milestones --json printed {text[:200]!r}, not milestones and an error")
    if error is not None and found:
        raise WatchRefused(f"shipmill milestones --json printed rows and an error: {text[:200]!r}")
    rows = []
    for item in found:
        if not isinstance(item, dict) or not milestone_item(item):
            raise WatchRefused(f"shipmill milestones --json printed a malformed row: {item!r}")
        rows.append(made(item["state"], item["milestone"], item["detail"], item["fix"]))
    warning = None if error is None else f"shipmill milestones: not read: {' '.join(error.split())}"
    return rows, warning


def milestone_item(item: dict[str, Any]) -> bool:
    """A well-formed row: a waiting one names no number, version, or fix; an overtaken one its
    milestone's number, the version next, and the rename; a released one its number and the
    close, no version; a missing one no number, and the version next, its subject, and the
    create"""
    texts = all(isinstance(item.get(k), str) and item[k] for k in ("milestone", "detail"))
    state = item.get("state")
    if not texts or state not in MILESTONE_STATES:
        return False
    if state == "MILESTONE_WAITING":
        return all(item.get(k) is None for k in ("number", "next", "fix"))
    number = item.get("number")
    numbered = isinstance(number, int) and not isinstance(number, bool) and number > 0
    fixed = isinstance(item.get("fix"), str) and bool(item["fix"])
    following = isinstance(item.get("next"), str) and bool(item["next"])
    if state == "MILESTONE_RELEASED":
        return numbered and fixed and item.get("next") is None
    if state == "MILESTONE_MISSING":
        return number is None and fixed and following and item["next"] == item["milestone"]
    return numbered and fixed and following
