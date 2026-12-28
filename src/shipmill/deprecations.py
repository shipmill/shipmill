"""The config keys and readings shipmill deprecated and keeps alive (D-63, spec 047): each keeps
loading, and its entry names its replacement. `shipmill deprecations` reports from this catalogue
which repos still rely on one; `shipmill doctor` names a removed key by itself (spec 175). A key shipmill
refuses is another catalogue, `shipmill.refused` (D-64): nothing relies on it, as its config
fails to load"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.stage import StageKind
from shipmill.domain.release.version import Version
from shipmill.policy import Policy
from shipmill.policy.agents import Credit
from shipmill.policy.autonomy import Stage
from shipmill.policy.upgrade import UpgradeId

_ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DECIDER = "decider, a merge names who decided it in Co-authored-by"  # [agents] credit's and author's reading
_LAND = Stage(StageKind.LAND)


@dataclass(frozen=True, slots=True)
class DeprecationId:
    """A deprecation's id, lowercase words joined by '-', such as agents-prs"""

    value: str

    def __post_init__(self) -> None:
        if not _ID.match(self.value):
            raise ShipmillError(
                f"a deprecation id is lowercase words joined by '-', such as agents-prs; got {self.value!r}"
            )

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Deprecation:
    """A deprecated key or reading: what it is, the shipmill release that deprecated it, its
    replacement, the upgrade that migrates a config off it (None: none does), and doctor's row
    for its warning. warn reads a parsed config: the warning when the config relies on it,
    None when it doesn't"""

    id: DeprecationId
    subject: str  # the key or reading, as the config writes it: [agents] prs
    since: Version
    replacement: str
    upgrade: UpgradeId | None
    row: str  # the doctor row that carries its warning
    warn: Callable[[Policy], str | None]

    def relies(self, policy: Policy) -> bool:
        """Whether the config relies on it: sets the key, or is read the deprecated way"""
        return self.warn(policy) is not None


def _prs(policy: Policy) -> str | None:
    if policy.agents is None or policy.agents.prs is None:
        return None
    land = policy.autonomy.configured(_LAND)
    return (
        f"[agents] prs is deprecated and ignored: [autonomy] land ({land}) decides whether the gate works on"
        " open pull requests, under propose or act, not under observe; delete prs"
    )


# spec 040's words, which read land as act until #3490: "merge when green", or "land" as a word
_LANDS = re.compile(r"\b(?:merge\s+when\s+green|land)\b", re.IGNORECASE)


def _prompt_land(policy: Policy) -> str | None:
    """A config that relied on the ended reading: no agent stage set, and the words in its prompt"""
    if policy.agents is None or policy.autonomy.sets_agent_stage() or not _LANDS.search(policy.agents.prompt):
        return None
    level = policy.autonomy.configured(_LAND)
    return (
        f'{_LAND} is {level}: "merge when green" or "land" in [agents] prompt sets no level any more.'
        f' For the gate to merge, add {_LAND} = "act" to [autonomy]; to keep {level}, run'
        f" `{cli_command()} upgrade --apply agent-autonomy`"
    )


def _roadmap(policy: Policy) -> str | None:
    if policy.roadmap is None:
        return None
    return (
        "[roadmap] is deprecated (D-32) and read by nothing: the work-in-progress limit is [agents] wip;"
        " move wip there and delete [roadmap]"
    )


def _notices(policy: Policy) -> str | None:
    if policy.notices is None:
        return None
    return (
        "[notices] is deprecated (D-69, spec 021) and read by nothing: shipmill posts no notice on a fixed"
        " issue, and github-pr-triage's shipped.py --json reports which issues a release fixed; delete [notices]"
    )


def _credit(policy: Policy) -> str | None:
    agents = policy.agents
    if agents is None or agents.credit is None:
        return None
    if agents.author is not None:
        return (
            f'{DECIDER} ([agents] author = "{agents.author}", spec 051); [agents] author replaces [agents] credit, '
            "which is ignored: delete credit"
        )
    reading = f"{DECIDER} (spec 049)" if agents.credit is Credit.DECIDER else "off"
    return (
        f'{reading}; [agents] credit is deprecated (spec 051): set [agents] author = "app" instead, the same as '
        'credit = "decider", or, for a repo that wants no trailer, leave both unset'
    )


def _notify(policy: Policy) -> str | None:
    if policy.agents is None or policy.agents.notify is None:
        return None
    return (
        "[agents] notify is deprecated (D-161) and read by nothing: the gate sends no desktop notification;"
        " delete notify"
    )


def _remind_hours(policy: Policy) -> str | None:
    if policy.agents is None or policy.agents.remind_hours is None:
        return None
    return (
        "[agents] remind_hours is deprecated (D-161) and read by nothing: the gate sends no desktop notification"
        " to repeat; delete remind_hours"
    )


def _state_labels(policy: Policy) -> str | None:
    if policy.agents is None or policy.agents.state_labels is None:
        return None
    return (
        "[agents] state_labels is deprecated (D-154) and read by nothing: shipmill writes and reads no state"
        " labels (holder:, step:, zone:); delete state_labels"
    )


WAITING_ROW = "waiting"  # doctor's row for the keys of a session that waits on you (#2487)
STATE_LABELS_ROW = "state_labels"  # doctor's row for [agents] state_labels (spec 131)
AGENT_AUTONOMY = UpgradeId("agent-autonomy")
DROP_AGENTS_PRS = UpgradeId("drop-agents-prs")
DROP_ROADMAP = UpgradeId("drop-roadmap")
DROP_NOTICES = UpgradeId("drop-notices")
DROP_AGENTS_CREDIT = UpgradeId("drop-agents-credit")
DROP_AGENTS_NOTIFY = UpgradeId("drop-agents-notify")
DROP_AGENTS_REMIND_HOURS = UpgradeId("drop-agents-remind-hours")
DROP_AGENTS_STATE_LABELS = UpgradeId("drop-agents-state-labels")
CATALOGUE: tuple[Deprecation, ...] = (
    Deprecation(
        id=DeprecationId("agents-prs"),
        subject="[agents] prs",
        since=Version.parse("0.79.0"),  # #662
        replacement="[autonomy] land",
        upgrade=DROP_AGENTS_PRS,  # S-047-20: agent-autonomy leaves prs in place
        row="autonomy",
        warn=_prs,
    ),
    Deprecation(
        id=DeprecationId("agents-prompt-land"),
        subject='[agents] prompt says "merge when green" or "land", with no level in [autonomy]',
        since=Version.parse("0.78.0"),  # #661
        replacement="[autonomy] land",
        upgrade=AGENT_AUTONOMY,
        row="autonomy",
        warn=_prompt_land,
    ),
    Deprecation(
        id=DeprecationId("roadmap"),
        subject="[roadmap]",
        since=Version.parse("0.50.0"),  # #377, D-32
        replacement="[agents] wip",
        upgrade=DROP_ROADMAP,
        row="roadmap",
        warn=_roadmap,
    ),
    Deprecation(
        id=DeprecationId("notices"),
        subject="[notices]",
        since=Version.parse("0.116.0"),  # #921, D-69
        replacement="shipped.py --json, read by a layer outside shipmill's core",
        upgrade=DROP_NOTICES,  # S-169-10, with the four below
        row="notices",
        warn=_notices,
    ),
    Deprecation(
        id=DeprecationId("agents-credit"),
        subject="[agents] credit",
        since=Version.parse("0.102.0"),  # #863, spec 051
        replacement="[agents] author",
        upgrade=DROP_AGENTS_CREDIT,
        row="credit",
        warn=_credit,
    ),
    Deprecation(
        id=DeprecationId("agents-notify"),
        subject="[agents] notify",
        since=Version.parse("0.286.0"),  # #2487, D-161
        replacement="nothing: the gate sends no desktop notification",
        upgrade=DROP_AGENTS_NOTIFY,
        row=WAITING_ROW,
        warn=_notify,
    ),
    Deprecation(
        id=DeprecationId("agents-remind-hours"),
        subject="[agents] remind_hours",
        since=Version.parse("0.286.0"),  # #2487, D-161
        replacement="nothing: the gate sends no desktop notification",
        upgrade=DROP_AGENTS_REMIND_HOURS,
        row=WAITING_ROW,
        warn=_remind_hours,
    ),
    Deprecation(
        id=DeprecationId("agents-state-labels"),
        subject="[agents] state_labels",
        since=Version.parse("0.290.0"),  # #2419, D-154, spec 131
        replacement="nothing: shipmill writes and reads no state labels",
        upgrade=DROP_AGENTS_STATE_LABELS,
        row=STATE_LABELS_ROW,
        warn=_state_labels,
    ),
)


def find(deprecation_id: DeprecationId) -> Deprecation:
    for deprecation in CATALOGUE:
        if deprecation.id == deprecation_id:
            return deprecation
    known = ", ".join(str(d.id) for d in CATALOGUE)
    raise ShipmillError(f"unknown deprecation {deprecation_id}; known: {known}")


def relied_on(policy: Policy) -> tuple[Deprecation, ...]:
    """The catalogue's entries the parsed config relies on, in the catalogue's order"""
    return tuple(d for d in CATALOGUE if d.relies(policy))


def warnings(policy: Policy, row: str) -> tuple[str, ...]:
    """The warnings of the entries the config relies on whose doctor row is row"""
    found = (d.warn(policy) for d in CATALOGUE if d.row == row)
    return tuple(w for w in found if w is not None)
