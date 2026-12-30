"""Spec 050: the agent marker, the line shipmill ends every body it writes with, so an agent's
text is told from a person's by a sign the agent can't leave off rather than by its author
(D-62). It is the body's last line, after a blank line, never its first: readers match other
markers and prefixes there.

Spec 160: like every marker, it stands right under its visible line, `Written by shipmill.`, the
registry's rendering of it (S-160-8), and `marked` writes the pair"""

from shipmill.domain.marks import codec
from shipmill.domain.marks.codec import AGENT_KIND, CALL_KIND, Marker

# The agent kind has no key, so no repo shows in its pair; the codec asks for one all the same
VISIBLE, MARKER = codec.render(Marker(AGENT_KIND, {}, "shipmill/shipmill"))
PAIR = f"{VISIBLE}\n{MARKER}"
BODY_LIMIT = 65_536  # GitHub's limit on an issue's, pull request's, comment's, or review's body
ROOM = len(f"\n\n{PAIR}")  # what marking adds to a body that doesn't carry the marker yet
# a later attribute (`<!-- shipmill:agent via=gh -->`) reads the same (the codec's, S-160-5)
LINE = codec.AGENT_LINE


def past_call(body: str) -> str:
    """body less the `call` pair forge's call path ends a marked write with (S-155-8), and the
    blank lines before it, for a reader that compares a stored body with the text it was written
    from; a body that doesn't end with one is returned as it is"""
    lines = body.rstrip().splitlines()
    if len(lines) < 2:
        return body
    found = codec.written("\n".join(lines[-2:]), "shipmill/shipmill")
    if len(found) != 1 or found[0][0] != 2 or found[0][1] != CALL_KIND or not isinstance(found[0][2], Marker):
        return body
    return "\n".join(lines[:-2]).rstrip()


def carries(body: str) -> bool:
    """Whether any line of body, stripped of surrounding whitespace, is the marker"""
    return any(LINE.fullmatch(line.strip()) for line in body.splitlines())


def unsigned(body: str) -> str:
    """body less the agent marker's visible line wherever it stands right above a marker line,
    for a reader that reads a text's lines past its markers as the text it was before spec 160"""
    lines = body.splitlines(keepends=True)
    keep = [
        line
        for n, line in enumerate(lines)
        if not (line.strip() == VISIBLE and n + 1 < len(lines) and LINE.fullmatch(lines[n + 1].strip()))
    ]
    return "".join(keep)


def _paired(body: str) -> str:
    """body with the visible line written right above each marker line that lacks it, indented as
    that line is (#3933), so a body handed in with a bare marker carries the codec's pair; a marker
    line with a later attribute keeps it. A body whose every marker line has its visible line above
    is returned byte for byte"""
    lines = body.splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if LINE.fullmatch(line.strip()) and not (out and out[-1].strip() == VISIBLE):
            indent = line[: len(line) - len(line.lstrip())]
            out.append(f"{indent}{VISIBLE}\n")
        out.append(line)
    return "".join(out)


def marked(body: str) -> str:
    """body as shipmill writes it: when it carries the marker already, as it is, with the visible
    line written above each marker line that lacks it (spec 160); else its text, a blank line, and
    the visible line and the marker as its last two lines; the pair alone for a blank body. A body
    with one bare marker grows by less than ROOM"""
    if carries(body):
        return _paired(body)
    text = body.rstrip()
    return f"{text}\n\n{PAIR}" if text else PAIR


def decided_by(login: str) -> str:
    """S-051-10: the line an issue or pull request written as a person ends its text with,
    the login in a code span (D-61)"""
    return f"Opened by an agent through shipmill, on `@{login}`'s decision."


def closed_with(body: str, line: str) -> str:
    """body marked, with line as its text's last paragraph: before the marker when the marker
    is the last line, as `marked` writes it, so the marker stays last (spec 050) and line is
    the last line GitHub renders; after the text otherwise. A body whose text ends with line
    already is returned marked, so line is never written twice. The marker is written as the
    codec's pair, so a marker line with a later attribute becomes the agent kind's own"""
    text = marked(body).rstrip()
    head, _, last = text.rpartition("\n")
    if not LINE.fullmatch(last.strip()):
        return text if text.rpartition("\n")[2].strip() == line else f"{text}\n\n{line}"
    rest = head.rstrip()
    if rest.rpartition("\n")[2].strip() == VISIBLE:
        rest = rest.rpartition("\n")[0].rstrip()
    # F-2 (#2960): the pair is the codec's own, never the line the body ended with: a later
    # attribute such as `via=` is no key of the agent kind, so its line would carry an unknown key
    # and fail D-62's agent marker on a line of its own (codec.own)
    pair = PAIR
    if rest.rpartition("\n")[2].strip() == line and last.strip() == MARKER:
        return text
    return f"{rest}\n\n{line}\n\n{pair}" if rest else f"{line}\n\n{pair}"


def stripped(body: str) -> str:
    """body with every line that is the marker removed, with the blank lines after it when a
    blank line comes before it, and the blank lines that leaves at its end, and the `call` pair
    a marked write ends with (`past_call`); a body that doesn't carry the marker is returned as
    it is"""
    body = past_call(body) if carries(body) else body
    if not carries(body):
        return body
    kept: list[str] = []
    dropping = False  # past a removed marker, with a blank line (or the start) before it
    for line in body.splitlines(keepends=True):
        if LINE.fullmatch(line.strip()):
            if kept and kept[-1].strip() == VISIBLE:
                kept.pop()  # its visible line goes with it
            dropping = not kept or not kept[-1].strip()
        elif not (dropping and not line.strip()):
            kept.append(line)
            dropping = False
    return "".join(kept).rstrip()


def unmarked(body: str) -> str:
    """body less the marker `marked` ended it with, and the `call` pair a marked write ends with
    after it (`past_call`), for comparing a stored body with the text it was written from; a body
    without the marker is returned as it is"""
    passed = past_call(body)
    body = passed if passed != body and LINE.fullmatch(passed.rpartition("\n")[2].strip()) else body
    head, _, last = body.rstrip().rpartition("\n")
    if not LINE.fullmatch(last.strip()):
        return body
    above, _, visible = head.rstrip().rpartition("\n")
    return above.rstrip() if visible.strip() == VISIBLE else head.rstrip()
