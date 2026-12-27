"""The zones code detects in a change (spec 030), by the levels, Protected areas and decisions log of its
base. A change given as paths is judged by its paths alone; a pull request's by its files and their
patches too:

- direction: docs/product.md, or a path under docs/product/
- security: a path under .github/ other than the config, and what `config_zones` reads of the config
- decision-policy: `config_zones`
- protected: a path a REVIEW.md Protected areas glob on the base covers
- area-record (spec 083): a path whose area a failed release raised; the record is read only when the
  base sets area-record above act or has [decisions.earned], and a read that fails stops it
- scope and accepted-spec: `spec_approval`
- contract-change: an added line under a heading [bump] major lists, in the changelog or a fragment
- deploy-step: `deploy_step`; given as paths, each deploy workflow at the base

A path that puts direction, security, or protected in takes the level of the strictest of that zone's
parts ([decisions.paths.<zone>], spec 057) whose glob matches it, else the zone's level; the zone's level
is the strictest among its paths'. A part never adds a zone"""

from collections.abc import Iterable, Sequence
from dataclasses import replace

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.change_text import patch_lines
from shipmill.domain.gate.pull_change import FileChange, PullChange, RepoPath
from shipmill.domain.release.area_record import area_of
from shipmill.domain.release.workflow_file import has_environment, is_workflow
from shipmill.ops import area_record
from shipmill.ops.change_zones import Classification, Found, Pulls
from shipmill.ops.config_zones import CONFIG, config_zones
from shipmill.ops.deploy_step import NamedRuns, deploy_step
from shipmill.ops.spec_approval import SpecWork, approval, is_spec, maintainers_of, spec_hold, spec_work
from shipmill.policy.change_base import ChangeBase
from shipmill.policy.decide import Zone
from shipmill.policy.settings import Settings

DIRECTION = "docs/product.md"
DIRECTION_DIR = "docs/product/"
GITHUB_DIR = ".github/"
FRAGMENTS_README = "README.md"


def with_record(base: ChangeBase, tree: area_record.Tree, reads: area_record.RecordReads) -> ChangeBase:
    """The base with the areas the production record raises, read only when its `record_reason` holds; a
    read that fails stops it, naming what couldn't be read (S-083-6)"""
    why = base.record_reason()
    if why is None:
        return base
    settings = base.settings
    try:
        record = area_record.read(tree, reads, settings.operate.incident_label, settings.decisions.clean_releases)
    except ShipmillError as exc:
        raise ShipmillError(
            f"the production record can't be read, and {why}, so the change can't be classified: {exc}"
        ) from None
    return replace(base, raised={a.area: a for a in record.raised()})


def _by_path(found: Found, path: str) -> None:
    """The rules a path alone decides; the config's own path is its caller's to judge"""
    if path == DIRECTION or path.startswith(DIRECTION_DIR):
        reason = f"{path} edits the product's direction, which only the maintainer changes (D-34)"
        found.add(Zone.DIRECTION, reason, path)
    if path.startswith(GITHUB_DIR) and path != CONFIG:
        found.add(Zone.SECURITY, f"{path} is under {GITHUB_DIR}", path)
    for area in found.base.covering(path):
        found.add(Zone.PROTECTED, f"{path} matches `{area.glob}` ({area.file}): {area.why}", path)
    raised = found.base.raised.get(area_of(path))
    if raised is not None:  # S-083-7
        reason = (
            f"{raised.area} is raised: {raised.tag.tag} failed in {raised.env} (#{raised.incident}),"
            f" {len(raised.clean)} of {raised.needed} clean releases since"
        )
        found.add(Zone.AREA_RECORD, reason, path)


def classify_paths(base: ChangeBase, paths: Iterable[RepoPath]) -> Classification:
    """The zones the paths alone show: no changelog or status-line rule. The config's path
    can't tell which table changed, so it counts as both decision-policy and security"""
    found = Found(base)
    listed = list(dict.fromkeys(str(p) for p in paths))
    for path in listed:
        _by_path(found, path)
        text = base.workflows.get(path)
        if is_workflow(path) and (base.environment_workflow(path) or (text is not None and has_environment(text))):
            found.add(Zone.DEPLOY_STEP, f"{path} is a deploy workflow, and paths alone show no run", path)
        if path == CONFIG:
            found.add(Zone.DECISION_POLICY, f"{CONFIG} changes, and paths alone can't tell whether [decisions] did")
            found.add(Zone.SECURITY, f"{CONFIG} changes, and paths alone can't tell which of its tables did", CONFIG)
    return found.result(listed)


def classify_change(base: ChangeBase, pulls: Pulls, change: PullChange) -> Classification:
    """The zones the files and patches of a pull request's change, already read, show"""
    number = change.number
    found = Found(base)
    listed = list(dict.fromkeys(p for f in change.files for p in f.paths))
    runs = NamedRuns(pulls, change)
    work: SpecWork | None = None  # read once, for the first spec that waits for approval
    for file in change.files:
        for path in file.paths:
            _by_path(found, path)
        if CONFIG in file.paths:
            config_zones(found, pulls, change, file)
        if file.status == "removed":
            continue
        if is_workflow(file.path):
            deploy_step(found, pulls, change, file, runs)
        held = spec_hold(pulls, change, file) if is_spec(file.path) else None
        if held is not None:
            work = spec_work(pulls, change, maintainers_of(base)) if work is None else work
            approval(found, held, work)
        if _changelog(base.settings, file.path):
            head = pulls.text_at(change.head, file.path)
            for line, heading in _major_entries(base.settings, file, head, number):
                reason = f"{file.path}:{line} adds an entry under ### {heading}, a [bump] major heading"
                found.add(Zone.CONTRACT_CHANGE, reason)
    return found.result(listed)


def _changelog(settings: Settings, path: str) -> bool:
    """The changelog, or a changelog fragment (spec 013); none without [changelog] (#856)"""
    if settings.changelog_config is None:
        return False
    if path == settings.changelog:
        return True
    if settings.fragments is None:
        return False
    folder = settings.fragments.strip("/") + "/"
    name = path[len(folder) :]
    return path.startswith(folder) and name.endswith(".md") and "/" not in name and name != FRAGMENTS_README


def _major_entries(settings: Settings, file: FileChange, head: str, number: int) -> list[tuple[int, str]]:
    """Each added line, with its heading, that sits under a ### heading [bump] major lists"""
    majors = settings.major_headings
    if not majors:
        return []
    lines = head.splitlines()
    found = []
    if file.patch is None:
        raise ShipmillError(f"GitHub gives no diff for {file.path} in #{number}, so it can't be classified")
    for at, text in patch_lines(file.patch).added:
        if not text.strip() or text.startswith("#"):
            continue
        heading = _heading(lines, at)
        if heading in majors:
            found.append((at, heading))
    return found


def _heading(lines: Sequence[str], at: int) -> str | None:
    """The ### heading above line at (1-based), within its ## section; None outside one"""
    for line in reversed(lines[: at - 1]):
        if line.startswith("### "):
            return line[4:].strip()
        if line.startswith("#"):
            return None
    return None
