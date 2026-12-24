"""The verdict store's reader of a stored refusal (spec 166 section 5, M-5): `domain` keeps a
stored refusal's code and next step as text, since it can't import `ops`, and this reader turns
them into a `Code` and a `Next`, refusing one `ops` doesn't hold, so no second enum appears in
`domain`"""

from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.verdict import StoredRefusal, StoredVerdict
from shipmill.ops.refusal import RULES, Code, Next, Refusal


def refusal(stored: StoredRefusal) -> Refusal:
    """A stored refusal as the `Refusal` it was; a ShipmillError naming a code or a next step
    `ops` doesn't hold, such as one a newer shipmill wrote, or `INTERNAL`, which no verdict holds"""
    if stored.code not in {c.value for c in Code}:
        raise ShipmillError(
            f"a stored verdict's refusal holds the code {stored.code!r}, which this shipmill doesn't know"
        )
    if stored.code == Code.INTERNAL:
        raise ShipmillError(
            "a stored verdict's refusal holds INTERNAL, an unexpected failure's code, never a refusal's"
        )
    if stored.next not in {n.value for n in Next}:
        raise ShipmillError(f"a stored verdict's refusal names the next step {stored.next!r}, which isn't one of Next")
    code = Code(stored.code)
    rule = None if stored.rule == RULES[code] else stored.rule
    return Refusal(code, stored.message, stored.fix, Next(stored.next), rule)


def refusals(verdict: StoredVerdict) -> tuple[Refusal, ...]:
    """Each refusal of a stored verdict, as `refusal` reads it"""
    return tuple(refusal(r) for r in verdict.refusals)
