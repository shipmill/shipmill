"""Spec 128: one registry of every label shipmill reads or writes.

Each `Label` record names a label (or a prefix whose names it covers, or the config key that
names it), says what an item carrying it is, who writes it and who reads it, whether
`docs/install.md` names it to users, the color and description it is created with, the
descriptions a released shipmill gave it before, when a repository wants it, and whether it is
deprecated (D-63). The records follow the spec's survey of main ("What is on main today"), and
`rollout:high` and `full-ci` are records too, as examples of a repository's own labels.

Every module in `src/shipmill/` that names a label takes its name, color and description from
here (S-128-2): the names below, `HOLDER_SAYS` and `STEP_SAYS` for the state labels, and
`description` and `look` for what a writer creates a label with. This module imports nothing of
shipmill's, so any module may import it.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from enum import StrEnum

DESCRIPTION_LIMIT = 100  # GitHub's limit on a label's description, in characters
NAME_LIMIT = 50  # GitHub's limit on a label's name, in characters
_COLOR = re.compile(r"[0-9a-f]{6}")
_SECTION = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*")
_KEY = re.compile(r"[a-z][a-z0-9_]*")
_SPEC = re.compile(r"[0-9]{3}")
_PLACEHOLDER = re.compile(r"\{[^}]*\}")  # the one placeholder of a prefix's description pattern

# The names the code reads and writes, each the name of its record below
POSTPONED = "postponed"
BLOCKED = "blocked"
TEXT_WAIT = "text-wait"
HOLD = "shipmill-hold"
BLOCKER = "release-blocker"  # [gates] blocker_label's default
NEEDS_DECISION = "needs-decision"
DECIDED = "decided"
HUMAN = "human"
ROLE = "role:"
UPSTREAM = "upstream"
UPGRADE = "shipmill-upgrade"
UPGRADE_LATER = "shipmill-upgrade-later"
DIRECTION = "shipmill-direction"
PROPOSAL = "shipmill-proposal"
PERMISSION = "shipmill-permission"
READY = "shipmill-ready"
EXPEDITE = "expedite"
FIXED_DATE = "fixed-date"
OPPORTUNITY = "opportunity"
PLANNED = "planned"
GOAL_PLAN = "goal-plan"
GOAL_PROPOSAL = "goal-proposal"
GOAL_REVIEW = "goal-review"
PROJECT = "project"
FOCUS = "focus"
HELD = "held"
RULE_PROPOSAL = "rule-proposal"
INCIDENT = "incident"  # [operate] incident_label's default
QUEUED = "land-queued"  # [land.window] queued_label's default
REVERT = "revert"
HOLDER, STEP, ZONE = "holder:", "step:", "zone:"


class WriterKind(StrEnum):
    """Who puts a label on an item: shipmill's code, a session following a skill's prose, or a
    person"""

    CODE = "code"
    SESSION = "session"
    PERSON = "person"


class Wanted(StrEnum):
    """When a repository wants the label to exist"""

    ALWAYS = "always"
    AGENTS = "with [agents]"
    APP_ID = "with [agents] app_id"
    LAND_WINDOW = "with [land.window]"
    REVERT = "with [autonomy] revert above observe"
    BY_WRITER = "by its writer"
    NEVER = "never"


@dataclass(frozen=True, slots=True)
class LabelName:
    """A label's name as GitHub holds it: 1 to 50 characters, no surrounding whitespace"""

    value: str

    def __post_init__(self) -> None:
        if not self.value or self.value != self.value.strip() or len(self.value) > NAME_LIMIT:
            raise ValueError(f"{self.value!r} is no label name: 1 to {NAME_LIMIT} characters, no surrounding spaces")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Prefix:
    """The start every name of a label group shares, ending with a colon (`role:`)"""

    value: str

    def __post_init__(self) -> None:
        if not self.value.endswith(":") or len(self.value) < 2 or self.value != self.value.strip():
            raise ValueError(f"{self.value!r} is no label prefix: a name start ending with ':'")

    def covers(self, name: str) -> bool:
        """Whether the name is one of the group's, compared as GitHub compares names: ignoring case"""
        return name.lower().startswith(self.value.lower()) and len(name) > len(self.value)

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class ConfigKey:
    """A key of `.github/shipmill.toml` that names the label (D-4), with the name it takes
    without the key, or None for a repository's own names"""

    section: str
    key: str
    default: LabelName | None

    def __post_init__(self) -> None:
        if not _SECTION.fullmatch(self.section) or not _KEY.fullmatch(self.key):
            raise ValueError(f"[{self.section}] {self.key} is no config key")

    def __str__(self) -> str:
        return f"[{self.section}] {self.key}"


type Identity = LabelName | Prefix | ConfigKey


@dataclass(frozen=True, slots=True)
class Color:
    """A label's color: six lowercase hex digits, without the `#`"""

    value: str

    def __post_init__(self) -> None:
        if not _COLOR.fullmatch(self.value):
            raise ValueError(f"{self.value!r} is no label color: six lowercase hex digits")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Description:
    """A label's description, at most GitHub's 100 characters; for a prefix, the pattern its
    names' descriptions follow"""

    value: str

    def __post_init__(self) -> None:
        if not self.value or self.value != self.value.strip() or len(self.value) > DESCRIPTION_LIMIT:
            raise ValueError(
                f"{self.value!r} is no label description: 1 to {DESCRIPTION_LIMIT} characters, no surrounding spaces"
            )

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Writer:
    """Who writes the label and where: the modules, scripts or skills. No kinds means nothing
    writes it today"""

    kinds: frozenset[WriterKind]
    by: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.kinds and self.by:
            raise ValueError(f"a label nothing writes names no writer: {self.by}")


NOBODY = Writer(frozenset(), ())


@dataclass(frozen=True, slots=True)
class Deprecation:
    """The spec and issue that deprecated a label (D-63)"""

    spec: str
    issue: int

    def __post_init__(self) -> None:
        if not _SPEC.fullmatch(self.spec) or self.issue < 1:
            raise ValueError(f"spec {self.spec!r}, issue {self.issue} is no deprecation")


@dataclass(frozen=True, slots=True)
class Label:
    """One label shipmill reads or writes (spec 128, "The registry")"""

    identity: Identity
    meaning: str
    writer: Writer
    readers: tuple[str, ...]
    public: bool
    color: Color
    description: Description
    wanted: Wanted
    former: tuple[Description, ...] = ()
    deprecated: Deprecation | None = None
    example: bool = False

    def __post_init__(self) -> None:
        if not self.meaning.strip():
            raise ValueError(f"{self.identity}: a label's meaning is one sentence, not empty")
        if self.description in self.former:
            raise ValueError(f"{self.identity}: its description is listed as a former one")
        if self.example and self.wanted is not Wanted.NEVER:
            raise ValueError(f"{self.identity}: an example name is never wanted")

    @property
    def names(self) -> tuple[str, ...]:
        """The names the record holds outright: its name, or its config key's default"""
        if isinstance(self.identity, LabelName):
            return (self.identity.value,)
        if isinstance(self.identity, ConfigKey) and self.identity.default is not None:
            return (self.identity.default.value,)
        return ()


@dataclass(frozen=True, slots=True)
class Registry:
    """Every label record, looked up by name, prefix or config key; two records never claim
    the same name, prefix or key"""

    labels: tuple[Label, ...]
    _by_name: dict[str, Label] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        by_name: dict[str, Label] = {}
        seen: set[str] = set()
        for label in self.labels:
            if not isinstance(label.identity, LabelName):
                claimed = str(label.identity).lower() if isinstance(label.identity, Prefix) else str(label.identity)
                if claimed in seen:
                    raise ValueError(f"{claimed} has two records")
                seen.add(claimed)
            for name in label.names:
                if name.lower() in by_name:  # GitHub compares label names case-insensitively
                    raise ValueError(f"{name} has two records")
                by_name[name.lower()] = label
        object.__setattr__(self, "_by_name", by_name)

    def __iter__(self) -> Iterator[Label]:
        return iter(self.labels)

    def __len__(self) -> int:
        return len(self.labels)

    def by_name(self, name: str) -> Label:
        """The record holding this name outright, or its config key's default; KeyError when none"""
        found = self._by_name.get(name.lower())
        if found is None:
            raise KeyError(f"no label record holds the name {name!r}")
        return found

    def by_prefix(self, prefix: str) -> Label:
        """The record of a prefix (`role:`); KeyError when none"""
        for label in self.labels:
            if isinstance(label.identity, Prefix) and label.identity.value.lower() == prefix.lower():
                return label
        raise KeyError(f"no label record has the prefix {prefix!r}")

    def by_key(self, section: str, key: str) -> Label:
        """The record a config key names (`by_key("gates", "blocker_label")`); KeyError when none"""
        for label in self.labels:
            if isinstance(label.identity, ConfigKey) and (label.identity.section, label.identity.key) == (section, key):
                return label
        raise KeyError(f"no label record has the config key [{section}] {key}")

    def covering(self, name: str) -> Label | None:
        """The record that covers a name: by the name or a config key's default first, then by
        a prefix; None when no record does"""
        found = self._by_name.get(name.lower())
        if found is not None:
            return found
        return next(
            (label for label in self.labels if isinstance(label.identity, Prefix) and label.identity.covers(name)),
            None,
        )


def _writer(kinds: Iterable[WriterKind], *by: str) -> Writer:
    return Writer(frozenset(kinds), by)


C, S, P = WriterKind.CODE, WriterKind.SESSION, WriterKind.PERSON
WRITTEN = "written by shipmill"  # the state labels' descriptions end with it (S-117-9)

REGISTRY = Registry(
    (
        Label(
            LabelName(POSTPONED),
            "Triage decided not now and revisits the item after the next stable release.",
            _writer([S], "github-issue-triage"),
            ("triage_state.py (--postponed-label)", "chains.py", "intake_state.py", "item_status.py"),
            public=True,
            color=Color("c5def5"),
            description=Description("Triage decided not now; revisited after the next stable release"),
            wanted=Wanted.ALWAYS,
        ),
        Label(
            LabelName(BLOCKED),
            "The item waits on another issue, here or upstream.",
            _writer([P, S], "github-issue-triage"),
            ("triage_state.py (BLOCKED)",),
            public=True,
            color=Color("fbca04"),
            description=Description("Waits on another issue, here or upstream"),
            wanted=Wanted.ALWAYS,
        ),
        Label(
            LabelName(TEXT_WAIT),
            "An open issue with a Depends on line no blocked-by relation records (spec 126).",
            _writer([C], "chains.py link and unlink", "link.py (shipmill link --migrate)"),
            ("label_waits.py", "doctor.py", "link.py", "chains.py"),
            public=True,
            color=Color("c2e0c6"),
            description=Description(f"A Depends on line no blocked-by relation records ({WRITTEN})"),
            wanted=Wanted.ALWAYS,
        ),
        Label(
            LabelName(HOLD),
            "While an issue carrying it is open, no lane releases except a hotfix started by hand.",
            _writer([P]),
            ("autonomy.py", "the planner", "operate.py", "milestones.py", "pr_gate.py", "watch_state.py", "doctor.py"),
            public=True,
            color=Color("000000"),
            description=Description("While open, no lane releases except a hotfix started by hand"),
            wanted=Wanted.ALWAYS,
        ),
        Label(
            ConfigKey("gates", "blocker_label", LabelName(BLOCKER)),
            "While an issue carrying it is open, it holds the release lanes the policy names.",
            _writer([P]),
            ("the planner", "triage_state.py (--hold-label)", "metrics.py", "intake_state.py (skip)"),
            public=True,
            color=Color("b60205"),
            description=Description("Holds the release lanes the policy names until closed"),
            wanted=Wanted.ALWAYS,
        ),
        Label(
            LabelName(NEEDS_DECISION),
            "A shipmill session asked a question on the item and waits for a reply.",
            _writer([S, C], "github-issue-triage", "moves.py (removes)", "decision_label.py (guards)"),
            (
                "answer.py",
                "app_gh.py",
                "decision_label.py",
                "triage_state.py",
                "pr_gate.py",
                "retro.py",
                "queue",
                "status",
            ),
            public=True,
            color=Color("d876e3"),
            description=Description("A shipmill session asked a question here; waits for a reply"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(DECIDED),
            "A shipmill session decided on the item without waiting, and the maintainer may veto it.",
            _writer([S], "github-issue-triage needs-decision.md"),
            ("triage_state.py", "watch_state.py", "doctor.py"),
            public=False,
            color=Color("bfd4f2"),
            description=Description("A shipmill session decided here without waiting; the maintainer may veto it"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(HUMAN),
            "A person's item, the legacy label read as role:maintainer (spec 036).",
            NOBODY,
            ("walk.py", "chains.py", "triage_state.py", "intake_state.py"),
            public=True,
            color=Color("0e8a16"),
            description=Description("A person's item: its assignees do it, and a shipmill session hands it off"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            Prefix(ROLE),
            "A step for a role's people, role:maintainer or a role [agents.roles] defines.",
            _writer([S, C], "github-issue-triage", "permission_notice.py (role:maintainer)"),
            ("walk.py", "handoff_close.py", "chains.py", "triage_state.py", "intake_state.py"),
            public=True,
            color=Color("0e8a16"),
            description=Description("A step for the {name} role: its people do it"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(UPSTREAM),
            "A report of a fault another repository owns, which the coordinator or the maintainer routes.",
            _writer([S], "github-issue-triage", "github-issue-resolve"),
            ("triage_state.py", "upstream_state.py", "chains.py", "fleet.py", "item_status.py"),
            public=False,
            color=Color("5319e7"),
            description=Description("A report for another repo: the product's coordinator or the maintainer routes it"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(UPGRADE),
            "An issue shipmill opened proposing a config upgrade for the maintainer to decide.",
            _writer([C], "the upgrade workflow", "upgrades.py through github.py"),
            ("triage_state.py", "doctor.py"),
            public=True,
            color=Color("c5def5"),
            description=Description("Opened by shipmill: a config upgrade waiting for the maintainer's decision"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(UPGRADE_LATER),
            "A config upgrade the maintainer put off until a newer shipmill changes it.",
            _writer([S], "github-ship-watch"),
            ("github.py", "watch_state.py"),
            public=False,
            color=Color("ededed"),
            description=Description("A config upgrade the maintainer put off until shipmill changes it"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(DIRECTION),
            "shipmill's question for the product's missing direction.",
            _writer([S], "github-ship-watch"),
            ("triage_state.py",),
            public=False,
            color=Color("1d76db"),
            description=Description("shipmill's question for the product's direction"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(PROPOSAL),
            "An issue shipmill opened proposing a release or a deploy that waits for a person.",
            _writer([C], "propose.py through github.py"),
            ("watch_state.py", "intake_state.py (skip)"),
            public=False,
            color=Color("1d76db"),
            description=Description("Opened by shipmill: a release or deploy waiting for a person"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(PERMISSION),
            "The App's owner's item for a permission a release added, to grant and accept on the installation.",
            _writer([C], "permission_notice.py"),
            ("permission_notice.py",),
            public=True,
            color=Color("d93f0b"),
            description=Description("A permission the App's owner grants and accepts on its installation"),
            wanted=Wanted.APP_ID,
        ),
        Label(
            LabelName(READY),
            'A pull request a session found ready under land = "propose", which a person may merge.',
            _writer([S], "github-pr-triage"),
            ("status.py", "item_status.py", "watch_state.py", "fleet.py"),
            public=False,
            color=Color("0e8a16"),
            description=Description("Reviewed and green; a person may merge it"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(EXPEDITE),
            "A class of service: the maintainer chose to expedite this accepted outcome.",
            _writer([P]),
            ("github.py", "the walk's order", "triage_state.py", "watch_state.py"),
            public=False,
            color=Color("b60205"),
            description=Description("Class of service: the maintainer chose to expedite this accepted outcome"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(FIXED_DATE),
            "A class of service: this accepted outcome is due by its milestone's due date.",
            _writer([P]),
            ("github.py", "the walk's order", "triage_state.py", "watch_state.py"),
            public=False,
            color=Color("fbca04"),
            description=Description("Class of service: this accepted outcome is due by its milestone's due date"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(OPPORTUNITY),
            "A user outcome product intake grouped, waiting for the maintainer to accept or decline.",
            _writer([S], "product-intake"),
            ("answer.py", "moves.py", "github.py", "triage_state.py", "watch_state.py"),
            public=False,
            color=Color("0e8a16"),
            description=Description("A user outcome waiting for the maintainer to accept or decline"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(PLANNED),
            "An opportunity the maintainer accepted, which goes through the spec gate.",
            _writer([P, C], "moves.py"),
            ("answer.py", "github.py", "triage_state.py", "watch_state.py"),
            public=False,
            color=Color("1d76db"),
            description=Description("Accepted opportunity, goes through the spec gate"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            LabelName(GOAL_PLAN),
            "A goal's plan of work, or the maintainer's request for one.",
            _writer([S], "product-intake"),
            ("answer.py", "chains.py", "triage_state.py", "intake_state.py", "watch_state.py"),
            public=False,
            color=Color("5319e7"),
            description=Description("A goal's plan of work, or the maintainer's request for one"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(GOAL_PROPOSAL),
            "A proposed goal that waits for the maintainer to accept or decline it.",
            _writer([S], "product-intake"),
            ("triage_state.py", "intake_state.py", "watch_state.py", "item_status.py"),
            public=False,
            color=Color("1d76db"),
            description=Description("A proposed goal waiting for the maintainer to accept or decline"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(GOAL_REVIEW),
            "A goal past its horizon, waiting for the maintainer's review.",
            _writer([S], "product-intake"),
            ("triage_state.py", "intake_state.py", "watch_state.py", "item_status.py"),
            public=False,
            color=Color("fbca04"),
            description=Description("A goal past its horizon, waiting for the maintainer's review"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(PROJECT),
            "A project head the maintainer added (spec 106).",
            _writer([C], "moves.py"),
            ("answer.py", "triage_state.py", "intake_state.py"),
            public=False,
            color=Color("5319e7"),
            description=Description("A project head the maintainer added (spec 106)"),
            wanted=Wanted.BY_WRITER,
            former=(Description("A project's head issue (spec 106)"),),
        ),
        Label(
            LabelName(FOCUS),
            "A project head the maintainer put in focus (spec 108).",
            _writer([C], "moves.py"),
            ("answer.py", "triage_state.py", "intake_state.py"),
            public=False,
            color=Color("fbca04"),
            description=Description("A project head the maintainer put in focus (spec 108)"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(HELD),
            "A project head the maintainer put on hold (spec 108).",
            _writer([C], "moves.py"),
            ("answer.py", "triage_state.py", "intake_state.py"),
            public=False,
            color=Color("d93f0b"),
            description=Description("A project head the maintainer put on hold (spec 108)"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName(RULE_PROPOSAL),
            "A rule or check the weekly retro proposes for a recurring review finding.",
            _writer([S], "github-ship-watch (the weekly retro)"),
            ("retro.py",),
            public=False,
            color=Color("c5def5"),
            description=Description("A rule or check the weekly retro proposes for a recurring review finding"),
            wanted=Wanted.AGENTS,
        ),
        Label(
            ConfigKey("operate", "incident_label", LabelName(INCIDENT)),
            "An environment's incident shipmill operate opened; it holds the blocker lanes while open.",
            _writer([C, P], "operate.py through github.py"),
            ("gate.py", "pr_gate.py", "triage_state.py", "watch_state.py", "intake_state.py (skip)"),
            public=False,
            color=Color("b60205"),
            description=Description("Opened by shipmill; holds releases while open"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            ConfigKey("land.window", "queued_label", LabelName(QUEUED)),
            "A held pull request queued for the land window, which merges once the window allows.",
            _writer([C], "pr_gate.py (QUEUED)"),
            ("land_window.py", "watch_state.py"),
            public=False,
            color=Color("fef2c0"),
            description=Description("A held pull request queued for the land window; it merges once the window allows"),
            wanted=Wanted.LAND_WINDOW,
        ),
        Label(
            LabelName(REVERT),
            "The pull request shipmill revert opens to back out merges that turned the default branch red.",
            _writer([C], "revert.py"),
            ("revert.py",),
            public=False,
            color=Color("b60205"),
            description=Description("Backs out merges that turned the default branch red (spec 079)"),
            wanted=Wanted.REVERT,
            former=(Description("Backs out the merge that turned the default branch red"),),
        ),
        Label(
            Prefix(HOLDER),
            "Who holds an open item in queue's terms, one of the holders item_status.py defines.",
            _writer([C], "state_labels.py"),
            ("queue", "status --summary", "item_list.py"),
            public=True,
            color=Color("1d76db"),
            description=Description(f"{{holder says}} ({WRITTEN})"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            Prefix(STEP),
            "The kind of an open item's next step, one of the steps item_status.py defines.",
            _writer([C], "state_labels.py"),
            ("queue", "status --summary", "item_list.py"),
            public=True,
            color=Color("5319e7"),
            description=Description(f"{{step says}} ({WRITTEN})"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            Prefix(ZONE),
            "The zone of an open item's needs-decision question (D-130).",
            _writer([C], "state_labels.py"),
            ("queue", "status --summary", "item_list.py"),
            public=True,
            color=Color("fbca04"),
            description=Description(f"Its open question's zone: {{zone}} ({WRITTEN})"),
            wanted=Wanted.BY_WRITER,
        ),
        Label(
            LabelName("bug"),
            "GitHub's default label for something that isn't working; product intake skips it as feedback.",
            _writer([S, P], "product-intake"),
            ("intake_state.py (skips feedback)",),
            public=False,
            color=Color("d73a4a"),
            description=Description("Something isn't working"),
            wanted=Wanted.NEVER,
        ),
        Label(
            LabelName("duplicate"),
            "GitHub's default label for an issue or pull request that already exists.",
            _writer([S, P], "product-intake"),
            ("intake_state.py",),
            public=False,
            color=Color("cfd3d7"),
            description=Description("This issue or pull request already exists"),
            wanted=Wanted.NEVER,
        ),
        Label(
            LabelName("roadmap"),
            "A repository's tracking issue for its roadmap, which product intake never reads as feedback.",
            NOBODY,
            ("intake_state.py (skip)",),
            public=False,
            color=Color("ededed"),
            description=Description("A roadmap tracking issue, never product feedback"),
            wanted=Wanted.NEVER,
        ),
        Label(
            LabelName("milestone-proposal"),
            "A proposed milestone, which product intake never reads as feedback.",
            NOBODY,
            ("intake_state.py (skip)",),
            public=False,
            color=Color("ededed"),
            description=Description("A proposed milestone, never product feedback"),
            wanted=Wanted.NEVER,
        ),
        Label(
            ConfigKey("land.window", "labels", None),
            "A repository's own label whose pull requests the land window holds.",
            _writer([P]),
            ("land_window.py", "pr_gate.py"),
            public=False,
            color=Color("ededed"),
            description=Description("A repository's own label that the land window holds"),
            wanted=Wanted.NEVER,
        ),
        Label(
            ConfigKey("land.window", "bypass_labels", None),
            "A repository's own label whose pull requests land without waiting for the land window.",
            _writer([P]),
            ("land_window.py", "pr_gate.py"),
            public=False,
            color=Color("ededed"),
            description=Description("A repository's own label that lands without waiting for the land window"),
            wanted=Wanted.NEVER,
        ),
        Label(
            LabelName("rollout:high"),
            "An example of a repository's own label the skills' prose names, a held class for the land window.",
            _writer([P]),
            ("the skills' prose, as an example",),
            public=False,
            color=Color("ededed"),
            description=Description("Example: a repository's own label for a high-risk rollout"),
            wanted=Wanted.NEVER,
            example=True,
        ),
        Label(
            LabelName("full-ci"),
            "An example of a repository's own label the skills' prose names, one that starts the full CI.",
            _writer([P]),
            ("the skills' prose, as an example",),
            public=False,
            color=Color("ededed"),
            description=Description("Example: a repository's own label that runs the full CI"),
            wanted=Wanted.NEVER,
            example=True,
        ),
    )
)

# What a holder: or step: label says before "(written by shipmill)", keyed by the holder and step
# values item_status.py defines (triage_states.py's Holder and Step); strings, so this module
# imports nothing of shipmill's
HOLDER_SAYS: dict[str, str] = {
    "maintainer": "Waits on the maintainer",
    "agent": "An agent takes it",
    "attention": "Needs attention: the gate's record holds it",
    "people": "Waits on people",
    "elsewhere": "Waits elsewhere",
    "postponed": "Postponed",
    "nobody": "Waits on nobody: an event moves it",
}
STEP_SAYS: dict[str, str] = {
    "decide": "Next step: the maintainer answers a question or settles it",
    "accept": "Next step: the maintainer accepts, declines or edits a proposal",
    "land": "Next step: its pull request moves to its merge",
    "build": "Next step: an agent builds it",
    "intake": "Next step: a product intake pass",
    "triage": "Next step: a triage pass",
    "person": "Next step: a person's step",
}


def record(name: str) -> Label:
    """The record covering a name, by the name, a config key's default, or a prefix; KeyError
    when none does"""
    found = REGISTRY.covering(name)
    if found is None:
        raise KeyError(f"no label record covers {name!r}")
    return found


def description(name: str) -> str:
    """The description shipmill creates the label with: its record's, or for a name a prefix
    covers, the prefix's pattern filled in (`role:maintainer`: "A step for the maintainer role:
    its people do it"; `holder:agent`: HOLDER_SAYS's "An agent takes it"); KeyError for a name
    no record covers, or a holder or step none of item_status.py's"""
    label = record(name)
    if not isinstance(label.identity, Prefix):
        return label.description.value
    rest = name[len(label.identity.value) :]
    says = {HOLDER: HOLDER_SAYS, STEP: STEP_SAYS}.get(label.identity.value)
    filled = rest if says is None else says[rest]
    return _PLACEHOLDER.sub(lambda _: filled, label.description.value, count=1)


def color(name: str) -> str:
    """The color shipmill creates the label with, its record's; KeyError for a name no record
    covers"""
    return record(name).color.value


def look(name: str) -> tuple[str, str]:
    """The label's (color, description), as a writer creates it in a repository that lacks it"""
    return color(name), description(name)


if __name__ == "__main__":  # `python -m shipmill.label_registry docs` (spec 128, S-128-9)
    from shipmill.label_docs import main

    raise SystemExit(main())
