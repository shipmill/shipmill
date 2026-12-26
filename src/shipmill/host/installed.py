"""Where this shipmill runs from, as its installed metadata says. Lifted from `item_cache.py` (spec 173, slice 12)"""

import importlib.metadata
import json

from shipmill.domain.grammar import DEV_VERSION


def source_checkout(version: str | None = None, direct_url: str | None = None) -> bool:
    """S-159-3: whether this shipmill runs from a source checkout, an editable install or a
    version with a dev or local segment, whose version doesn't name its rules, so it records and
    reuses no verdict; with no metadata at all it can't name them either. The arguments stand in
    for the installed metadata"""
    if version is None:
        try:
            found = importlib.metadata.distribution("shipmill")
        except importlib.metadata.PackageNotFoundError:
            return True
        version, direct_url = found.version, found.read_text("direct_url.json")
    try:
        direct = json.loads(direct_url) if direct_url else {}
    except ValueError:
        return True
    info = direct.get("dir_info") if isinstance(direct, dict) else None
    editable = isinstance(info, dict) and info.get("editable") is True
    return editable or DEV_VERSION.search(version) is not None
