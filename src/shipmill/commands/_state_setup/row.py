"""A row of `state setup`: a part of the setup, the state it is in, and what is to do about it"""

from dataclasses import dataclass
from enum import StrEnum


class State(StrEnum):
    """Every state a row has, one block per part of the setup; the setup skill names the step for each"""

    RELEASE_MISSING = "RELEASE_MISSING"
    RELEASE_FOREIGN = "RELEASE_FOREIGN"
    RELEASE_OFF = "RELEASE_OFF"
    RELEASE_DRY_RUN = "RELEASE_DRY_RUN"
    RELEASE_READY = "RELEASE_READY"

    AGENTS_MISSING = "AGENTS_MISSING"
    AGENTS_NO_WRITE = "AGENTS_NO_WRITE"
    AGENTS_NO_APP = "AGENTS_NO_APP"
    AGENTS_NO_MODE = "AGENTS_NO_MODE"
    AGENTS_OK = "AGENTS_OK"
    AGENTS_UNPREFIXED = "AGENTS_UNPREFIXED"
    AUTONOMY_IMPLICIT = "AUTONOMY_IMPLICIT"

    IDENTITY_APP = "IDENTITY_APP"
    IDENTITY_HOST = "IDENTITY_HOST"
    IDENTITY_NONE = "IDENTITY_NONE"
    IDENTITY_UNCHOSEN = "IDENTITY_UNCHOSEN"

    PRODUCT_OK = "PRODUCT_OK"
    PRODUCT_LISTED = "PRODUCT_LISTED"
    PRODUCT_SIBLINGS = "PRODUCT_SIBLINGS"

    PLUGIN_OK = "PLUGIN_OK"
    PLUGIN_MISSING = "PLUGIN_MISSING"
    PLUGIN_COMMITTED = "PLUGIN_COMMITTED"
    PLUGIN_DISABLED = "PLUGIN_DISABLED"
    PLUGIN_OUTDATED = "PLUGIN_OUTDATED"
    PLUGIN_SHADOWING = "PLUGIN_SHADOWING"

    SKILL_SHADOWED = "SKILL_SHADOWED"
    SKILLS_OK = "SKILLS_OK"

    LABELS_MISSING = "LABELS_MISSING"
    LABELS_OK = "LABELS_OK"

    BRANCH_DELETE_ON = "BRANCH_DELETE_ON"
    BRANCH_DELETE_OFF = "BRANCH_DELETE_OFF"

    RUNNER_SHARED = "RUNNER_SHARED"
    CHANGELOG_RULES = "CHANGELOG_RULES"
    GATE_IN_TMP = "GATE_IN_TMP"


DONE = frozenset(
    {
        State.RELEASE_READY,
        State.AGENTS_OK,
        State.IDENTITY_APP,
        State.IDENTITY_HOST,
        State.IDENTITY_NONE,
        State.PRODUCT_OK,
        State.PLUGIN_OK,
        State.SKILLS_OK,
        State.LABELS_OK,
        State.BRANCH_DELETE_ON,
    }
)
"""The states with nothing left to do"""


@dataclass(frozen=True, slots=True)
class Row:
    """One row. A warning is for the person to know, and leaves the exit code alone"""

    state: State
    detail: str
    warning: bool = False

    @property
    def action(self) -> bool:
        return self.state not in DONE and not self.warning
