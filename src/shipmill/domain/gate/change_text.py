"""The lines of a pull request's texts: those a file's patch adds and removes, and a body's outside a
code fence"""

from dataclasses import dataclass

from shipmill.domain.grammar import BODY_FENCE, PATCH_HUNK


@dataclass(frozen=True, slots=True)
class PatchLines:
    """A patch's added lines with their numbers at the head, and its removed ones with theirs at the base"""

    added: tuple[tuple[int, str], ...]
    removed: tuple[tuple[int, str], ...]


def patch_lines(patch: str) -> PatchLines:
    added: list[tuple[int, str]] = []
    removed: list[tuple[int, str]] = []
    old = new = 0
    for text in patch.splitlines():
        hunk = PATCH_HUNK.match(text)
        if hunk is not None:
            old, new = int(hunk.group(1)), int(hunk.group(2))
        elif text.startswith("+"):
            added.append((new, text[1:]))
            new += 1
        elif text.startswith("-"):
            removed.append((old, text[1:]))
            old += 1
        elif not text.startswith("\\"):  # "\ No newline at end of file"
            old += 1
            new += 1
    return PatchLines(tuple(added), tuple(removed))


def unfenced(text: str) -> list[str]:
    """The lines outside fenced code, as the merge gate reads them"""
    found: list[str] = []
    fence: str | None = None
    for line in text.splitlines():
        opened = BODY_FENCE.match(line)
        if fence is not None:
            if opened is not None and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
        elif opened is not None:
            fence = opened.group(1)
        else:
            found.append(line)
    return found
