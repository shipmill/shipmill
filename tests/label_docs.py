"""Spec 128, "The docs' label table is generated from it": the label blocks in the docs.

A block sits between a `<!-- label-table <kind> -->` line and a `<!-- label-table end -->`
line, indented as its start line is: a fence of the docs' own and no `shipmill:` marker, which only
`domain.marks.codec` spells (C-4). `python -m tests.label_docs` rewrites every block of `DOC_FILES`
from the registry; the rows are sorted by name, so the same registry always writes the same text
(S-128-9).
"""

import argparse
import re
import sys
from collections.abc import Callable, Sequence
from enum import StrEnum
from pathlib import Path

from shipmill.domain.items.label import LabelName
from shipmill.domain.items.label_registry import REGISTRY, ConfigKey, Label, Prefix, Registry, Wanted, WriterKind

COMMAND = "uv run python -m tests.label_docs"
DOC_FILES = ("docs/state-model.md", "docs/install.md")
_START = re.compile(r"(?P<indent>[ \t]*)<!-- label-table (?P<kind>[a-z-]+) -->[ \t]*")
_MARKER = re.compile(r"[ \t]*<!-- label-table\b.*")
_END_KIND = "end"
_WRITER_WORDS = {WriterKind.CODE: "code", WriterKind.SESSION: "a session", WriterKind.PERSON: "a person"}
# The order setup's conditions are listed in docs/install.md, from the always wanted
_SETUP_WANTED = (Wanted.ALWAYS, Wanted.AGENTS, Wanted.APP_ID, Wanted.LAND_WINDOW, Wanted.REVERT)


class BlockKind(StrEnum):
    """What a block lists"""

    WORKFLOW = "workflow"  # docs/state-model.md 1.3: every label (no state label since spec 131)
    SETUP = "setup"  # docs/install.md: the public labels setup creates, by the config that wants them


class BlockError(ValueError):
    """A label block the docs can't hold: an unknown kind, a missing end, or an end with no start"""


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _shown_name(label: Label) -> str:
    identity = label.identity
    if isinstance(identity, LabelName | Prefix):
        return f"`{identity}`"
    if identity.default is not None:
        return f"`{identity.default}` (`{identity}`)"
    return f"`{identity}`, a repository's own"


def _sort_key(label: Label) -> tuple[str, str]:
    """By name: a config key's default, or for a repository's own names the key itself"""
    identity = label.identity
    if isinstance(identity, ConfigKey):
        stem = identity.key if identity.default is None else identity.default.value
        return (stem.lower(), str(identity))
    return (str(identity).lower(), "")


def _writer(label: Label) -> str:
    if not label.writer.kinds:
        return "nothing"
    kinds = ", ".join(word for kind, word in _WRITER_WORDS.items() if kind in label.writer.kinds)
    return f"{kinds}: {', '.join(label.writer.by)}" if label.writer.by else kinds


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(cell) for cell in row) + " |" for row in rows]
    return lines


def _workflow(registry: Registry) -> list[str]:
    labels = sorted(registry, key=_sort_key)
    rows = [
        (
            _shown_name(label) + (" (example)" if label.example else ""),
            label.meaning,
            _writer(label),
            ", ".join(label.readers) or "nothing",
            str(label.wanted),
            _yes(label.public),
        )
        for label in labels
    ]
    return _table(("Label", "Meaning", "Written by", "Read by", "Wanted", "Public"), rows)


def _setup(registry: Registry) -> list[str]:
    lines = []
    for wanted in _SETUP_WANTED:
        for label in sorted((x for x in registry if x.public and x.wanted is wanted), key=_sort_key):
            lines.append(f"- {_shown_name(label)}, {wanted}: {label.description}")
    return lines


_RENDER: dict[BlockKind, Callable[[Registry], list[str]]] = {
    BlockKind.WORKFLOW: _workflow,
    BlockKind.SETUP: _setup,
}


def render(kind: BlockKind, registry: Registry = REGISTRY) -> list[str]:
    """The lines a block of this kind holds, without its markers and indentation"""
    return _RENDER[kind](registry)


def rewrite(text: str, where: str, registry: Registry = REGISTRY) -> str:
    """The text with every label block rewritten from the registry; BlockError naming where and
    the line for a block it can't read"""
    lines = text.split("\n")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        start = _START.fullmatch(line)
        if start is None:
            if _MARKER.fullmatch(line):
                raise BlockError(f"{where}:{index + 1}: a label-table marker with no block to start or end")
            out.append(line)
            index += 1
            continue
        if start["kind"] == _END_KIND:
            raise BlockError(f"{where}:{index + 1}: a label-table end with no block started")
        try:
            kind = BlockKind(start["kind"])
        except ValueError:
            known = ", ".join(k.value for k in BlockKind)
            raise BlockError(f"{where}:{index + 1}: no label block kind {start['kind']!r}; known: {known}") from None
        end = index + 1
        while end < len(lines):
            inner = _START.fullmatch(lines[end])
            if inner is not None and inner["kind"] == _END_KIND:
                break
            if inner is not None or _MARKER.fullmatch(lines[end]):
                raise BlockError(f"{where}:{end + 1}: a label-table marker inside the {kind} block")
            end += 1
        else:
            raise BlockError(f"{where}:{index + 1}: the {kind} block has no label-table end")
        indent = start["indent"]
        body = [indent + row if row else "" for row in render(kind, registry)]
        out += [line, "", *body, "", lines[end]]
        index = end + 1
    return "\n".join(out)


def stale(root: Path, registry: Registry = REGISTRY) -> list[str]:
    """One message per doc file whose label blocks differ from what the command writes"""
    return [
        f"{name}: its label-table blocks differ from the registry; run `{COMMAND}`"
        for name in DOC_FILES
        if (text := (root / name).read_text(encoding="utf-8")) != rewrite(text, name, registry)
    ]


def write_docs(root: Path, registry: Registry = REGISTRY) -> list[str]:
    """Rewrite every doc file's label blocks; the files it changed"""
    changed = []
    for name in DOC_FILES:
        path = root / name
        text = path.read_text(encoding="utf-8")
        new = rewrite(text, name, registry)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed.append(name)
    return changed


def main(argv: Sequence[str] | None = None) -> int:
    """`python -m tests.label_docs [--root DIR]`"""
    about = "Rewrite the docs' label blocks from the registry"
    parser = argparse.ArgumentParser(prog="python -m tests.label_docs", description=about, allow_abbrev=False)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the repository's checkout (default: .)")
    args = parser.parse_args(argv)
    missing = [name for name in DOC_FILES if not (args.root / name).is_file()]
    if missing:
        parser.error(f"no {', '.join(missing)} under {args.root}; run it from shipmill's checkout or pass --root")
    try:
        changed = write_docs(args.root)
    except BlockError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        return 1
    for name in DOC_FILES:
        print(f"{name}: {'rewritten' if name in changed else 'current'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
