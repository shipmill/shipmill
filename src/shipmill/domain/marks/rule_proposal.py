"""A rule proposal's opening pair (spec 077, D15): the `rule-proposal` pair's one reader (spec 160 part
3d). The pool review's kinds (`pool_marks`) and the weekly retro's `findings` and `proposal` both read
it, so it is the model's (D-226 (4)); `pool_marks` imports it back as the same objects"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import agent_marker, codec

KIND = "rule-proposal"
# The pair holds no item ref, so no repo shows in it; the codec asks for one all the same
_REPO = "shipmill/shipmill"
_PLACE = codec.MARKS[KIND].key("place")
if _PLACE is None:
    raise ShipmillError(f"codec.MARKS gives {KIND} no place key")
PLACES = _PLACE.words  # lint, type, import, test, prose: where a rule goes (D15)


@dataclass(frozen=True, slots=True)
class RuleProposal:
    """What a rule proposal's opening pair says: the pull requests its finding was raised on, in
    the order named, and the place its rule goes, one of the registry's words"""

    pulls: tuple[int, ...]
    place: str

    def __post_init__(self) -> None:
        if not self.pulls or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in self.pulls):
            raise ShipmillError(f"a rule proposal names pull requests by number, got {self.pulls!r}")
        if self.place not in PLACES:
            raise ShipmillError(f"a rule proposal's place is one of {', '.join(PLACES)}, got {self.place!r}")


def _first(body: str) -> codec.Marker | codec.Malformed | None:
    found = codec.opening(body, _REPO)
    return found[0] if found else None


def _rule(marker: codec.Marker) -> RuleProposal:
    pulls = marker.values["pulls"]
    numbers = tuple(n for n in pulls if isinstance(n, int)) if isinstance(pulls, tuple) else ()
    if not isinstance(pulls, tuple) or len(numbers) != len(pulls):
        raise ShipmillError(f"{KIND}'s key pulls holds no numbers: {pulls!r}")
    place = marker.values["place"]
    if not isinstance(place, codec.Token):
        raise ShipmillError(f"{KIND}'s key place holds no token: {place!r}")
    return RuleProposal(numbers, place.text)


def rule_proposal(body: str) -> RuleProposal | None:
    """The rule proposal an issue's body is, its body opening with the `rule-proposal` pair; None
    for none"""
    first = _first(body)
    return _rule(first) if isinstance(first, codec.Marker) and first.kind == KIND else None


def proposal_file(text: str) -> RuleProposal | codec.Malformed | None:
    """A rule proposal's body file as it will read once filed, marked as `shipmill gh` marks it:
    its proposal, the malformed pair it opens with, or None when it opens with no
    `rule-proposal` pair"""
    first = _first(agent_marker.marked(text))
    if isinstance(first, codec.Malformed):
        return first
    return None if first is None or first.kind != KIND else _rule(first)
