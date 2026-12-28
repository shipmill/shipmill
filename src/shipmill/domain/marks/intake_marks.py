"""The two kinds product intake writes on a comment, as the intake read reads them (spec 160 part
3d): `project-stopped reason=<text>`, a project head's stop record, and `intake-held`, an
opportunity's held comment. Each counts only as the first of the pairs that open a text carrying
the agent marker (D-62); who wrote the comment stays the caller's own check.

The writer is the product-intake session: each pair is the one `shipmill marker render` prints, at the top of
the comment it posts through `shipmill gh` (D1), as `stopped_pair` and `held_pair` write it
"""

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker, Token

STOPPED = "project-stopped"
HELD = "intake-held"
REPO = "shipmill/shipmill"  # neither kind holds an item ref; the codec asks for a repo all the same


def _pair(kind: str, **keys: object) -> str:
    visible, line = codec.render(Marker.of(kind, REPO, **keys))
    return f"{visible}\n{line}"


def _first(body: str, kind: str) -> Marker | None:
    """The pair that opens body, when it is well formed and of kind"""
    found = codec.opening(body, REPO)
    return found[0] if found and isinstance(found[0], Marker) and found[0].kind == kind else None


def stopped_pair(reason: str) -> str:
    """A stop record's pair, as `shipmill marker render project-stopped reason=<reason>` prints it"""
    return _pair(STOPPED, reason=reason)


def stop_reason(body: str) -> str | None:
    """The reason of the stop record a comment is; None for no stop record"""
    found = _first(body, STOPPED)
    reason = None if found is None else found.values.get("reason")
    if reason is None or isinstance(reason, Token):
        return None if reason is None else reason.text
    raise ShipmillError(f"{STOPPED}'s key reason holds no token: {reason!r}")


def held_pair() -> str:
    """Intake's held comment's pair, as `shipmill marker render intake-held` prints it"""
    return _pair(HELD)


def held(body: str) -> bool:
    """Whether a comment is intake's held comment"""
    return _first(body, HELD) is not None
