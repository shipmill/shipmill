"""The stage a release's tag is, and the range of commits a stable tag covers (spec 021, D-25). Which issues
those commits close is `domain.items.closing`'s to read."""

from collections.abc import Iterable

from shipmill.domain.errors import ShipmillError
from shipmill.domain.release.version import TAG_PREFIX, Version

PRE_RELEASE, STABLE = "pre-release", "stable"
STAGES = frozenset({PRE_RELEASE, STABLE})
"""The release's own stages, which no environment's name may read as"""


def version_of(tag: str) -> Version | None:
    """A version tag's version, its `v` or none before it; None for another tag, such as `nightly`"""
    try:
        return Version.parse(tag.removeprefix(TAG_PREFIX))
    except ShipmillError:
        return None


def stage_of(tag: str) -> str:
    """pre-release for a dev, a, b, or rc version tag; stable for any other tag"""
    version = version_of(tag)
    return STABLE if version is None or version.is_stable else PRE_RELEASE


def own_range(tag: str, tags: Iterable[str]) -> str | None:
    """A stable tag's own range for git log: from the newest stable version tag below it, or with only
    pre-release tags below it its whole history, so the fixes its oldest rc held count; None for a
    pre-release tag, another tag, or a first tag"""
    version = version_of(tag)
    if version is None or not version.is_stable:
        return None
    below = sorted((v, t) for t in tags if (v := version_of(t)) is not None and v < version)
    stable = [t for v, t in below if v.is_stable]
    if stable:
        return f"{stable[-1]}..{tag}"
    return tag if below else None
