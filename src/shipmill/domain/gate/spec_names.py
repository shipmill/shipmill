"""What a spec's Behaviour and Acceptance criteria name in code spans that the code at a ref or the
decisions log lacks (spec 099): paths, commands, flags and decisions. The code is read through `Code`, at
one commit and never from the working tree"""

import bisect
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.gate.decision_log import CITED, Superseded
from shipmill.domain.gate.spec_format import Spec
from shipmill.domain.gate.spec_text import CHECKED_SECTIONS, EXTENSION, SPAN

ADDS = "Adds:"
NOT_A_PATH = ("<", ">", "{", "}", "*", "?", "[", "#", "://")
OUTSIDE = ("~", "/")  # a home or absolute path: never in the repo's tree
UVX_PIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:\[[^\]]*\])?==\S+$")
PYTHONS = ("python", "python3")
SUBCOMMAND = re.compile(r"^[a-z][a-z0-9-]*$")
FLAG = re.compile(r"(?<![\w-])(--[a-z0-9][a-z0-9-]*)")
SCRIPT_SUFFIXES = (".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl")
EXECUTABLE = "100755"
SUPERSEDE = re.compile(r"supersed", re.IGNORECASE)
PARSER = "add_parser("
"""What a source file that defines subcommands with argparse holds"""
SHIM = re.compile(r"^_shipmill_guard\.shim\(globals\(\), \"([\w.]+)\"\)", re.MULTILINE)
COMMAND = re.compile(r"^_shipmill_guard\.command\(globals\(\), \(([^()]*)\)\)", re.MULTILINE)
WORD = re.compile(r"\"([^\"]+)\"")


class Code(Protocol):
    """The repo's files at one commit"""

    @property
    def base(self) -> str:
        """The ref the commit was read at, as a finding names it"""
        ...

    @property
    def modes(self) -> Mapping[str, str]:
        """Every file by its path from the top, with git's mode"""
        ...

    @property
    def scripts(self) -> Mapping[str, str]:
        """pyproject.toml's [project.scripts]: each command to its entry point"""
        ...

    def text(self, path: str) -> str | None:
        """A file's text; None when the commit hasn't it"""
        ...

    def holding(self, literals: Sequence[str], sources: Sequence[str]) -> tuple[str, ...]:
        """The files under the sources, each a file or a folder ending in /, that hold one of the literals"""
        ...


@dataclass(frozen=True, slots=True)
class Finding:
    """One name the spec and the other side disagree on: the spec's line, the kind, the name, and what the
    other side says"""

    line: int
    kind: str
    name: str
    other: str

    def at(self, spec: str) -> str:
        return f"{spec}:{self.line}: {self.kind}: {self.name}: {self.other}"


@dataclass(frozen=True, slots=True)
class Span:
    line: int
    text: str
    adds: bool  # on a Behaviour line starting `Adds:`


@dataclass(frozen=True, slots=True)
class Command:
    word: str  # the command as the span writes it
    subcommand: str | None
    flags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Sources:
    """Where the repo's own command is written: its files, and the subcommands its command modules' names
    define"""

    paths: tuple[str, ...]
    words: frozenset[str] = frozenset()


class Names:
    """What the code holds, each question answered once"""

    def __init__(self, code: Code) -> None:
        self.code = code
        self.named: dict[str, list[str]] = {}
        for path in sorted(code.modes):
            self.named.setdefault(path.rsplit("/", 1)[-1], []).append(path)
        self._holding: dict[tuple[tuple[str, ...], tuple[str, ...]], tuple[str, ...]] = {}
        self._sources: dict[str, Sources] = {}

    def has(self, path: str) -> bool:
        """A path span: a file, or a folder when it ends in /, from the top or from any folder
        (a skill's `references/x.md`); a bare file name anywhere"""
        modes = self.code.modes
        if "/" not in path:
            return path in self.named
        if path in modes:
            return True
        within = "/" + path
        if path.endswith("/"):
            return any(within in "/" + p for p in modes)
        return any(p.endswith(within) for p in modes)

    def written(self, path: str) -> bool:
        """Whether a bare file name is one the repo's own command writes or reads elsewhere, such as the gate's
        `questions.json` on its host: its source quotes the name (#2814)"""
        if "/" in path:
            return False
        sources = tuple(dict.fromkeys(p for word in self.code.scripts for p in self.sources(word).paths))
        return self.quoted(path, sources)

    def quoted(self, word: str, sources: tuple[str, ...]) -> bool:
        """Whether word appears as a quoted string literal in any of the sources"""
        return bool(self._held((f'"{word}"', f"'{word}'"), sources))

    def defines(self, word: str, sources: Sources) -> bool:
        """Whether the command has the subcommand: a command module's name holds it, or a file that builds an
        argparse parser quotes it. In a source with neither, which defines its commands another way, any
        quoted literal counts (#2763)"""
        if word in sources.words:
            return True
        parsers = self._held((PARSER,), sources.paths)
        if parsers:
            return self.quoted(word, parsers)
        return not sources.words and self.quoted(word, sources.paths)

    def _held(self, literals: tuple[str, ...], sources: tuple[str, ...]) -> tuple[str, ...]:
        if not sources:
            return ()
        key = (literals, sources)
        if key not in self._holding:
            self._holding[key] = self.code.holding(literals, sources)
        return self._holding[key]

    def sources(self, word: str) -> Sources:
        """The source of the repo's own command a word names, none when it is another tool's: a
        [project.scripts] entry's package, or a script file by path or name"""
        if word not in self._sources:
            self._sources[word] = self._read_sources(word)
        return self._sources[word]

    def _read_sources(self, word: str) -> Sources:
        if word in self.code.scripts:
            return self._package(self.code.scripts[word].split(":", 1)[0].split(".", 1)[0].strip())
        path = word.removeprefix("./")
        if "/" not in path:  # a bare name is a script's file name, never a tool's: an executable `gh` stub is not gh
            files = tuple(self.named.get(path, ())) if path.endswith(SCRIPT_SUFFIXES) else ()
        else:
            mode = self.code.modes.get(path)
            files = (path,) if mode is not None and (path.endswith(SCRIPT_SUFFIXES) or mode == EXECUTABLE) else ()
        found = [self._script(file) for file in files]
        return Sources(
            tuple(dict.fromkeys(path for one in found for path in one.paths)),
            frozenset(word for one in found for word in one.words),
        )

    def _package(self, package: str) -> Sources:
        """A top-level package's folder, or its module"""
        for root in ("", "src/"):
            if f"{root}{package}/__init__.py" in self.code.modes:
                folder = f"{root}{package}/"
                return Sources((folder,), self._words(f"{folder}commands/", ()))
        return Sources(
            tuple(f"{root}{package}.py" for root in ("", "src/") if f"{root}{package}.py" in self.code.modes)
        )

    def _words(self, folder: str, under: tuple[str, ...]) -> frozenset[str]:
        """The subcommands right after the words `under` that a folder of command modules defines by their
        names, `script_pr__gate.py` being `script pr-gate`"""
        found = (words for _, words in self._modules(folder) if words[: len(under)] == under)
        return frozenset(words[len(under)] for words in found if len(words) > len(under))

    def _modules(self, folder: str) -> list[tuple[str, tuple[str, ...]]]:
        names = ((path, path.removeprefix(folder)) for path in self.code.modes if path.startswith(folder))
        return [
            (path, tuple(name.removesuffix(".py").replace("__", "-").split("_")))
            for path, name in names
            if "/" not in name and name.endswith(".py") and not name.startswith("_")
        ]

    def _script(self, path: str) -> Sources:
        """A script file, and for a skill script that is a guard and a shim (D-185) the module or the command
        modules it runs, which hold its flags and its subcommands (#2905)"""
        text = (self.code.text(path) or "") if path.endswith(".py") else ""
        shim, command = SHIM.search(text), COMMAND.search(text)
        if shim is not None:
            module = shim[1].replace(".", "/") + ".py"
            return Sources((path, *(p for root in ("", "src/") if (p := root + module) in self.code.modes)))
        if command is None:
            return Sources((path,))
        words = tuple(WORD.findall(command[1]))
        for root in ("", "src/"):
            folder = f"{root}shipmill/commands/"
            modules = [p for p, named in self._modules(folder) if named[: len(words)] == words]
            if modules:
                helpers = f"{folder}_{'_'.join(words).replace('-', '__')}/"
                shared = [
                    f"{folder}__init__.py",
                    *([helpers] if any(p.startswith(helpers) for p in self.code.modes) else []),
                ]
                return Sources((path, *modules, *shared), self._words(folder, words))
        return Sources((path,))


def is_path(text: str) -> bool:
    """A span that names a path of the repo: a / and a file extension or a trailing /, or a
    bare file name with a file extension; never a placeholder or a pattern, nor a path outside
    the repo (`~/...`, `/...`)"""
    if not text.strip("./") or any(c.isspace() for c in text) or any(mark in text for mark in NOT_A_PATH):
        return False
    if text.startswith(OUTSIDE):
        return False
    return text.endswith("/") or EXTENSION.match(text.rsplit("/", 1)[-1]) is not None


def command_of(words: list[str]) -> Command | None:
    """The command a span's words run, past a `uvx NAME==VERSION` or `uv run [options]
    python` prefix: its first word, the first word after it that reads as a subcommand, and
    its --flags"""
    if len(words) >= 2 and words[0] == "uvx" and UVX_PIN.match(words[1]):
        words = [words[1].split("==", 1)[0].split("[", 1)[0], *words[2:]]  # uvx NAME==VERSION runs NAME
    elif words[:2] == ["uv", "run"]:
        words = words[2:]
        python = next((i for i, w in enumerate(words) if w in PYTHONS), None)
        if python is not None and (python == 0 or words[0].startswith("-")):
            words = words[python + 1 :]  # uv run [options] python
        else:
            while words and words[0].startswith("-"):
                words = words[1:]
    if not words or words[0].startswith("-"):
        return None
    rest = words[1:]
    subcommand = next((w for w in rest if SUBCOMMAND.match(w)), None)
    return Command(words[0], subcommand, tuple(FLAG.findall(" ".join(rest))))


def spans(spec: Spec) -> list[Span]:
    """The inline code spans of the Behaviour and the Acceptance criteria, at the line each starts"""
    found: list[Span] = []
    for section in CHECKED_SECTIONS:
        lines = spec.sections.get(section, [])
        starts: list[int] = []
        offset = 0
        for _, line in lines:
            starts.append(offset)
            offset += len(line) + 1
        text = "\n".join(line for _, line in lines)
        adds = {n for n, line in lines if section == "Behaviour" and line.startswith(ADDS)}
        for match in SPAN.finditer(text):
            index = bisect.bisect_right(starts, match.start(2)) - 1
            content = match.group(2)
            if "\n\n" in content:
                continue  # a stray backtick, not a span across a paragraph
            stripped = content[1:-1] if len(content) > 2 and content[0] == content[-1] == " " else content
            found.append(Span(lines[index][0], stripped.strip(), lines[index][0] in adds))
    return found


def decision_findings(spec: Spec, log: tuple[str, Mapping[int, Superseded | None]] | None) -> list[Finding]:
    """Each D-n the Behaviour or a criterion cites that the log lacks or marks superseded; a
    line that says it supersedes may name the rule it replaces"""
    findings = []
    for section in CHECKED_SECTIONS:
        for n, line in spec.sections.get(section, []):
            if SUPERSEDE.search(line):
                continue
            for number in dict.fromkeys(int(m.group(1)) for m in CITED.finditer(line)):
                name = f"D-{number}"
                if log is None:
                    findings.append(Finding(n, "missing decision", name, "there is no decisions log"))
                elif number not in log[1]:
                    findings.append(Finding(n, "missing decision", name, f"not in {log[0]}"))
                elif (state := log[1][number]) is not None:
                    findings.append(
                        Finding(n, "superseded decision", name, f"{log[0]}:{state.line}: Superseded by: {state.by}")
                    )
    return findings


def name_findings(spec: Spec, rel: str | None, names: Names) -> list[Finding]:
    """The paths, commands, and flags the spec's spans name that the code lacks, and while
    the code hasn't the spec, the ones its `Adds:` lines name that it already has"""
    base = names.code.base
    found = spans(spec)
    added_paths: set[str] = set()
    added_words: set[str] = set()
    for span in found:
        if not span.adds:
            continue
        if is_path(span.text):
            added_paths.add(span.text.removeprefix("./"))
        command = command_of(span.text.split())
        if command is not None:
            added_paths.add(command.word.removeprefix("./"))
            added_words.update(w for w in (command.subcommand, *command.flags) if w)
    landed = rel is not None and rel in names.code.modes
    findings = []
    for span in found:
        if is_path(span.text):
            path = span.text.removeprefix("./")
            if span.adds and not landed and names.has(path):
                findings.append(Finding(span.line, "already exists", span.text, f"{path} at {base}"))
            elif not span.adds and path not in added_paths and not names.has(path) and not names.written(path):
                findings.append(Finding(span.line, "missing path", span.text, f"not in {base}"))
        command = command_of(span.text.split())
        sources = names.sources(command.word) if command is not None else Sources(())
        if command is None or not sources.paths:
            continue
        label = ", ".join(sources.paths)
        sub = command.subcommand
        if span.adds:
            if not landed and sub and not command.flags and names.defines(sub, sources):
                name = f"{command.word} {sub}"
                findings.append(Finding(span.line, "already exists", name, f'"{sub}" in {label} at {base}'))
            continue
        if sub and sub not in added_words and not names.defines(sub, sources):
            name = f"{command.word} {sub}"
            findings.append(Finding(span.line, "missing command", name, f'no "{sub}" in {label} at {base}'))
        for flag in dict.fromkeys(command.flags):
            if flag not in added_words and not names.quoted(flag, sources.paths):
                findings.append(Finding(span.line, "missing flag", flag, f'no "{flag}" in {label} at {base}'))
    return findings


def contradictions(
    spec: Spec,
    rel: str | None,
    names: Names,
    log: tuple[str, Mapping[int, Superseded | None]] | None,
    carried: Spec | None = None,
) -> tuple[Finding, ...]:
    """The spec's findings by line, rel its path from the repo's top. With carried, the copy the base has, only
    those that copy doesn't also yield (S-099-14): matched as a set with the line left out, so a name the copy
    carries is no new contradiction, however many lines of the amendment carry it"""
    found = decision_findings(spec, log) + name_findings(spec, rel, names)
    if carried is not None:
        old = {(f.kind, f.name, f.other) for f in decision_findings(carried, log) + name_findings(carried, rel, names)}
        found = [f for f in found if (f.kind, f.name, f.other) not in old]
    return tuple(sorted(found, key=lambda f: f.line))
