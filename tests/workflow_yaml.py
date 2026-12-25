"""A strict reader of the block YAML the workflows under `.github/workflows/` use, for the tests that read
a workflow's jobs and steps: the project has no YAML library, so what is outside the subset is refused"""

import re
from collections.abc import Callable, Iterator

YAML_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*))?")
YAML_BLOCK_SCALAR = re.compile(r"[|>][-+]?")
YAML_COMMENT = re.compile(r"\s#")


class Unread(ValueError):
    """A line outside the subset, with its file and number"""


class Yaml:
    """A strict reader of the block YAML subset the workflows use: nested block
    mappings and sequences, `|` and `>` block scalars, plain and quoted scalars, and flow
    lists of plain scalars. A scalar is kept as its text (quotes removed); a flow mapping or
    a multi-line scalar is kept as raw text, since no rule reads one. Anything else raises
    Unread naming the file and line"""

    def __init__(self, text: str, name: str) -> None:
        self.name = name
        self.lines: list[tuple[int, int, str]] = []  # (line number, indent, content)
        for number, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            body = line.lstrip(" ")
            if body.startswith("\t"):
                raise self.error(number, "indent with spaces, not tabs")
            self.lines.append((number, len(line) - len(body), body.rstrip()))
        self.at = 0

    def error(self, number: int, why: str) -> Unread:
        return Unread(f"{self.name}: line {number}: {why}")

    def mapping(self) -> dict[str, object]:
        if not self.lines:
            return {}
        node = self._block(self.lines[0][1])
        if self.at < len(self.lines):
            raise self.error(self.lines[self.at][0], "indented less than the document's first line")
        if not isinstance(node, dict):
            raise self.error(self.lines[0][0], "the document is a mapping of key: value lines")
        return node

    def _block(self, indent: int) -> object:
        _, _, content = self.lines[self.at]
        if content == "-" or content.startswith("- "):
            return self._sequence(indent)
        return self._mapping(indent)

    def _mapping(self, indent: int) -> dict[str, object]:
        node: dict[str, object] = {}
        while self.at < len(self.lines):
            number, at, content = self.lines[self.at]
            if at < indent:
                break
            if at > indent:
                raise self.error(number, "indented deeper than its mapping's keys")
            if content == "-" or content.startswith("- "):
                break
            found = YAML_KEY.fullmatch(content)
            if found is None:
                raise self.error(number, "not a `key: value` line")
            key, raw = found.group(1), (found.group(2) or "").strip()
            if key in node:
                raise self.error(number, f"{key} is set twice")
            self.at += 1
            node[key] = self._value(number, indent, raw)
        return node

    def _sequence(self, indent: int) -> list[object]:
        node: list[object] = []
        while self.at < len(self.lines):
            number, at, content = self.lines[self.at]
            if at != indent or not (content == "-" or content.startswith("- ")):
                if at > indent:
                    raise self.error(number, "indented deeper than its list's items")
                break
            rest = content[1:].lstrip(" ")
            if rest and YAML_KEY.fullmatch(rest):  # `- key: value` opens a mapping at the key's column
                self.lines[self.at] = (number, at + len(content) - len(rest), rest)
                node.append(self._mapping(self.lines[self.at][1]))
                continue
            self.at += 1
            node.append(self._value(number, indent, rest))
        return node

    def _value(self, number: int, indent: int, raw: str) -> object:
        nested = self.at < len(self.lines) and (
            self.lines[self.at][1] > indent
            or (self.lines[self.at][1] == indent and self.lines[self.at][2].startswith("- ") and raw == "")
        )
        if raw == "":
            return self._block(self.lines[self.at][1]) if nested else None
        if YAML_BLOCK_SCALAR.fullmatch(raw):
            return "\n".join(self._deeper(indent))

        def fail(why: str) -> Unread:
            return self.error(number, why)

        text = _strip_comment(raw, fail)
        more = list(self._deeper(indent))  # a plain scalar or flow collection that runs on
        if more:
            return " ".join([text, *more])
        if text.startswith("["):
            if not text.endswith("]"):
                raise fail("a flow list closes with ] on its own line")
            inner = text[1:-1].strip()
            items = [_unquote(i.strip(), fail) for i in inner.split(",")] if inner else []
            if any(not i for i in items):
                raise fail("a flow list holds plain names, such as [a, b]")
            return items
        if text.startswith("{"):
            return text  # a flow mapping, such as a grader's target; no rule reads one
        return _unquote(text, fail)

    def _deeper(self, indent: int) -> Iterator[str]:
        while self.at < len(self.lines) and self.lines[self.at][1] > indent:
            yield self.lines[self.at][2]
            self.at += 1


def _strip_comment(raw: str, error: Callable[[str], Unread]) -> str:
    if raw[0] in "'\"":
        close = _closing_quote(raw)
        if close is None:
            raise error("a quoted scalar is not closed on its line")
        rest = raw[close + 1 :].strip()
        if rest and not rest.startswith("#"):
            raise error("text after a quoted scalar")
        return raw[: close + 1]
    found = YAML_COMMENT.search(raw)
    return raw if found is None else raw[: found.start()].rstrip()


def _closing_quote(raw: str) -> int | None:
    quote = raw[0]
    index = 1
    while index < len(raw):
        char = raw[index]
        if quote == '"' and char == "\\":
            index += 2
            continue
        if char == quote:
            if quote == "'" and raw[index + 1 : index + 2] == "'":  # '' is an escaped quote
                index += 2
                continue
            return index
        index += 1
    return None


def _unquote(text: str, error: Callable[[str], Unread]) -> str:
    if text[:1] in ("'", '"'):
        if _closing_quote(text) != len(text) - 1:
            raise error(f"a malformed quoted scalar: {text}")
        inner = text[1:-1]
        return inner.replace("''", "'") if text[0] == "'" else inner
    return text
