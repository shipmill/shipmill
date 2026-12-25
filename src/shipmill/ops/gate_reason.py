"""A reason of the merge gate's verdict with its refusal's code"""

from typing import Self

from shipmill.ops.refusal import Code


class Reason(str):
    """A reason line's text with the code --json gives it (spec 154): a str, so the line prints
    as it always has, and the code rides beside it from where the reason is found; so does the
    command that clears it when that isn't the code's own, "" for none (refusals)"""

    code: Code
    fix: str | None

    def __new__(cls, code: Code, text: str, fix: str | None = None) -> Self:
        made = super().__new__(cls, text)
        made.code = code
        made.fix = fix
        return made
