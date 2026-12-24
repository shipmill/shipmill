"""The config and setup issues' markers as every reader reads them (#2960, spec 160 part 3d): the
`upgrade`, `direction` and `permission` kinds of `domain.marks.codec.MARKS`, read through
`codec.opening` and written through `codec.render`. Lifted beside the codec (spec 166, R-8): it
reads no config; `config_marks.py` imports each name back.

Each marks an issue shipmill files once and finds again by its label, so a lookup never files a
second one:

- `upgrade`: a config upgrade's issue (spec 014), whose body the pair opens. Written by
  `shipmill upgrade --propose`, from the release workflow as github-actions[bot] and from the
  gate's sweep as the App, through the GitHub client, never `shipmill gh`
- `direction`: the repo's direction question (spec 034), whose body the pair opens. Written by
  the github-ship-watch session, the pair `shipmill marker render direction` prints, through
  `shipmill gh`
- `permission`: the App owner's item for an optional permission (spec 060), whose body opens
  with its `item check=yes` pair and then this one. Written by the gate's sweep as the App,
  through the GitHub client

A pair counts only among the opening pairs of a text carrying the agent marker (D-62); whether
the right author wrote the issue stays each reader's own check. An issue with the kind's label
that is shipmill's own and has no pair of the kind, such as one written in the legacy spelling,
counts as existing and unread (`unread`): no reader parses it (D-199), and no lookup files a
second issue beside it or forgets the decline it records (spec 160 section 4, D3).

`shipmill gh` refuses an `upgrade` or `permission` pair by hand (WRITER_BY_OPERATION), and the
legacy `shipmill-upgrade:`, `shipmill-direction` and `shipmill-permission:` lines as
MARKER_MALFORMED (D17).
"""

from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import UPGRADE_ID
from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import Marker, Token

UPGRADE = "upgrade"
DIRECTION = "direction"
PERMISSION = "permission"
KINDS = (UPGRADE, DIRECTION, PERMISSION)
ACCESS = ("read", "write")  # a permission pair's `access` words (D15)
# These kinds hold no item ref, so no repo shows in their pairs; the codec asks for one all the
# same, and the writers and the readers give it this one
REPO = "shipmill/shipmill"


def _pair(kind: str, **keys: object) -> str:
    visible, line = codec.render(Marker.of(kind, REPO, **keys))
    return f"{visible}\n{line}"


def _opening(body: str) -> list[Marker]:
    """The well-formed markers among the pairs that open body, up to the first malformed one"""
    found: list[Marker] = []
    for marker in codec.opening(body, REPO):
        if not isinstance(marker, Marker):
            break
        found.append(marker)
    return found


def _text(marker: Marker, key: str) -> str:
    value = marker.values[key]
    if not isinstance(value, Token):
        raise ShipmillError(f"{marker.kind}'s key {key} holds no token: {value!r}")
    return value.text


def unread(body: str, kind: str) -> bool:
    """D3: whether a labelled issue's body is shipmill's own (the agent marker, D-62) with no pair
    of kind among its opening pairs, such as one in the legacy spelling: it exists, and nothing
    reads what it says"""
    if kind not in KINDS:
        raise ShipmillError(f"{kind!r} is no config kind; one of {', '.join(KINDS)}")
    return codec.signed(body) and all(m.kind != kind for m in _opening(body))


# -- upgrade ---------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class UpgradeMark:
    """What an upgrade pair says: the upgrade's id and the version it was last asked about, as
    written (a newer shipmill's version may be one this one doesn't read, spec 047)"""

    id: str
    version: str

    def __post_init__(self) -> None:
        if UPGRADE_ID.fullmatch(self.id) is None:
            raise ShipmillError(f"{self.id!r} is no config upgrade's id")


def upgrade_pair(mark: UpgradeMark) -> str:
    """The pair a config upgrade's issue opens with: its id and the version that brings it"""
    return _pair(UPGRADE, id=mark.id, version=mark.version)


def upgrade(body: str) -> UpgradeMark | None:
    """The upgrade an issue proposes: the `upgrade` pair that opens its body, with a well-formed
    id; None for no such pair"""
    found = _opening(body)
    if not found or found[0].kind != UPGRADE:
        return None
    name = _text(found[0], "id")
    if UPGRADE_ID.fullmatch(name) is None:
        return None
    return UpgradeMark(name, _text(found[0], "version"))


# -- direction -------------------------------------------------------------------------------------


def direction_pair() -> str:
    """The pair the direction issue opens with, as `shipmill marker render direction` prints it"""
    return _pair(DIRECTION)


def direction(body: str) -> bool:
    """Whether a direction pair opens the body"""
    found = _opening(body)
    return bool(found) and found[0].kind == DIRECTION


# -- permission ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PermissionMark:
    """What a permission pair says: the permission's key, as GitHub's API names it, and the
    access the App asks for"""

    key: str
    access: str

    def __post_init__(self) -> None:
        if self.access not in ACCESS:
            raise ShipmillError(f"a permission's access is read or write, got {self.access!r}")


def permission_pair(mark: PermissionMark) -> str:
    """The pair of the notice's item for a permission, under its `item` pair"""
    return _pair(PERMISSION, key=mark.key, access=mark.access)


def permission(body: str) -> PermissionMark | None:
    """The permission the notice's item asks for: the first `permission` pair among the pairs that
    open its body; None for none"""
    found = next((m for m in _opening(body) if m.kind == PERMISSION), None)
    return None if found is None else PermissionMark(_text(found, "key"), _text(found, "access"))
