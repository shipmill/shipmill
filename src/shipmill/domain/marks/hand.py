"""A marker pair in a text a session gives: which kinds a session never writes, and the command that
writes each. `held` is asked of every text that goes to GitHub as an agent's (S-160-3, S-160-7)"""

from collections.abc import Collection, Mapping
from types import MappingProxyType

from shipmill.domain.errors import ShipmillError
from shipmill.domain.marks.codec import AGENT_KIND, FILED_KIND, MARKS, Malformed, Writer, written

OPERATION_WRITES: Mapping[str, str] = MappingProxyType(
    {
        "needs-decision": "decision ask",
        "relay-refused": "decision ask --relay-refused <reason>",
        "decided": "decision decide",
        "answers": "decision answer",
        "relay": "decision answer",
        "decision-note": "decision note",
        "status": "progress",
        "reverted": "revert open",
        "waits-on": "wait",
        "review": "review record",
        "findings": "review record --findings",
        "writer": "review record --writer",
        "propose": "propose",
        "tag": "propose",
        "incident": "operate",
        "pool-review": "pool review",
        "pool-run": "pool review",
        "pool-state": "pool review",
        "upgrade": "upgrade --propose",
        "permission": "gate",
        "readings": "readings record",
        "read": "readings record",
        FILED_KIND: "gh issue create",  # from the session's environment, never the body
    }
)
"""The command that writes each kind no session writes. A kind left out fails at import"""

_GUARDED = {kind.name for kind in MARKS.values() if Writer.SESSION not in kind.writers}
if set(OPERATION_WRITES) != _GUARDED:
    raise ShipmillError(f"OPERATION_WRITES and the registry differ on {sorted(_GUARDED ^ set(OPERATION_WRITES))}")

ANY = "shipmill/shipmill"
"""A reference's repo only spells it, so any repo reads whether a pair is well formed"""


def held(text: str, composed: Collection[str] = ()) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """The pairs of a text that a session may not send, each with its line's number: the kinds an
    operation alone writes, less those `composed` by the operation that sends it, and why each
    malformed pair of a known kind is none"""
    hand, broken = [], []
    for line, kind, found in written(text, ANY):
        if kind is None or kind not in MARKS or kind == AGENT_KIND:
            continue
        if isinstance(found, Malformed):
            broken.append((line, found.why))
        elif found.unknown:
            broken.append((line, f"kind {kind} has no keys {', '.join(found.unknown)}"))
        elif kind in OPERATION_WRITES and kind not in composed:
            hand.append((line, kind))
    return hand, broken
