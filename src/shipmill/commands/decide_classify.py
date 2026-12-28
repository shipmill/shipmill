"""`shipmill decide classify` (specs 030, 083): the zones code detects for a change, each with its level
and the reason, the strictest level among them and the D-n candidates; and for a pull request the level it
lands at, with the evidence. Everything it is judged by is read at `--ref`, never from the change"""

import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from shipmill import ops, policy
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.decision_log import Candidate
from shipmill.domain.gate.pull_change import RepoPath
from shipmill.forge.branch_rules import GhRules
from shipmill.forge.pull_gh import PullGh
from shipmill.forge.record_gh import RecordGh
from shipmill.forge.repo_gh import RepoGh
from shipmill.host import change_base, checkout, workflow_files
from shipmill.host.git import Git
from shipmill.host.release_tree import ReleaseTree
from shipmill.ops import earned_landing, merge_checks
from shipmill.ops.area_record import RecordReads
from shipmill.ops.change_zones import Classification, Detected, Pulls
from shipmill.ops.classify import classify_change, classify_paths, with_record
from shipmill.ops.earned_landing import Evidence, Lowered
from shipmill.ops.required_contexts import RulesReader
from shipmill.policy.autonomy import Stage, StageKind
from shipmill.policy.change_base import ChangeBase, PathSource
from shipmill.policy.decide import Level, Zone
from shipmill.policy.settings import Settings

NAME = "decide classify"
HELP = "the zones code detects for a change, their strictest level, and the D-n candidates (spec 030)"


@dataclass(frozen=True, slots=True)
class PathRow:
    """A changed path that put a zone in, its level, and where the level comes from: the part's glob, null
    where no part set it (spec 057)"""

    path: str
    level: Level
    source: PathSource
    glob: str | None


@dataclass(frozen=True, slots=True)
class ZoneFound:
    zone: Zone
    level: Level
    reason: str
    paths: tuple[PathRow, ...]


@dataclass(frozen=True, slots=True)
class EarnedZone(ZoneFound):
    """A zone whose level an earned bound set (spec 083): `earned` holds `from` and `to`"""

    earned: Mapping[str, Level]


@dataclass(frozen=True, slots=True)
class LandingLevel:
    """The level the pull request lands at, whether a bound lowered it, and the four pieces of evidence"""

    level: Level | None
    earned: bool
    evidence: tuple[Evidence, ...]

    def lines(self) -> tuple[str, ...]:
        """The level, then the evidence in its table's order, as this command and `review record` write them"""
        return (f"landing: {self.level or 'none, no zone detected'}", *(piece.text() for piece in self.evidence))


@dataclass(frozen=True, slots=True)
class DecideClassify(ops.Result):
    """A change given as paths: its strictest level (null for no zone), its zones, the decisions that may
    cover it, and the refused keys of the config at the ref (S-052-11)"""

    level: Level | None
    zones: tuple[ZoneFound, ...]
    candidates: tuple[Candidate, ...]
    refused: tuple[Mapping[str, str], ...]


@dataclass(frozen=True, slots=True)
class DecideClassifyPull(DecideClassify):
    """A pull request's change, with its landing"""

    landing: LandingLevel


@dataclass(frozen=True, slots=True)
class Reads:
    """What a classification reads of GitHub: the pull request, the production record, and the branch
    rules, None where gh isn't installed"""

    pulls: Pulls
    record: RecordReads
    rules: RulesReader | None

    @classmethod
    def of(cls, root: Path) -> Reads:
        read = RepoGh(root).read
        return cls(PullGh(read), RecordGh(read), GhRules(root) if shutil.which("gh") is not None else None)


@dataclass(frozen=True, slots=True)
class PullFound:
    """What a pull request was read as: its head, and its answer"""

    head: str
    answer: DecideClassifyPull


def base_at(root: Path, ref: str, record: RecordReads) -> ChangeBase:
    """The base at ref, with the production record when its levels ask for it (spec 083). A key shipmill
    doesn't know is listed in `refused` and stops nothing: the merge gate runs this command
    (spec 171 section 5)"""
    git = Git(root)
    base = change_base.read(git, ref, checkout.settings_at(root, ref, policy.judged))
    return base if base.record_reason() is None else with_record(base, ReleaseTree(git), record)


def read_paths(root: Path, ref: str, paths: Sequence[RepoPath], reads: Reads) -> DecideClassify:
    """The zones the paths show. They have no evidence, so they earn nothing"""
    base = base_at(root, ref, reads.record)
    found = classify_paths(base, paths)
    zones = tuple(_zone(z, None) for z in found.zones)
    return DecideClassify(NAME, found.level, zones, found.candidates, _refused(base))


def read(root: Path, ref: str, number: int, reads: Reads) -> PullFound:
    """The pull request's zones and landing level by the levels at ref (D-48, D-101). The required checks
    are read only when the base has [decisions.earned], and the raised areas count only when the record
    was read; what wasn't read holds nothing"""
    base = base_at(root, ref, reads.record)
    change = reads.pulls.pull_change(number)
    found = classify_change(base, reads.pulls, change)
    decisions = base.settings.decisions
    raised = frozenset(base.raised) if base.record_reason() is not None else None
    proof = None if decisions.earned is None else _proof(root, base.settings, change.repo, reads.rules)
    changed, unmeasured = earned_landing.changed_of(change)
    landed = earned_landing.landing(found, changed, decisions, raised, proof, unmeasured)
    lowered = {low.zone: low for low in landed.lowered}
    answer = DecideClassifyPull(
        NAME,
        Classification(landed.zones, found.candidates).level,
        tuple(_zone(z, lowered.get(z.zone)) for z in landed.zones),
        found.candidates,
        _refused(base),
        LandingLevel(landed.level, landed.earned, landed.evidence),
    )
    return PullFound(change.head, answer)


def _zone(found: Detected, low: Lowered | None) -> ZoneFound:
    paths = tuple(PathRow(p.path, p.level, p.source, None if p.part is None else p.part.glob) for p in found.paths)
    if low is None:
        return ZoneFound(found.zone, found.level, found.reason, paths)
    return EarnedZone(found.zone, found.level, found.reason, paths, {"from": low.before, "to": low.after})


def _refused(base: ChangeBase) -> tuple[Mapping[str, str], ...]:
    return tuple(key.record() for key in base.settings.refused)


def _proof(root: Path, settings: Settings, repo: str | None, rules: RulesReader | None) -> earned_landing.Proof:
    """Whether the base's branch requires a check that proves, as `shipmill merge-checks` reads the base
    repo's rules (spec 080); a reading that fails holds nothing, and never stops the command"""
    land = settings.autonomy.configured(Stage(StageKind.LAND))
    try:
        found = merge_checks.report(
            workflow_files.in_checkout(root),
            partial(workflow_files.package_scripts, root),
            repo or checkout.origin(root),
            settings.branch,
            land,
            rules,
        )
    except ShipmillError as exc:  # a workflow or package.json the reading can't read
        return earned_landing.Proof(None, f"the required checks can't be read: {exc}")
    return proof_of(found)


def proof_of(found: merge_checks.Report) -> earned_landing.Proof:
    """The first required check that proves; none when any read failed"""
    if found.unread:
        return earned_landing.Proof(None, f"the required checks can't be read: {'; '.join(found.unread)}")
    if found.proving:
        return earned_landing.Proof(found.proving[0].required.context)
    if not found.checks:
        return earned_landing.Proof(None, f"{found.branch} requires no status check")
    listed = ", ".join(f"{c.label()} {c.coverage}" for c in found.checks)
    return earned_landing.Proof(None, f"no check {found.branch} requires proves ({listed})")


def run(argv: Sequence[str], reads: Callable[[Path], Reads] = Reads.of) -> DecideClassify:
    parser = arguments(NAME, f"Print {HELP}.")
    parser.add_argument(
        "--ref",
        default="origin/HEAD",
        help="read the levels, REVIEW.md, and the decisions log at this git ref, never from the change"
        " (default: origin/HEAD)",
    )
    change = parser.add_mutually_exclusive_group(required=True)
    change.add_argument("--pr", type=int, metavar="N", help="the pull request, its files and diff read through gh")
    change.add_argument(
        "--files", nargs="+", action="extend", metavar="PATH", help="changed paths; the diff rules don't apply"
    )
    args = parser.parse_args(argv)
    root = checkout.top(args.repo)
    if args.pr is None:
        return read_paths(root, args.ref, [RepoPath.given(p) for p in args.files], reads(root))
    if args.pr < 1:
        parser.error(f"--pr is a pull request's number, got {args.pr}")
    return read(root, args.ref, args.pr, reads(root)).answer
