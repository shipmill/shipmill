"""A pull request's change as git's patches show it: whether two heads' changes are the same, the lines
each file's change removes and adds, a pin moved to the plugin's version (D-136), and an id a rebase
moved (D-49). It reads `git diff`'s output and runs nothing"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from shipmill.domain.gate.renumbering import renumbered

type LineChange = tuple[list[bytes], list[bytes], list[bytes]]
"""A file's mode lines, lines removed, lines added"""
type Block = tuple[list[bytes], list[bytes]]
"""A hunk's change block: a run of removed lines, then of added"""
type LineBlocks = tuple[list[bytes], list[Block]]
"""A file's mode lines and its change blocks, in order"""
type Hunk = tuple[int, list[str], int, list[str]]
"""A hunk's first line removed and its lines removed, its first line added and its lines added"""

MODE_LINES = (b"new file mode ", b"deleted file mode ", b"old mode ", b"new mode ")
BINARY = (b"Binary files ", b"GIT binary patch")
PIN_TEXT = b"uvx shipmill" + b"=="  # split so the release stamp leaves it alone
PIN = re.compile(re.escape(PIN_TEXT) + rb"([0-9A-Za-z.+-]+)")  # a pin: the text, then its version
_HUNK = re.compile(rb"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_FILE = re.compile(r"(?m)^(?=diff --git )")
_INDEX = re.compile(r"(?m)^index [0-9a-f]+\.\.[0-9a-f]+.*\n")


def file_patches(patch: str) -> list[str]:
    """A patch split by file, each piece from its `diff --git` line"""
    return [piece for piece in _FILE.split(patch) if piece]


def without_index(piece: str) -> str:
    """A file's patch without its `index <blob>..<blob>` line, which names the blobs' hashes"""
    return _INDEX.sub("", piece, count=1)


def same_patches(answered: str, head: str, moved: Mapping[int, int]) -> bool:
    """Whether two own changes' patches are the same, file by file: byte for byte, or, for a text
    file whose lines cite a D-n moved, the same once the answered side's ids are renumbered, the
    index line aside (the renumbering changes the blob)"""
    then, now = file_patches(answered), file_patches(head)
    if len(then) != len(now):
        return False
    for before, after in zip(then, now, strict=True):
        mapped = renumbered(before, moved)
        if mapped == before or "\n@@ " not in mapped:  # nothing moved, or binary: byte for byte
            if before != after:
                return False
        elif without_index(mapped) != without_index(after):
            return False
    return True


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


def hunks(patch: bytes, lines_only: bool) -> list[Hunk] | None:
    """The hunks of one text file's patch without context; None for a binary file, and, lines_only,
    for a file added, removed, or whose mode or newline at its end changed, which no line pair shows"""
    found: list[Hunk] = []
    for line in patch.split(b"\n"):
        if line.startswith(BINARY) or (lines_only and line.startswith((b"\\", *MODE_LINES))):
            return None
        if line.startswith(b"@@ "):
            header = _HUNK.match(line)
            if header is None:
                return None
            found.append((int(header.group(1)), [], int(header.group(2)), []))
        elif found and line.startswith((b"-", b"+")):
            side = found[-1][1] if line.startswith(b"-") else found[-1][3]
            side.append(line[1:].decode(errors="surrogateescape"))
    return found


def only_renumbered(change: list[Hunk] | None, own: list[Hunk] | None, moved: Mapping[int, int]) -> bool:
    """Whether a file of the judged head differs from git's merge of the answered head only by the
    moved D-n ids (#2389): change, from the merge to the head, removes lines and adds as many in each
    hunk, each the removed line with a moved id written as the id it moved to, and every line removed
    is, by its place in the merge, one own put there over the base: the answered head's own. So a line
    of main's, such as one citing the D-n main took, renumbered, even one written as a line of the
    PR's, a changed line beyond the id, a line citing another decision, or a line more or fewer still
    differs"""
    if not change or own is None:
        return False
    own_places = {start + i for _, _, start, added in own for i in range(len(added))}
    for start, removed, _, added in change:
        if len(removed) != len(added) or not {start + i for i in range(len(removed))} <= own_places:
            return False
        if any(renumbered(old, moved) != new or old == new for old, new in zip(removed, added, strict=True)):
            return False
    return True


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
