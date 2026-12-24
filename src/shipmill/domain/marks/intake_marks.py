"""The two kinds product intake writes on a comment, as the intake read reads them (spec 160 part
3d): `project-stopped reason=<text>`, a project head's stop record, and `intake-held`, an
opportunity's held comment. Each counts only as the first of the pairs that open a text carrying
the agent marker (D-62); who wrote the comment stays the caller's own check.

`release_marks` still holds the writers of both, and readers of its own for the modules that
haven't moved: a test holds the two to one answer until it goes, with the releases (spec 166, 4.4)
"""

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker, Token

STOPPED = "project-stopped"
HELD = "intake-held"
REPO = "shipmill/shipmill"  # neither kind holds an item ref; the codec asks for a repo all the same


def _first(body: str, kind: str) -> Marker | None:
    """The pair that opens body, when it is well formed and of kind"""
    found = codec.opening(body, REPO)
    return found[0] if found and isinstance(found[0], Marker) and found[0].kind == kind else None


def stop_reason(body: str) -> str | None:
    """The reason of the stop record a comment is; None for no stop record"""
    found = _first(body, STOPPED)
    reason = None if found is None else found.values.get("reason")
    if reason is None or isinstance(reason, Token):
        return None if reason is None else reason.text
    raise ShipmillError(f"{STOPPED}'s key reason holds no token: {reason!r}")


def held(body: str) -> bool:
    """Whether a comment is intake's held comment"""
    return _first(body, HELD) is not None
