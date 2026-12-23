"""A case of the agents' eval suite, `evals/` (spec 025), as text: its path, and what shipmill
reads of its files as the runner, `claude plugin eval`, would take them. A case is a directory
holding a `prompt.md` or a `case.yaml`, with more graders in `graders/*.md`. The case files are
YAML; the package has no YAML library, so `Yaml` reads the block subset the runner's cases use and
refuses anything outside it. It reads no file: a command hands it the texts"""

import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from shipmill.domain.errors import ShipmillError

SUITE = PurePosixPath("evals")
PROMPT = "prompt.md"
CASE = "case.yaml"
GRADERS = "graders"
RUNNER_MAX_TURNS = 10  # the runner's defaults, when a case sets neither
RUNNER_TIMEOUT_SECONDS = 300
DETERMINISTIC = frozenset({"regex", "tool_used", "tool_order", "file_exists"})
JUDGED = frozenset({"llm", "baseline"})  # a judge model votes

_NAME = re.compile(r"[A-Za-z0-9._-]+")
_ISSUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+#[1-9][0-9]*")
_SHA = re.compile(r"[0-9a-f]{7,40}")
_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*))?")


def is_name(text: str) -> bool:
    """Whether text names one folder: no separator, and not `.` or `..`"""
    return text not in (".", "..") and _NAME.fullmatch(text) is not None


def is_issue(text: str) -> bool:
    """Whether text is `owner/repo#N`"""
    return _ISSUE.fullmatch(text) is not None


def is_sha(text: str) -> bool:
    """Whether text is a commit's sha, 7 to 40 digits"""
    return _SHA.fullmatch(text) is not None


@dataclass(frozen=True, slots=True)
class CasePath:
    """A case's path relative to evals/, as cases.toml writes it: `<skill>/<case>`"""

    text: str

    def __post_init__(self) -> None:
        if not all(is_name(part) for part in self.text.split("/")):
            raise ShipmillError(f"a case's path is relative to evals/, such as <skill>/<case>; got {self.text!r}")

    @classmethod
    def in_suite(cls, folder: object) -> CasePath:
        """The case whose directory the runner names, `evals/<skill>/<case>`"""
        inside = folder.removeprefix(f"{SUITE}/") if isinstance(folder, str) else None
        if inside is None or inside == folder:
            raise ShipmillError(f"a case's directory is under evals/, such as evals/<skill>/<case>; got {folder!r}")
        return cls(inside)

    @property
    def folder(self) -> PurePosixPath:
        """Its directory, relative to the repository's root"""
        return SUITE / self.text

    def __lt__(self, other: CasePath) -> bool:
        return self.text.split("/") < other.text.split("/")

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True, slots=True)
class Settings:
    tags: tuple[str, ...]
    max_turns: int
    timeout_seconds: int
    graders: tuple[str, ...]  # each grader's type
    scaffold: str | None  # case.yaml's context.scaffold_script, as written
    slash: bool  # prompt.md's body opens with a slash command
    skill_graded: bool  # a tool_used grader counts Skill calls
    targets: frozenset[PurePosixPath]  # the files the graders read, relative to the workspace


class Unread(ShipmillError):
    """A case file shipmill can't read, named with why"""


def settings(prompt: str | None, case: str | None, graders: Mapping[str, str]) -> Settings:
    """The case's tags, limits, and grader types as the runner would take them: prompt.md's
    frontmatter over case.yaml's fields, then the runner's defaults; graders from case.yaml and
    from each of its grader files, by name. A file it doesn't hold is None"""
    front = {} if prompt is None else _frontmatter(prompt, PROMPT)
    spec = {} if case is None else Yaml(case, CASE).mapping()
    execution = spec.get("execution", {})
    if not isinstance(execution, dict):
        raise Unread(f"{CASE}: execution is a mapping")
    context = spec.get("context", {})
    if not isinstance(context, dict):
        raise Unread(f"{CASE}: context is a mapping")
    scaffold = context.get("scaffold_script")
    if scaffold is not None and (not isinstance(scaffold, str) or not scaffold):
        raise Unread(f"{CASE}: context.scaffold_script is a path; got {scaffold!r}")

    def pick(key: str, nested: dict[str, object]) -> object:
        return front[key] if key in front else nested.get(key)

    tags = _list(pick("tags", spec), "tags")
    max_turns = _int(pick("max_turns", execution), "max_turns", RUNNER_MAX_TURNS)
    timeout = _int(pick("timeout_seconds", execution), "timeout_seconds", RUNNER_TIMEOUT_SECONDS)
    types: list[str] = []
    targets: set[PurePosixPath] = set()
    skill_graded = False
    listed = spec.get("graders", [])
    if not isinstance(listed, list):
        raise Unread(f"{CASE}: graders is a list of graders")
    for number, grader in enumerate(listed, 1):
        if not isinstance(grader, dict):
            raise Unread(f"{CASE}: grader {number} is a mapping with a type")
        types.append(_type(grader, f"{CASE}: grader {number}"))
        targets.update(_target(grader, f"{CASE}: grader {number}"))
        skill_graded = skill_graded or _counts_skill(grader)
    for name, text in graders.items():
        front_matter = _frontmatter(text, name)
        types.append(_type(front_matter, name))
        targets.update(_target(front_matter, name))
        skill_graded = skill_graded or _counts_skill(front_matter)
    slash = prompt is not None and _body(prompt).startswith("/")
    return Settings(tags, max_turns, timeout, tuple(types), scaffold, slash, skill_graded, frozenset(targets))


def _target(grader: dict[str, object], where: str) -> tuple[PurePosixPath, ...]:
    """The file a grader reads, as its `target: {source: file, path: ...}` names it, a flow or
    a block mapping; none for a grader with no target or another source, such as the transcript"""
    raw = grader.get("target")
    if raw is None:
        return ()
    fields: dict[str, object]
    if isinstance(raw, dict):
        fields = raw
    elif isinstance(raw, str) and raw.startswith("{") and raw.endswith("}"):
        fields = {}
        for item in (i.strip() for i in raw[1:-1].split(",")):
            found = _KEY.fullmatch(item)
            if found is None or found.group(2) is None or found.group(1) in fields:
                raise Unread(f"{where}: target is a mapping such as {{source: file, path: <file>}}; got {raw}")
            fields[found.group(1)] = _unquote(found.group(2).strip(), lambda why: Unread(f"{where}: target: {why}"))
    else:
        raise Unread(f"{where}: target is a mapping such as {{source: file, path: <file>}}; got {raw!r}")
    if fields.get("source") != "file":
        return ()
    path = fields.get("path")
    if not isinstance(path, str) or not path or PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts:
        raise Unread(f"{where}: a file target's path is relative to the workspace; got {path!r}")
    return (PurePosixPath(path),)


def _counts_skill(grader: dict[str, object]) -> bool:
    return grader.get("type") == "tool_used" and grader.get("tool") == "Skill"


def _body(text: str) -> str:
    """A prompt's text after its frontmatter, leading blank lines dropped"""
    lines = text.splitlines()
    if lines and lines[0].rstrip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), len(lines) - 1)
        lines = lines[end + 1 :]
    return "\n".join(lines).lstrip()


def _type(grader: dict[str, object], where: str) -> str:
    value = grader.get("type")
    known = DETERMINISTIC | JUDGED
    if not isinstance(value, str) or value not in known:
        raise Unread(f"{where}: type is one of {', '.join(sorted(known))}; got {value!r}")
    return value


def _list(value: object, key: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise Unread(f"{key} is a list of names; got {value!r}")
    return tuple(str(v) for v in value)


def _int(value: object, key: str, default: int) -> int:
    if value is None:
        return default
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]*", value):
        raise Unread(f"{key} is a whole number from 1; got {value!r}")
    return int(value)


def _frontmatter(text: str, name: str) -> dict[str, object]:
    """The mapping between a file's leading `---` lines; empty without them"""
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return {}
    for end in range(1, len(lines)):
        if lines[end].rstrip() == "---":
            return Yaml("\n".join(lines[1:end]), name).mapping()
    raise Unread(f"{name}: the frontmatter has no closing ---")


class Yaml:
    """A strict reader of the block YAML subset the runner's case files use: nested block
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
            found = _KEY.fullmatch(content)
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
            if rest and _KEY.fullmatch(rest):  # `- key: value` opens a mapping at the key's column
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
        if re.fullmatch(r"[|>][-+]?", raw):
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
    found = re.search(r"\s#", raw)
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
