"""`shipmill decide classify` (spec 030): the zones code detects for a change, each with its
level and the reason, the strictest level among them, and the D-n candidates.

The levels, REVIEW.md's Protected areas, and the decisions log are read at the base ref,
never from the change, so a pull request that edits [decisions] is judged by the levels it
would replace. A change given as paths (--files) is judged by its paths alone; a pull
request's (--pr) by its files and their patches too, read through gh:

- direction: docs/product.md, or a path under docs/product/
- decision-policy: .github/shipmill.toml whose [decisions] table differs between the merge
  base and the head, compared parsed, so a comment or a reorder doesn't count; or whose
  [autonomy] raises a stage's level, resolved as `shipmill autonomy` resolves it (D-99)
- security: any other path under .github/, or the config's other tables, compared parsed; at
  ask at least, whatever [decisions] sets, when [agents.sandbox] gains an entry or a side
  doesn't parse (spec 087, D-110)
- protected: a path a REVIEW.md Protected areas glob on the base covers, as pr_gate.py matches
- scope: a docs/specs/*.md whose header's status line reads approved at the head and not at
  the merge base, both read whole; or a docs/specs/NNN-<slug>.md, added or changed, whose
  status line reads draft, or no status, at the head, or built or stopped while it read neither
  approved, built, nor stopped at the merge base (#2479): a built, stopped, or still approved
  spec past its approval at the base, and TEMPLATE.md, are none
- accepted-spec (spec 067): in scope's place, when the spec's work is accepted: the issue the
  `item spec_for=` pair opening the pull request's body names is an open issue of its repo, and
  either labelled opportunity and planned, or filed by an OWNER, MEMBER, or COLLABORATOR, not a bot,
  with no agent marker in its body (D-62); or, filed by a bot or with the agent marker by an
  OWNER, MEMBER, or COLLABORATOR, its parent through GitHub's sub-issues is an issue of the same
  repo, open and labelled opportunity and planned, or labelled goal-plan and read PLAN_ACCEPTED
  or PLAN_FILED by product-intake's intake_state.py (spec 122); a body naming none, an issue of
  another repo, and a field that can't be read stay scope
- contract-change: an added line under a heading [bump] major lists, in the changelog or a
  changelog fragment
- deploy-step (spec 063): a changed job of a deploy workflow, one an [environments] table at
  the base names or with a job holding `environment:` at the base or the head, that no run a
  Proof: line of the pull request's body names ran at the head's content of the file; given
  as paths, each deploy workflow at the ref
- area-record (spec 083): a changed path whose area (its parent directory) a failed release
  raised; the production record is read only when the base sets area-record above act or
  has [decisions.earned], so a repo that sets neither makes no new read, and a read that
  fails stops it

A path that puts direction, security, or protected in takes the level of the strictest of that
zone's parts ([decisions.paths.<zone>] at the base, spec 057) whose glob matches it, else the
zone's level; the zone's level is the strictest among its paths'. A part never adds a zone.
"""

import fnmatch
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Protocol

from shipmill import agent_marker, area_record, cli_command, item_marks, label_registry
from shipmill.autonomy import AutonomyPolicy, EnvironmentName, Hold
from shipmill.config import CONFIG_PATH, Table, loads
from shipmill.decide import EARNED_KEY, Candidate, Level, Part, Zone, candidates
from shipmill.domain import author as author_rules
from shipmill.errors import ReleaseError
from shipmill.github import FileChange, IssueParent, Missing, PullChange, RunAttempt, RunJob, SpecIssue
from shipmill.gitrepo import Git
from shipmill.model import Kind
from shipmill.policy import Policy, Unparsed
from shipmill.policy import raw as raw_config  # R-14: a key strict parsing refuses is still compared
from shipmill.review import REVIEW, Protected
from shipmill.review import parse as parse_review
from shipmill.sandbox import GRANT as GRANT_KEY
from shipmill.sandbox import GRANT_TABLE, LOCAL_PORTS, SandboxConfig
from shipmill.workflows import WORKFLOWS_DIR, Job, has_environment, is_workflow, jobs

DIRECTION = "docs/product.md"
DIRECTION_DIR = "docs/product/"
GITHUB_DIR = ".github/"
CONFIG = CONFIG_PATH.as_posix()
DECISIONS_TABLE = "decisions"
AUTONOMY_TABLE = "autonomy"
AGENTS_TABLE = "agents"
SANDBOX_TABLE = "sandbox"
SANDBOX = f"[{AGENTS_TABLE}.{SANDBOX_TABLE}]"
SANDBOX_LEVEL = Level.ASK  # a widening of [agents.sandbox] asks whatever [decisions] security sets (D-110)
ENVIRONMENTS_TABLE = "environments"
SPECS = "docs/specs/*.md"
LOGS = ("DECISIONS.md", "docs/decisions.md")  # decisions.py's order
DEFAULT_REF = "origin/HEAD"
FRAGMENTS_README = "README.md"

_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_SIDES = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")  # pr_gate.py's
_PROOF = re.compile(r"^\s*(?:[-*]\s+)?Proof:(.*)$")  # pr_gate.py's plan field, after an optional bullet
_RUN_URL = re.compile(
    r"https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/actions/runs/(?P<run>\d+)"
    r"(?:/attempts/(?P<attempt>\d+)|/job/\d+)?/?(?![\w/])"
)
NO_BASE = ("added", "copied")  # statuses with no file at the base
EVERY_JOB = ("added", "renamed", "copied")  # statuses whose every job at the head counts as changed
_TITLE = re.compile(r"^# S-\d{3,}: \S")  # specs.py's TITLE and STATUS
_STATUS = re.compile(r"^status: (\S+)$")
APPROVED = "approved"
SETTLED = ("built", "stopped")  # with approved: a spec past its approval, as specs.py's STATUSES name them
_SPEC_NAME = re.compile(r"[0-9]{3,}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")  # specs.py's NAME, so never TEMPLATE.md
OPEN = "open"
OPPORTUNITY = (label_registry.OPPORTUNITY, label_registry.PLANNED)  # an accepted opportunity carries both (spec 067)
TRUSTED = author_rules.TRUSTED  # D-16; trust itself is author_rules.trusted (D-223)
GOAL_PLAN = label_registry.GOAL_PLAN  # a plan issue's label (spec 028)
PLAN_ACCEPTED = ("PLAN_ACCEPTED", "PLAN_FILED")  # an accepted plan's states, as intake_state.py reads them


class Pulls(Protocol):
    """What classify reads of a pull request, and of the runs its Proof: lines name; every read
    is a GET (spec 063). GhCli is one, tests pass a fake"""

    def pull_change(self, number: int) -> PullChange: ...

    def text_at(self, sha: str, path: str) -> str: ...

    def run_attempt(self, run: int, attempt: int | None) -> RunAttempt: ...

    def attempt_jobs(self, run: int, attempt: int) -> tuple[RunJob, ...]: ...

    def blob_at(self, sha: str, path: str) -> str: ...

    def spec_issue(self, number: int) -> SpecIssue: ...

    def issue_parent(self, number: int) -> IssueParent | None: ...

    def plan_state(self, repo: str, number: int, maintainers: frozenset[str]) -> str | None: ...


@dataclass(frozen=True, slots=True)
class RepoPath:
    """A changed path relative to the repo's root, as git and GitHub spell it"""

    value: str

    def __post_init__(self) -> None:
        pure = PurePosixPath(self.value)
        if not self.value or self.value != self.value.strip() or pure.is_absolute() or ".." in pure.parts:
            raise ReleaseError(f"a changed path is relative to the repo's root, without '..'; got {self.value!r}")
        if str(pure) != self.value or self.value == ".":
            raise ReleaseError(f"a changed path is written as git writes it, such as src/x.py; got {self.value!r}")

    @classmethod
    def given(cls, text: str) -> RepoPath:
        """A path as a person types it: a leading ./ is dropped"""
        return cls(text.removeprefix("./"))

    def __str__(self) -> str:
        return self.value


class PathSource(StrEnum):
    """Where a changed path's level in its zone comes from (spec 057)"""

    DEFAULT = "default"
    CONFIG = "config"
    PART = "part"


@dataclass(frozen=True, slots=True)
class PathLevel:
    """A changed path that put its zone in, at its level: the strictest part of the zone whose
    glob matches it, else the zone's level (spec 057)"""

    path: str
    level: Level
    source: PathSource
    part: Part | None = None

    def __post_init__(self) -> None:
        if (self.part is None) != (self.source is not PathSource.PART):
            raise ReleaseError("a path's level comes from a part exactly when its source is part")

    def note(self) -> str:
        """What a reason ends with when a part set the level; empty otherwise"""
        if self.part is None:
            return ""
        return f' ({self.level.value} by [decisions.paths.{self.part.zone.value}] "{self.part.glob}")'

    def record(self) -> dict[str, str | None]:
        glob = None if self.part is None else self.part.glob
        return {"path": self.path, "level": self.level.value, "source": self.source.value, "glob": glob}


@dataclass(frozen=True, slots=True)
class Detected:
    """A zone code detects in a change, at the base's level, with why, and the changed paths
    that put it in, each at its own level (none for a zone detected without a path rule); floor
    is the least a rule holds it at whatever [decisions] sets, which no earned bound lowers
    (spec 087's widening of [agents.sandbox], D-110)"""

    zone: Zone
    level: Level
    reason: str
    paths: tuple[PathLevel, ...] = ()
    floor: Level | None = None

    def record(self) -> dict[str, Any]:
        return {
            "zone": self.zone.value,
            "level": self.level.value,
            "reason": self.reason,
            "paths": [p.record() for p in self.paths],
        }


@dataclass(frozen=True, slots=True)
class Classification:
    zones: tuple[Detected, ...]
    candidates: tuple[Candidate, ...]

    @property
    def level(self) -> Level | None:
        """The strictest level among the zones; None when code detects none"""
        return Level.strictest(z.level for z in self.zones) if self.zones else None

    def record(self) -> dict[str, Any]:
        return {
            "level": None if self.level is None else self.level.value,
            "zones": [z.record() for z in self.zones],
            "candidates": [c.record() for c in self.candidates],
        }

    def text(self) -> str:
        lines = [f"level: {'none, no zone detected' if self.level is None else self.level.value}"]
        lines += [f"zone: {z.zone.value} at {z.level.value}: {z.reason}" for z in self.zones]
        lines += [f"candidate: {c.decision}: {c.title}" for c in self.candidates]
        return "\n".join(lines) + "\n"


def policy_at(git: Git, ref: str) -> Policy:
    """The config at ref; a ref the checkout lacks, no config there, or one that doesn't parse stops it"""
    if not git.ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"):
        raise ReleaseError(f"{ref} is not in {git.root}: run `git -C {git.root} fetch origin`, or pass --ref")
    where = f"{CONFIG} at {ref}"
    text = git.show(ref, CONFIG)
    if text is None:
        raise ReleaseError(f"no {CONFIG} at {ref}, so no levels to read")
    return Policy.parse(loads(text, where), where)


@dataclass(frozen=True, slots=True)
class Base:
    """What the base ref holds: the policy, every REVIEW.md's Protected areas, the decisions
    log (None without one), and the text of each workflow file (spec 063); and the areas the
    production record raises, by area (spec 083; none until with_record reads it)"""

    policy: Policy
    protected: Mapping[str, tuple[Protected, ...]]  # by the REVIEW.md listing them
    log: str | None
    workflows: Mapping[str, str] = field(default_factory=dict)  # by path
    raised: Mapping[str, area_record.Area] = field(default_factory=dict)  # by area

    @classmethod
    def read(cls, git: Git, ref: str) -> Base:
        """The base at ref; a ref the checkout lacks, or a config or REVIEW.md that doesn't
        parse there, stops it"""
        policy = policy_at(git, ref)
        names = [n for n in git.run("ls-tree", "-r", "-z", "--name-only", ref).split("\0") if n]
        protected: dict[str, tuple[Protected, ...]] = {}
        for name in names:
            if PurePosixPath(name).name != REVIEW:
                continue
            review = git.show(ref, name)
            if review is None:
                raise ReleaseError(f"can't read {name} at {ref}")
            rubric, problems = parse_review(review, PurePosixPath(name))
            if problems:
                fix = f"fix it on the default branch (`{cli_command()} review check`)"
                raise ReleaseError(f"{problems[0]} (at {ref}); {fix}")
            protected[name] = rubric.protected
        tree = set(names)
        log = next((git.show(ref, n) for n in LOGS if n in tree), None)
        workflows: dict[str, str] = {}
        for name in filter(is_workflow, names):
            text = git.show(ref, name)
            if text is None:
                raise ReleaseError(f"can't read {name} at {ref}")
            workflows[name] = text
        return cls(policy, protected, log, workflows)

    def record_reason(self) -> str | None:
        """Why classify reads the production record (spec 083): the base sets area-record above
        act, or has [decisions.earned]; None when it sets neither, so it makes no new read"""
        decisions = self.policy.decisions
        level = decisions.level(Zone.AREA_RECORD)
        if level is not Level.ACT:
            return f"the base sets [{DECISIONS_TABLE}] {Zone.AREA_RECORD.value} = {level.value!r}"
        if decisions.earned is not None:
            return f"the base has [{DECISIONS_TABLE}.{EARNED_KEY}]"
        return None

    def with_record(self, git: Git, reads: area_record.Reads) -> Base:
        """The base with the areas the production record raises, read by the base's
        [operate] incident_label and [decisions] clean_releases only when record_reason
        holds; a read that fails stops it, naming what couldn't be read (S-083-6)"""
        why = self.record_reason()
        if why is None:
            return self
        label = self.policy.operate.incident_label
        try:
            record = area_record.read(git, reads, label, self.policy.decisions.clean_releases)
        except ReleaseError as exc:
            raise ReleaseError(
                f"the production record can't be read, and {why}, so the change can't be classified: {exc}"
            ) from None
        return replace(self, raised={a.area: a for a in record.raised()})

    def level(self, zone: Zone) -> Level:
        return self.policy.decisions.level(zone)

    def environment_workflow(self, path: str) -> bool:
        """Whether an [environments.<name>] workflow names the path"""
        return any(f"{WORKFLOWS_DIR}/{env.workflow}" == path for env in self.policy.environments.values())

    def path_level(self, zone: Zone, path: str) -> PathLevel:
        """The path's level in the zone: the strictest of the zone's parts whose glob matches it,
        the first such part in the config's order on a tie; else the zone's level"""
        decisions = self.policy.decisions
        matching = [part for part in decisions.parts_of(zone) if matches(part.glob, path)]
        if matching:
            part = max(matching, key=lambda p: p.level.rank)
            return PathLevel(path, part.level, PathSource.PART, part)
        source = PathSource.CONFIG if decisions.is_configured(zone) else PathSource.DEFAULT
        return PathLevel(path, self.level(zone), source)

    def covering(self, path: str) -> list[Protected]:
        """The Protected areas of the root's REVIEW.md and its folders' on the way to path that
        cover it, as pr_gate.py reads them"""
        folders = PurePosixPath(path).parents
        wanted = {(folder / REVIEW).as_posix() for folder in folders}
        return [
            area
            for name in sorted((n for n in self.protected if n in wanted), key=lambda n: (n.count("/"), n))
            for area in self.protected[name]
            if covers(area, path)
        ]


def matches(glob: str, path: str) -> bool:
    """pr_gate.py's rule: fnmatch, where `*` also matches `/`, or the path sits under the glob's directory"""
    stem = glob.rstrip("*").rstrip("/")
    return path == glob or fnmatch.fnmatchcase(path, glob) or (bool(stem) and path.startswith(stem + "/"))


def covers(area: Protected, path: str) -> bool:
    """The glob from the repo's root, or, in a subdirectory's REVIEW.md, from its folder too"""
    folder = area.file.parent.as_posix()
    inner = path[len(folder) + 1 :] if folder != "." and path.startswith(folder + "/") else None
    return matches(str(area.glob), path) or (inner is not None and matches(str(area.glob), inner))


class _Found:
    """The reasons found per zone, kept in the zone table's order, with the changed paths that
    put each zone in. A part only sets a path's level: it never adds a zone (S-057-7)"""

    def __init__(self, base: Base) -> None:
        self.base = base
        self.reasons: dict[Zone, list[str]] = {}
        self.paths: dict[Zone, dict[str, PathLevel]] = {}
        self.pathless: set[Zone] = set()  # zones a rule put in without a path, at the zone's level
        self.floors: dict[Zone, Level] = {}  # the least a rule holds a zone at, whatever the base sets

    def at_least(self, zone: Zone, level: Level) -> None:
        """Hold the zone at level or stricter, whatever [decisions] sets it to (spec 087); a
        floor is no path's, so an earned bound (spec 083) never lowers it"""
        self.floors[zone] = Level.strictest([level, *([self.floors[zone]] if zone in self.floors else [])])

    def add(self, zone: Zone, reason: str, path: str | None = None) -> None:
        if path is None:
            self.pathless.add(zone)
        else:
            at = self.paths.setdefault(zone, {}).setdefault(path, self.base.path_level(zone, path))
            reason += at.note()
        listed = self.reasons.setdefault(zone, [])
        if reason not in listed:
            listed.append(reason)

    def level(self, zone: Zone) -> Level:
        """The strictest among the zone's paths' levels, and the zone's own when a rule without
        a path put it in"""
        levels = [p.level for p in self.paths.get(zone, {}).values()]
        if zone in self.pathless:
            levels.append(self.base.level(zone))
        if zone in self.floors:
            levels.append(self.floors[zone])
        return Level.strictest(levels)

    def result(self, paths: Sequence[str]) -> Classification:
        detected = tuple(
            Detected(
                zone,
                self.level(zone),
                "; ".join(self.reasons[zone]),
                tuple(self.paths.get(zone, {}).values()),
                self.floors.get(zone),
            )
            for zone in Zone
            if zone in self.reasons
        )
        found = () if self.base.log is None else candidates(self.base.log, paths)
        return Classification(detected, found)


def _by_path(found: _Found, path: str) -> None:
    """The rules a path alone decides; the config's own path is its caller's to judge"""
    if path == DIRECTION or path.startswith(DIRECTION_DIR):
        reason = f"{path} edits the product's direction, which only the maintainer changes (D-34)"
        found.add(Zone.DIRECTION, reason, path)
    if path.startswith(GITHUB_DIR) and path != CONFIG:
        found.add(Zone.SECURITY, f"{path} is under {GITHUB_DIR}", path)
    for area in found.base.covering(path):
        found.add(Zone.PROTECTED, f"{path} matches `{area.glob}` ({area.file}): {area.why}", path)
    raised = found.base.raised.get(area_record.area_of(path))
    if raised is not None:  # S-083-7
        reason = (
            f"{raised.area} is raised: {raised.tag.tag} failed in {raised.env} (#{raised.incident}),"
            f" {len(raised.clean)} of {raised.needed} clean releases since"
        )
        found.add(Zone.AREA_RECORD, reason, path)


def classify_paths(base: Base, paths: Iterable[RepoPath]) -> Classification:
    """The zones the paths alone show: no changelog or status-line rule. The config's path
    can't tell which table changed, so it counts as both decision-policy and security"""
    found = _Found(base)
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


def classify_pull(base: Base, pulls: Pulls, number: int) -> Classification:
    """The zones a pull request's files and patches show"""
    return classify_change(base, pulls, pulls.pull_change(number))


def classify_change(base: Base, pulls: Pulls, change: PullChange) -> Classification:
    """The zones the files and patches of a pull request's change, already read, show"""
    number = change.number
    found = _Found(base)
    listed = list(dict.fromkeys(p for f in change.files for p in f.paths))
    runs = _Runs(pulls, change)
    work: SpecWork | None = None  # read once, for the first spec that waits for approval
    for file in change.files:
        for path in file.paths:
            _by_path(found, path)
        if CONFIG in file.paths:
            _config(found, pulls, change, file)
        if file.status == "removed":
            continue
        if is_workflow(file.path):
            _deploy_step(found, pulls, change, file, runs)
        held = _spec_hold(pulls, change, file) if _is_spec(file.path) else None
        if held is not None:
            work = spec_work(pulls, change, maintainers_of(base)) if work is None else work
            _approval(found, held, work)
        if _changelog(base.policy, file.path):
            head = pulls.text_at(change.head, file.path)
            for line, heading in _major_entries(base.policy, file, head, number):
                reason = f"{file.path}:{line} adds an entry under ### {heading}, a [bump] major heading"
                found.add(Zone.CONTRACT_CHANGE, reason)
    return found.result(listed)


def _config(found: _Found, pulls: Pulls, change: PullChange, file: FileChange) -> None:
    """decision-policy when [decisions] differs parsed between the merge base and the head,
    or a stage's [autonomy] level rises (D-99); security when a table other than
    [decisions] differs; a side that doesn't parse counts as both"""
    sides: list[Mapping[str, Any]] = []
    at_base = file.status != "added" and (file.previous or file.path) == CONFIG
    at_head = file.status != "removed" and file.path == CONFIG
    for side, present in ((change.base, at_base), (change.head, at_head)):
        if not present:  # an added config, a removed one, or one renamed to or from another path
            sides.append({})
            continue
        try:
            sides.append(raw_config(pulls.text_at(side, CONFIG), CONFIG))
        except Unparsed as exc:
            reason = f"{CONFIG} at {side[:7]} doesn't parse ({exc.syntax}), so its tables can't be compared"
            found.add(Zone.DECISION_POLICY, reason)
            found.add(Zone.SECURITY, reason, CONFIG)
            found.at_least(Zone.SECURITY, SANDBOX_LEVEL)  # a widening of [agents.sandbox] can't be ruled out
            return
    before, after = sides
    if before.get(DECISIONS_TABLE, {}) != after.get(DECISIONS_TABLE, {}):  # an empty table sets nothing
        found.add(Zone.DECISION_POLICY, f"{CONFIG} changes its [{DECISIONS_TABLE}] table")
    if _rest(before) != _rest(after):
        if at_head:  # a removed config leaves no levels to run by
            _raise(found, change, before, after)
        found.add(Zone.SECURITY, f"{CONFIG} changes outside [{DECISIONS_TABLE}]", CONFIG)
    added = sandbox_added(before, after)
    if added:  # spec 087: whatever [decisions] security sets, a widening waits for the maintainer
        reason = f"{CONFIG} widens {SANDBOX}: adds {', '.join(added)}, which asks whatever security is set to (D-110)"
        found.add(Zone.SECURITY, reason, CONFIG)
        found.at_least(Zone.SECURITY, SANDBOX_LEVEL)


def sandbox_added(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """Each entry [agents.sandbox] or its grant holds at the head and not at the merge base, as
    `<key> <entry>` (`grant.<key> <entry>` for the grant's), compared raw, so an entry a malformed
    key would drop still counts, as does a key shipmill doesn't know; a sandbox or a grant that
    isn't a table is one entry of its own. `local_ports = false` is no entry: it opens nothing,
    so only setting it true widens (S-087-11). The merge base holds only the entries its
    sessions ran with: none of a key it refused, so fixing a malformed key widens, nor any when
    its table fails the load. A key dropped only off macOS (S-087-26) still counts as held, as
    the merge base's sessions on a macOS gate ran with it"""
    was, now = _sandbox_held(before), _sandbox_entries(after)
    return [f"{key} {entry!r}" for key, entries in now.items() for entry in entries if entry not in was.get(key, [])]


def _sandbox_held(raw: Mapping[str, Any]) -> dict[str, list[object]]:
    """The merge base's entries, less each key SandboxConfig.parse refuses there (D-64)"""
    agents = raw.get(AGENTS_TABLE)
    sandbox = agents.get(SANDBOX_TABLE) if isinstance(agents, Mapping) else None
    if not isinstance(sandbox, dict):  # none, or one refused whole
        return {}
    try:
        _, refused = SandboxConfig.parse(sandbox, f"[{AGENTS_TABLE}]")
    except ReleaseError:  # a key shipmill doesn't know fails the load (D-63): no session ran with any
        return {}
    dropped = {_held_key(r.table, r.key) for r in refused}
    entries = _sandbox_entries(raw)
    if GRANT_KEY in dropped:  # a grant that isn't a table: none of its entries was ever granted
        dropped |= {key for key in entries if key.startswith(f"{GRANT_KEY}.")}
    return {key: found for key, found in entries.items() if key not in dropped}


def _held_key(table: str, key: str) -> str:
    """A refusal's key as _sandbox_entries names it: a grant's as grant.<key>"""
    return f"{GRANT_KEY}.{key}" if table == GRANT_TABLE else key


def _sandbox_entries(raw: Mapping[str, Any]) -> dict[str, list[object]]:
    agents = raw.get(AGENTS_TABLE)
    sandbox = agents.get(SANDBOX_TABLE) if isinstance(agents, Mapping) else None
    if sandbox is None:
        return {}
    if not isinstance(sandbox, Mapping):
        return {SANDBOX: [sandbox]}
    found = _table_entries(sandbox, "")
    grant = sandbox.get(GRANT_KEY)
    if isinstance(grant, Mapping):
        found.pop(GRANT_KEY)
        found |= _table_entries(grant, f"{GRANT_KEY}.")
    return found


def _table_entries(table: Mapping[str, Any], prefix: str) -> dict[str, list[object]]:
    """Each key's entries, raw: a list's items, or the value as one; local_ports = false none"""
    found: dict[str, list[object]] = {}
    for key, value in table.items():
        if key == LOCAL_PORTS and value is False:
            continue
        found[f"{prefix}{key}"] = list(value) if isinstance(value, list) else [value]
    return found


def _raise(found: _Found, change: PullChange, before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
    """decision-policy when a stage's [autonomy] level rises from the merge base to the head
    (D-99); a side whose levels can't be read counts, as a raise can't be ruled out"""
    sides: list[tuple[AutonomyPolicy, tuple[EnvironmentName, ...]]] = []
    for sha, raw in ((change.base, before), (change.head, after)):
        try:
            sides.append(stage_policy(raw, f"{CONFIG} at {sha[:7]}"))
        except ReleaseError as exc:
            reason = f"{CONFIG}'s [{AUTONOMY_TABLE}] levels can't be read at {sha[:7]} ({exc})"
            found.add(Zone.DECISION_POLICY, f"{reason}, so a raise can't be ruled out")
            return
    rises = raised(sides[0][0], *sides[1])
    if rises:
        found.add(Zone.DECISION_POLICY, f"{CONFIG} raises [{AUTONOMY_TABLE}] levels: {', '.join(rises)} (D-99)")


def stage_policy(raw: Mapping[str, Any], where: str) -> tuple[AutonomyPolicy, tuple[EnvironmentName, ...]]:
    """The config's [autonomy] as `shipmill autonomy` resolves it: its defaults, the legacy
    reading of [agents] prompt (S-040-6), and the environments [environments] names"""
    top = Table(raw, where)
    policy = AutonomyPolicy.parse(top.table(AUTONOMY_TABLE, optional=True))
    if AGENTS_TABLE in raw:
        policy = policy.read_prompt(top.table(AGENTS_TABLE).string("prompt", default=""))
    return policy, tuple(EnvironmentName(name) for name in top.table(ENVIRONMENTS_TABLE, optional=True).raw)


def raised(base: AutonomyPolicy, head: AutonomyPolicy, environments: Sequence[EnvironmentName]) -> list[str]:
    """Each stage whose level, the hold left out, rises from the base to the head, as
    `<stage> <base level> -> <head level>`; a stage the base lacks, such as a new
    deploy.<env>, is read at the base's default for it"""
    hold = Hold()
    was = {row.stage: row.configured for row in base.levels(hold, {*head.deploy, *environments})}
    return [
        f"{row.stage} {was[row.stage]} -> {row.configured}"
        for row in head.levels(hold, environments)
        if row.configured.rank > was[row.stage].rank
    ]


def _is_spec(path: str) -> bool:
    return fnmatch.fnmatchcase(path, SPECS) and "/" not in path[len("docs/specs/") :]


def becomes_approved(path: str) -> str:
    """The ask for a spec whose status line becomes approved (spec 067), which pr_gate.py composes
    again to lift it on an answer (S-122-10), so neither reads it back as text"""
    return f"{path}'s status line becomes approved"


def _spec_hold(pulls: Pulls, change: PullChange, file: FileChange) -> str | None:
    """Why the spec waits for the maintainer's approval, or None: its header status line reads
    approved at the head and not at the merge base; or, for a spec named NNN-<slug>.md, it reads
    draft or no status at the head, or built or stopped while the merge base had it neither
    approved, built, nor stopped, so a draft spec pull request asks (#2479), as does a new spec
    written straight as built or stopped, while a build, a split, or a stop of a spec already
    approved doesn't. Both sides are read whole, since a diff's hunks needn't show the header"""
    status = _spec_status(pulls.text_at(change.head, file.path))
    if status == APPROVED:
        return becomes_approved(file.path) if _base_status(pulls, change, file) != APPROVED else None
    if _SPEC_NAME.fullmatch(PurePosixPath(file.path).name) is None:
        return None
    if status in SETTLED:  # built or stopped: none only for a spec already past its approval at the base
        if _base_status(pulls, change, file) in (APPROVED, *SETTLED):
            return None
        spec = f"a {status} spec never approved at the merge base"
    else:
        spec = "a spec with no status line" if status is None else f"a {status} spec"
    return f"{file.path} is {spec}, which lands on the maintainer's approval (D-49)"


def _base_status(pulls: Pulls, change: PullChange, file: FileChange) -> str | None:
    """The spec's header status at the merge base, read whole; None for a file the base lacks"""
    if file.status in ("added", "copied"):  # no such file at the base
        return None
    before = file.previous if file.status == "renamed" and file.previous is not None else file.path
    return _spec_status(pulls.text_at(change.base, before))


@dataclass(frozen=True, slots=True)
class SpecWork:
    """Whether a spec pull request's work is accepted (spec 067), and why: the issues, or the
    first one that isn't; why is None when the body names no issue"""

    accepted: bool
    why: str | None


def _approval(found: _Found, reason: str, work: SpecWork) -> None:
    """accepted-spec for a spec of accepted work, scope for any other (spec 067)"""
    if work.accepted:
        found.add(Zone.ACCEPTED_SPEC, f"{reason}, and its work is accepted: {work.why}")
    else:
        found.add(Zone.SCOPE, reason if work.why is None else f"{reason}; its work is not accepted: {work.why}")


def spec_refs(body: str) -> list[tuple[str | None, int]]:
    """pr_gate.py's: the issue a spec pull request is for, its owner/repo (None for a plain #N)
    and number: shipmill's own body (D-62) by the `item spec_for=` pair that opens it (spec 160).
    A person's `Spec for` line counts for nothing; their reading (`read spec_for=`) lives in the
    pull request's comments, which classify's read doesn't take, so a person's spec pull request
    names none here and its spec asks as scope"""
    own = item_marks.spec_for(body) if item_marks.signed(body) else None
    return [] if own is None else [own]


def maintainers_of(base: Base) -> frozenset[str]:
    """The logins the base's [agents.roles] maintainer lists, lowercased, whose relayed answer on a
    plan counts, as the gate passes them to intake_state.py with --role; none without the table"""
    agents = base.policy.agents
    role = agents.roles.get("maintainer") if agents is not None else None
    return frozenset(login.value.lower() for login in role.users) if role is not None else frozenset()


def spec_work(pulls: Pulls, change: PullChange, maintainers: frozenset[str] = frozenset()) -> SpecWork:
    """The pull request's spec work is accepted when the issue its body is the spec for (spec_refs)
    is an issue of its repository and accepted; the issues are read in order, up to the
    first that isn't, so a failure to read one stops it rather than deciding; a number GitHub
    has no issue for (HTTP 404 or 410) is not accepted"""
    numbers: list[int] = []
    for repo, number in spec_refs(change.body):
        if repo is not None and (change.repo is None or repo.lower() != change.repo.lower()):
            return SpecWork(False, f"{repo}#{number} is not an issue of {change.repo or 'its repository'}")
        if number not in numbers:
            numbers.append(number)
    if not numbers:
        return SpecWork(False, None)
    notes: list[str] = []
    for number in numbers:
        try:
            issue = pulls.spec_issue(number)
        except Missing:  # a body anyone writes names it: not accepted, so it asks (S-067-5)
            return SpecWork(False, f"#{number} is no issue GitHub has")
        accepted, note = accepted_issue(issue)
        if not accepted:
            accepted, note = planned_work(pulls, change.repo, issue, note, maintainers)
        if not accepted:
            return SpecWork(False, f"#{number} {note}")
        notes.append(f"#{number} {note}")
    return SpecWork(True, ", ".join(notes))


def accepted_issue(issue: SpecIssue) -> tuple[bool, str]:
    """Whether the issue is accepted work (spec 067), and why or why not: open, and an accepted
    opportunity or the maintainer's. Labels or an author that can't be read is not accepted, and
    a body that can't be read is an agent's (D-62)"""
    if issue.kind is Kind.PULL:
        return False, "is a pull request, not an issue"
    if issue.state != OPEN:
        return False, "is not open" if issue.state is not None else "has a state that can't be read"
    if issue.labels is None:
        return False, "has labels that can't be read"
    if issue.login is None or issue.bot is None or issue.association is None:
        return False, "has an author that can't be read"
    labels = issue.labels
    if all(label in labels for label in OPPORTUNITY):
        return True, "is an accepted opportunity"
    author = f"{issue.login} ({issue.association})"
    if issue.bot:
        why = f"was filed by {issue.login}, a bot"
    elif not author_rules.trusted(issue.association, issue.login):
        why = f"was filed by {author}, not an OWNER, MEMBER, or COLLABORATOR"
    elif issue.body is None:
        why = "has a body that can't be read"
    elif agent_marker.carries(issue.body):
        why = "carries the agent marker"
    else:
        return True, f"was filed by {author}"
    opportunity = "is an opportunity without planned, and " if label_registry.OPPORTUNITY in labels else ""
    return False, opportunity + why


def agents_issue(issue: SpecIssue) -> bool:
    """Whether the issue is an open one carrying the agent marker (D-62), as every issue the App
    files does, by a bot or by an OWNER, MEMBER, or COLLABORATOR, every field read: an outside
    contributor's is not, nor a bot's without the marker, such as a workflow's or Dependabot's"""
    if issue.kind is Kind.PULL or issue.state != OPEN or issue.labels is None or issue.login is None:
        return False
    if issue.bot is None or issue.association is None:
        return False
    if not issue.bot and not author_rules.trusted(issue.association, issue.login):
        return False
    return issue.body is not None and agent_marker.carries(issue.body)


def planned_work(
    pulls: Pulls, repo: str | None, issue: SpecIssue, why: str, maintainers: frozenset[str] = frozenset()
) -> tuple[bool, str]:
    """Spec 122 (c): an issue of the App's or with the agent marker is accepted work when its
    parent is an issue of the same repository that is an open accepted opportunity, or a plan
    intake_state.py reads PLAN_ACCEPTED or PLAN_FILED. Any other issue keeps why; one with no
    parent keeps it as it is, and a parent or plan GitHub has none of is not accepted"""
    if not agents_issue(issue):
        return False, why
    try:
        parent = pulls.issue_parent(issue.number)
    except Missing:
        return False, f"{why}, and its parent can't be read"
    if parent is None:
        return False, why
    by = f"was filed by {issue.login}" + ("" if issue.bot else " with the agent marker")
    if parent.repo is None or parent.state is None or parent.labels is None:
        return False, f"{why}, and its parent #{parent.number} can't be read"
    if repo is None or parent.repo.lower() != repo.lower():
        here = repo or "its repository"
        return False, f"{why}, and its parent {parent.repo}#{parent.number} is not an issue of {here}"
    labels = parent.labels
    if all(label in labels for label in OPPORTUNITY):
        if parent.state != OPEN:
            return False, f"{why}, and its parent #{parent.number} is an accepted opportunity that is not open"
        return True, f"{by} under the accepted opportunity #{parent.number}"
    if GOAL_PLAN in labels:
        try:
            state = pulls.plan_state(repo, parent.number, maintainers)
        except Missing:
            return False, f"{why}, and its parent plan #{parent.number} can't be read"
        if state in PLAN_ACCEPTED:
            return True, f"{by} under the accepted plan #{parent.number} ({state})"
        read = "as no plan" if state is None else state
        return False, f"{why}, and its parent #{parent.number} is a goal-plan intake_state.py reads {read}"
    if label_registry.OPPORTUNITY in labels:
        return False, f"{why}, and its parent #{parent.number} is an opportunity without planned"
    return False, f"{why}, and its parent #{parent.number} is no accepted opportunity or plan"


def _spec_status(text: str) -> str | None:
    """The status line as specs.py reads it: the first `status:` line after the title and
    before the first section; a line in the body is not it"""
    titled = False
    for line in text.splitlines():
        if line.startswith("## "):
            return None
        if not titled:
            titled = _TITLE.match(line) is not None
            continue
        status = _STATUS.match(line)
        if status is not None:
            return status.group(1)
    return None


def _rest(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in raw.items() if k != DECISIONS_TABLE}


def _changelog(policy: Policy, path: str) -> bool:
    """The changelog, or a changelog fragment (spec 013); none without [changelog] (#856)"""
    if policy.changelog_config is None:
        return False
    if path == policy.changelog:
        return True
    if policy.fragments is None:
        return False
    folder = policy.fragments.strip("/") + "/"
    name = path[len(folder) :]
    return path.startswith(folder) and name.endswith(".md") and "/" not in name and name != FRAGMENTS_README


def _patch(file: FileChange, number: int) -> tuple[list[tuple[int, str]], list[str]]:
    """The added lines with their line numbers at the head, and the removed lines"""
    if file.patch is None:
        raise ReleaseError(f"GitHub gives no diff for {file.path} in #{number}, so it can't be classified")
    added: list[tuple[int, str]] = []
    removed: list[str] = []
    line = 0
    for text in file.patch.splitlines():
        hunk = _HUNK.match(text)
        if hunk is not None:
            line = int(hunk.group(1))
        elif text.startswith("+"):
            added.append((line, text[1:]))
            line += 1
        elif text.startswith("-"):
            removed.append(text[1:])
        elif not text.startswith("\\"):  # "\ No newline at end of file"
            line += 1
    return added, removed


def _major_entries(policy: Policy, file: FileChange, head: str, number: int) -> list[tuple[int, str]]:
    """Each added line, with its heading, that sits under a ### heading [bump] major lists"""
    majors = policy.major_headings
    if not majors:
        return []
    lines = head.splitlines()
    found = []
    for at, text in _patch(file, number)[0]:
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


# -- deploy-step (spec 063): a changed deploy job that no named run ran ------------------------


@dataclass(frozen=True, slots=True)
class ProofRun:
    """A GitHub Actions run a Proof: line names by its URL: its repo, its id, and the attempt
    the URL names (None: the run's latest attempt)"""

    repo: str
    run: int
    attempt: int | None


def unfenced(text: str) -> list[str]:
    """The lines of a body outside fenced code, as pr_gate.py reads them"""
    found: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        opened = _FENCE.match(line)
        if fence is not None:
            if opened is not None and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
        elif opened is not None:
            fence = opened.group(1)
        else:
            found.append(line)
    return found


def proof_runs(body: str) -> tuple[ProofRun, ...]:
    """Each run URL on a Proof: line of the body, outside a code fence, in order, once each"""
    found: dict[ProofRun, None] = {}
    for line in unfenced(body):
        proof = _PROOF.match(line)
        if proof is None:
            continue
        for url in _RUN_URL.finditer(proof.group(1)):
            attempt = url.group("attempt")
            found[ProofRun(url.group("repo"), int(url.group("run")), None if attempt is None else int(attempt))] = None
    return tuple(found)


class _Runs:
    """The runs the pull request's Proof: lines name, each read once, by GETs only"""

    def __init__(self, pulls: Pulls, change: PullChange) -> None:
        self.pulls = pulls
        self.change = change
        self.named = proof_runs(change.body)
        self._attempts: dict[ProofRun, RunAttempt] = {}
        self._jobs: dict[tuple[int, int], tuple[RunJob, ...]] = {}
        self._blobs: dict[tuple[str, str], str] = {}

    @property
    def repo(self) -> str:
        if self.change.repo is None:
            raise ReleaseError(
                f"#{self.change.number}'s repo is unknown, so the runs its Proof: lines name can't be read"
            )
        return self.change.repo

    def attempt(self, proof: ProofRun) -> RunAttempt:
        if proof not in self._attempts:
            self._attempts[proof] = self.pulls.run_attempt(proof.run, proof.attempt)
        return self._attempts[proof]

    def jobs(self, attempt: RunAttempt) -> tuple[RunJob, ...]:
        key = (attempt.run, attempt.attempt)
        if key not in self._jobs:
            self._jobs[key] = self.pulls.attempt_jobs(attempt.run, attempt.attempt)
        return self._jobs[key]

    def blob(self, sha: str, path: str) -> str:
        if (sha, path) not in self._blobs:
            self._blobs[(sha, path)] = self.pulls.blob_at(sha, path)
        return self._blobs[(sha, path)]


def _deploy_step(found: _Found, pulls: Pulls, change: PullChange, file: FileChange, runs: _Runs) -> None:
    """deploy-step for each changed job of a deploy workflow that no named run covers"""
    before = None if file.status in NO_BASE else (file.previous or file.path)
    head = jobs(pulls.text_at(change.head, file.path))
    base = () if before is None or not is_workflow(before) else jobs(pulls.text_at(change.base, before))
    named = found.base.environment_workflow(file.path) or (
        before is not None and found.base.environment_workflow(before)
    )
    if not (named or any(j.environment for j in head) or any(j.environment for j in base)):
        return
    changed = _changed_jobs(file, base, head)
    if changed:
        _cover(found, runs, file.path, changed)


def _changed_jobs(file: FileChange, base: Sequence[Job], head: Sequence[Job]) -> list[Job]:
    """The jobs at the head the file's patch changes (S-063-4): those holding an added line, or
    whose block at the base holds a removed one; every job for a change outside every job, an
    added or renamed file, or no patch; none for a job the head no longer has"""
    if file.status in EVERY_JOB or file.patch is None:
        return list(head)
    added, removed = _sides(file.patch)
    ids: set[str] = set()
    for lines, side in ((added, head), (removed, base)):
        for line in lines:
            job = next((j for j in side if j.holds(line)), None)
            if job is None:
                return list(head)
            ids.add(job.id)
    return [j for j in head if j.id in ids]


def _sides(patch: str) -> tuple[list[int], list[int]]:
    """The line numbers of the patch's added lines at the head and its removed lines at the base"""
    added: list[int] = []
    removed: list[int] = []
    old = new = 0
    for text in patch.splitlines():
        hunk = _SIDES.match(text)
        if hunk is not None:
            old, new = int(hunk.group(1)), int(hunk.group(2))
        elif text.startswith("+"):
            added.append(new)
            new += 1
        elif text.startswith("-"):
            removed.append(old)
            old += 1
        elif not text.startswith("\\"):  # "\ No newline at end of file"
            old += 1
            new += 1
    return added, removed


def _ran(job: Job, listed: Sequence[RunJob]) -> bool:
    """Whether the attempt ran the job and every leg of it succeeded: a job by its display name,
    a matrix leg `<name> (...)`, or a reusable workflow's job `<name> / ...`"""
    legs = [j for j in listed if j.name == job.name or j.name.startswith((f"{job.name} (", f"{job.name} / "))]
    return bool(legs) and all(leg.succeeded for leg in legs)


def _cover(found: _Found, runs: _Runs, path: str, changed: Sequence[Job]) -> None:
    """deploy-step for each changed job no named run covers, then why each named run that
    doesn't count doesn't: another repo, another workflow, another content, or no successful job"""
    uncovered = list(changed)
    missing: dict[str, list[ProofRun]] = {}  # by job id: the runs of this content that didn't run it
    why: list[str] = []
    for proof in runs.named:
        if proof.repo.lower() != runs.repo.lower():
            why.append(f"run {proof.run} is not in {runs.repo}")
            continue
        attempt = runs.attempt(proof)
        if attempt.path != path:
            why.append(f"run {proof.run} ran {attempt.path}")
            continue
        if runs.blob(attempt.head_sha, path) != runs.blob(runs.change.head, path):
            why.append(f"run {proof.run} ran another content of {path}")
            continue
        listed = runs.jobs(attempt)
        for job in list(uncovered):
            if _ran(job, listed):
                uncovered.remove(job)
            else:
                missing.setdefault(job.id, []).append(proof)
    if not uncovered:
        return
    for job in uncovered:
        found.add(Zone.DEPLOY_STEP, f"{path}: job {job.id} changed and no Proof: run ran it at this content", path)
    for reason in why:
        found.add(Zone.DEPLOY_STEP, reason, path)
    for job in uncovered:
        for proof in missing.get(job.id, []):
            found.add(Zone.DEPLOY_STEP, f"run {proof.run} has no successful job {job.name}", path)
