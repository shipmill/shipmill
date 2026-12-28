"""A text cut to fit GitHub's limit, ended with a line that says so and links the full one (#499)"""

from shipmill.domain.errors import ShipmillError

CUT_MARK = "<!-- shipmill:cut -->"
"""Opens the line ending a text cut to fit"""


def fit(text: str, limit: int, link: str, kept: int = 0) -> str:
    """The text whole when it is within limit characters less kept; else cut at a line's end
    where one is near, and ended with a line saying so that links the full text, the two within
    limit less kept, which leaves kept characters for what follows (the agent marker, spec 050)"""
    if len(text) <= limit - kept:
        return text
    tail = f"\n\n{CUT_MARK}\n_Cut to fit GitHub's limit of {limit:,} characters: the full text is at {link}_\n"
    room = limit - kept - len(tail)
    if room <= 0:
        raise ShipmillError(f"the line ending a cut text is {len(tail)} characters, over the limit of {limit}")
    end = text.rfind("\n", 0, room)
    return text[: end if end > room // 2 else room] + tail


def cut_from(stored: str, wanted: str, limit: int, kept: int = 0) -> bool:
    """Whether stored is wanted as fit cut it to limit less kept, with the link its last line
    gives"""
    _, mark, line = stored.partition(f"\n\n{CUT_MARK}\n")
    link = line.rpartition(" the full text is at ")[2].removesuffix("_")
    return bool(mark) and len(wanted) > limit - kept and stored == fit(wanted, limit, link, kept).strip()
