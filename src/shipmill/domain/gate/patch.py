"""A pull request's change as git's patches show it: the lines each file's change removes and adds, and a pin
moved to the plugin's version (D-136). It reads `git diff`'s output and runs nothing"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

type LineChange = tuple[list[bytes], list[bytes], list[bytes]]
"""A file's mode lines, lines removed, lines added"""
type Block = tuple[list[bytes], list[bytes]]
"""A hunk's change block: a run of removed lines, then of added"""
type LineBlocks = tuple[list[bytes], list[Block]]
"""A file's mode lines and its change blocks, in order"""

MODE_LINES = (b"new file mode ", b"deleted file mode ", b"old mode ", b"new mode ")
BINARY = (b"Binary files ", b"GIT binary patch")
PIN_TEXT = b"uvx shipmill" + b"=="  # split so the release stamp leaves it alone
PIN = re.compile(re.escape(PIN_TEXT) + rb"([0-9A-Za-z.+-]+)")  # a pin: the text, then its version


def line_blocks(patch: bytes) -> dict[bytes, LineBlocks] | None:
    """A patch without context, file by file (each by its `diff --git` line): its mode lines and its
    change blocks in order, a block a run of removed lines followed directly by a run of added ones; a
    `\\ No newline at end of file` marker stays with its line. None for a binary file, whose change no
    line shows, or for output that isn't a patch (fail closed, D-108)"""
    files: dict[bytes, LineBlocks] = {}
    current: LineBlocks | None = None
    block: Block | None = None
    last: list[bytes] | None = None  # the run the previous hunk line went to
    hunk = False
    for line in patch.split(b"\n"):
        if line.startswith(b"diff --git "):
            current, block, last, hunk = ([], []), None, None, False
            files[line] = current
        elif current is None:
            if line:
                return None
        elif line.startswith(b"@@"):
            hunk, block = True, None
        elif not hunk:
            if line.startswith(BINARY):
                return None
            if line.startswith(MODE_LINES):
                current[0].append(line)
        elif line.startswith((b"-", b"+")):
            removing = line.startswith(b"-")
            if block is None or (removing and block[1]):  # a removed line after added ones starts a block
                block = ([], [])
                current[1].append(block)
            last = block[0] if removing else block[1]
            last.append(line[1:])
        elif line.startswith(b"\\") and last:
            last[-1] += b"\n\\"
    return files


def line_changes(patch: bytes) -> dict[bytes, LineChange] | None:
    """line_blocks' lines with each list sorted, so where a hunk falls doesn't count"""
    files = line_blocks(patch)
    if files is None:
        return None
    return {
        key: (
            sorted(modes),
            sorted(line for removed, _ in blocks for line in removed),
            sorted(line for _, added in blocks for line in added),
        )
        for key, (modes, blocks) in files.items()
    }


def pin_pair(old: bytes, new: bytes, version: bytes) -> bool:
    """Whether a removed and an added line are a pin pair (S-122-1): equal once each pin's
    version is set aside, the same number of pins, at least one version moved, and every pin on
    the added line naming version"""
    before, after = PIN.findall(old), PIN.findall(new)
    if not after or len(before) != len(after) or before == after:
        return False
    if PIN.sub(PIN_TEXT, old) != PIN.sub(PIN_TEXT, new):
        return False
    return all(v == version for v in after)


def only_pins_left(blocks: list[Block], mains: LineChange, version: bytes) -> bool:
    """Whether a file's change blocks are main's lines plus pin pairs: main's removed and added
    lines are set aside first, each once, in order; every line left pairs at its offset in a
    block whose runs have the same length with a line left on the other side as a pin pair"""
    removed, added = Counter(mains[1]), Counter(mains[2])

    def aside(lines: list[bytes], left: Counter[bytes]) -> list[bool]:
        marks = []
        for line in lines:
            marks.append(left[line] > 0)
            if left[line] > 0:
                left[line] -= 1
        return marks

    marked = [(aside(r, removed), aside(a, added)) for r, a in blocks]
    if +removed or +added:  # a line of main's change the change since doesn't carry
        return False
    for (r, a), (r_aside, a_aside) in zip(blocks, marked, strict=True):
        for i, line in enumerate(r):
            if r_aside[i]:
                continue
            if len(r) != len(a) or a_aside[i] or not pin_pair(line, a[i], version):
                return False
        for i in range(len(a)):
            if not a_aside[i] and (len(r) != len(a) or r_aside[i]):
                return False
    return True


def pins_only(ours: Mapping[bytes, LineBlocks], mains: Mapping[bytes, LineChange], version: str) -> bool:
    """Whether a change is main's plus pin pairs moving a pin to version, file by file (S-122-1)"""
    if not set(mains) <= set(ours):
        return False
    for key, (modes, blocks) in ours.items():
        main = mains.get(key, ([], [], []))
        if sorted(modes) != main[0] or not only_pins_left(blocks, main, version.encode()):
            return False
    return True


def pins_aside(lines: list[bytes]) -> list[bytes]:
    """Lines with each pin's version set aside, sorted again"""
    return sorted(PIN.sub(PIN_TEXT, line) for line in lines)


def diff_key(path: str) -> bytes:
    """The `diff --git` line line_changes keys a file by, for a path git writes unquoted"""
    return f"diff --git a/{path} b/{path}".encode()


@dataclass(frozen=True, slots=True)
class Since:
    """What changed from the answered head's own change to the judged head's, file by file on the
    lines git diff removes and adds (line_changes), each against its own merge-base (S-085-14, D-131)"""

    then: dict[bytes, LineChange]
    now: dict[bytes, LineChange]

    def same(self, path: str, pins: bool = False) -> bool:
        """Whether both heads change path, and its own change is the same at both; with pins,
        once each pin's version is set aside, for an answer carried over moved pins (S-122-3)"""
        key = diff_key(path)
        if key not in self.then or key not in self.now:
            return False
        then, now = self.then[key], self.now[key]
        if pins:
            pairs = zip(then[1:], now[1:], strict=True)
            return then[0] == now[0] and all(pins_aside(a) == pins_aside(b) for a, b in pairs)
        return then == now

    def touched(self, path: str) -> bool:
        """Whether the answered head's own change changes path (S-167-1): the file was in the
        scope its answer accepted"""
        return diff_key(path) in self.then
