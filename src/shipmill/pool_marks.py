"""The pool review's markers and the two asks filed beside the pool's work, as every reader reads
them (#2960, spec 160 part 3d): the `pool-review`, `pool-run`, `pool-state`, `base-red` and
`rule-proposal` kinds of `model.MARKS`, read through `marker_text.opening` and written through
`marker_text.render`.

The pool review (spec 145) writes its record issue opening with the `pool-review` pair, and each
run comment opening with the `pool-run` pair, its time to the minute and its seconds `00` (D14),
then the `pool-state` pair: the digests of the open items and of the direction the run read, no
`direction` for a repo with none. Only `shipmill pool` writes them (WRITER_BY_OPERATION passes
them on its POOL_PAIRS route alone).

A session writes the other two from the skills' templates, through `shipmill marker render`
(D1): a base-red ask's body opens with `base-red branch=<branch>` (spec 079), a rule proposal's
with `rule-proposal pulls=<N,M> place=<word>` (spec 077, D15). A rule proposal's body is checked
as a file before it is filed, with no agent marker yet, so its reader marks it as `shipmill gh`
will (`agent_marker.marked`) before reading it.

Each kind counts only as the first of a text's opening pairs, and `pool-state` only among a run
comment's opening pairs. A text without the agent marker is a person's prose and holds none; a
text whose first opening pair is malformed or of another kind is none of these. Whether the App
wrote the text stays each reader's own check. A legacy spelling is unread (D-199): the duplicate
a lookup then files beside it once is accepted (D3).
"""

import datetime as dt
from dataclasses import dataclass

from shipmill import agent_marker, marker_text
from shipmill.errors import ReleaseError
from shipmill.model import MARKS, KeyType, Malformed, Marker, Token

RECORD_KIND = "pool-review"
RUN_KIND = "pool-run"
STATE_KIND = "pool-state"
BASE_RED_KIND = "base-red"
RULE_KIND = "rule-proposal"
POOL_KINDS = (RECORD_KIND, RUN_KIND, STATE_KIND)
KINDS = (*POOL_KINDS, BASE_RED_KIND, RULE_KIND)
# These kinds hold no item ref, so no repo shows in their pairs; the codec asks for one all the
# same, and the writers and the readers give it this one
REPO = "shipmill/shipmill"
_PLACE = MARKS[RULE_KIND].key("place")
if _PLACE is None:
    raise ReleaseError(f"model.MARKS gives {RULE_KIND} no place key")
PLACES = _PLACE.words  # lint, type, import, test, prose: where a rule goes (D15)


def _pair(marker: Marker) -> str:
    return "\n".join(marker_text.render(marker))


def _first(body: str) -> Marker | Malformed | None:
    found = marker_text.opening(body, REPO)
    return found[0] if found else None


def _opening(body: str, kind: str) -> Marker | None:
    first = _first(body)
    return first if isinstance(first, Marker) and first.kind == kind else None


def _token(marker: Marker, key: str) -> str:
    value = marker.values[key]
    if not isinstance(value, Token):
        raise ReleaseError(f"{marker.kind}'s key {key} holds no token: {value!r}")
    return value.text


def _digest(text: str | None) -> None:
    if text is not None:
        Token(KeyType.DIGEST, text)  # raises naming the text that is no digest


# -- the pool review's record and runs ----------------------------------------------------------


def record_pair() -> str:
    """The pair the pool review's record issue opens with"""
    return _pair(Marker.of(RECORD_KIND, REPO))


def is_record(body: str) -> bool:
    """Whether a body opens with the `pool-review` pair: the pool review's record"""
    return _opening(body, RECORD_KIND) is not None


def minute(at: dt.datetime) -> dt.datetime:
    """A run's time: UTC, to the minute"""
    return at.astimezone(dt.UTC).replace(second=0, microsecond=0)


@dataclass(frozen=True, slots=True)
class Run:
    """What a run comment's opening pairs say: the run's time, to the minute, and the digests of
    the open items and of the direction it ran on; open None with no `pool-state` pair, direction
    None for a repo with no direction or with no `pool-state` pair"""

    at: dt.datetime
    open: str | None = None
    direction: str | None = None

    def __post_init__(self) -> None:
        if self.at.tzinfo is None or self.at != minute(self.at):
            raise ReleaseError(f"a pool run's time is a UTC minute, got {self.at!r}")
        _digest(self.open)
        _digest(self.direction)
        if self.open is None and self.direction is not None:
            raise ReleaseError("a pool run's direction digest comes with its open digest")


def run_pairs(run: Run) -> str:
    """The pairs a run comment opens with: the run's time, then the digests it ran on"""
    if run.open is None:
        raise ReleaseError("a pool run comment names the open items' digest it ran on")
    state = {"open": run.open} | ({} if run.direction is None else {"direction": run.direction})
    return "\n".join((_pair(Marker.of(RUN_KIND, REPO, at=run.at)), _pair(Marker.of(STATE_KIND, REPO, **state))))


def run(body: str) -> Run | None:
    """The run a comment's body is: its `pool-run` pair opens it, with the first well-formed
    `pool-state` pair among its opening pairs; None for no run"""
    first = _opening(body, RUN_KIND)
    if first is None:
        return None
    at = first.values["at"]
    if not isinstance(at, dt.datetime):
        raise ReleaseError(f"{RUN_KIND}'s key at holds no time: {at!r}")
    opening = [m for m in marker_text.opening(body, REPO)[1:] if isinstance(m, Marker) and m.kind == STATE_KIND]
    if not opening:
        return Run(minute(at))
    state = opening[0]
    direction = _token(state, "direction") if "direction" in state.values else None
    return Run(minute(at), _token(state, "open"), direction)


# -- the asks: a red base branch and a rule proposal ------------------------------------------


def base_red(body: str) -> str | None:
    """The branch a base-red ask names, its body opening with the `base-red` pair; None for none"""
    first = _opening(body, BASE_RED_KIND)
    return None if first is None else _token(first, "branch")


@dataclass(frozen=True, slots=True)
class RuleProposal:
    """What a rule proposal's opening pair says: the pull requests its finding was raised on, in
    the order named, and the place its rule goes, one of the registry's words"""

    pulls: tuple[int, ...]
    place: str

    def __post_init__(self) -> None:
        if not self.pulls or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.pulls):
            raise ReleaseError(f"a rule proposal names pull requests by number, got {self.pulls!r}")
        if self.place not in PLACES:
            raise ReleaseError(f"a rule proposal's place is one of {', '.join(PLACES)}, got {self.place!r}")


def _rule(marker: Marker) -> RuleProposal:
    pulls = marker.values["pulls"]
    numbers = tuple(n for n in pulls if isinstance(n, int)) if isinstance(pulls, tuple) else ()
    if not isinstance(pulls, tuple) or len(numbers) != len(pulls):
        raise ReleaseError(f"{RULE_KIND}'s key pulls holds no numbers: {pulls!r}")
    return RuleProposal(numbers, _token(marker, "place"))


def rule_proposal(body: str) -> RuleProposal | None:
    """The rule proposal an issue's body is, its body opening with the `rule-proposal` pair; None
    for none"""
    first = _opening(body, RULE_KIND)
    return None if first is None else _rule(first)


def proposal_file(text: str) -> RuleProposal | Malformed | None:
    """A rule proposal's body file as it will read once filed, marked as `shipmill gh` marks it:
    its proposal, the malformed pair it opens with, or None when it opens with no
    `rule-proposal` pair"""
    first = _first(agent_marker.marked(text))
    if isinstance(first, Malformed):
        return first
    return None if first is None or first.kind != RULE_KIND else _rule(first)
