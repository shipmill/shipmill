"""A login a text mentions, as GitHub reads one and emails its owner (D-61)"""

from shipmill.domain import grammar
from shipmill.domain.marks import codec


def bare_mention(text: str) -> str | None:
    """The first login text mentions bare, outside a marker, a code span, a fenced block and an HTML comment;
    None when it mentions nobody. An email, a path and an App's `@<slug>[bot]` mention nobody"""
    kept: list[str] = []
    fence = ""
    for line in text.splitlines():
        mark = grammar.BODY_FENCE.match(line)
        if mark is None:
            if not fence and not codec.marker_line(line):
                kept.append(line)
        elif not fence:
            fence = mark[1]
        elif mark[1].startswith(fence):
            fence = ""
    plain = grammar.CODE_SPAN.sub(" ", grammar.HTML_COMMENT.sub(" ", "\n".join(kept)))
    found = grammar.BARE_MENTION.search(plain)
    return None if found is None else found["login"]
