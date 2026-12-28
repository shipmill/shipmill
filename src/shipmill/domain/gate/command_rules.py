"""How a headless session's rules read a command line (spec 064): its parts and substitutions, the
wrappers Claude Code strips, and the allow and deny rules that match a part"""

import os
import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

ALLOW_FLAGS = ("--allowedTools", "--allowed-tools")
DENY_FLAGS = ("--disallowedTools", "--disallowed-tools")
_RULE = re.compile(r"[^\s,()]+(?:\([^)]*\))?")  # one rule of a tool list: a name, with its (specifier) if any
NO_ALLOW = "no allow rule matches "  # a denied part's detail, its text in backticks after it


@dataclass(frozen=True, slots=True)
class Part:
    """One simple command of a command line: its text, its program as written, its text past
    any leading NAME=value assignments, which a deny rule matches too, and the directory a `cd`
    in an earlier part of its line set (None: the line's own)"""

    text: str
    program: str
    bare: str
    cwd: Path | None = None

    def unwrapped(self) -> tuple[str, str]:
        """Its text and its bare text past the wrappers Claude Code strips (WRAPPERS); both as
        they are when shlex can't split them"""
        try:
            words, bare = shlex.split(self.text), shlex.split(self.bare)
        except ValueError:
            return self.text, self.bare
        assignments = words[: len(words) - len(bare)]
        inner = unwrap(bare)
        return shlex.join((*assignments, *inner)), shlex.join(inner)

    def programs(self) -> list[str]:
        """Its program, and the one its wrappers wrap when it has any"""
        try:
            inner = unwrap(shlex.split(self.bare))
        except ValueError:
            return [self.program]
        return [self.program] if not inner or inner[0] == self.program else [self.program, inner[0]]


def _quote_end(command: str, i: int) -> int:
    """The index of the `'` closing the one at i; ValueError when none does"""
    end = command.find("'", i + 1)
    if end < 0:
        raise ValueError("an unclosed '")
    return end


def _tick_end(command: str, i: int) -> int:
    """The index of the backtick closing a substitution whose body starts at i"""
    while i < len(command):
        if command[i] == "\\":
            i += 2
            continue
        if command[i] == "`":
            return i
        i += 1
    raise ValueError("an unclosed `")


def _paren_end(command: str, i: int) -> int:
    """The index of the `)` closing a `$(` whose body starts at i, past the quotes, parentheses,
    and substitutions it holds"""
    depth, quoted = 1, False
    while i < len(command):
        ch = command[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "'" and not quoted:
            i = _quote_end(command, i) + 1
            continue
        if command.startswith("$(", i):
            i = _paren_end(command, i + 2) + 1
            continue
        if ch == "`":
            i = _tick_end(command, i + 1) + 1
            continue
        if ch == '"':
            quoted = not quoted
        elif ch == "(" and not quoted:
            depth += 1
        elif ch == ")" and not quoted:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("an unclosed $(")


def substitutions(command: str) -> list[str]:
    """The commands of the `$(...)` and backtick substitutions in a command line, outermost
    first, inside double quotes too and never inside single quotes; an arithmetic `$((...))`,
    one whose inner `(` closes right before its last `)`, gives the substitutions it holds, while
    another `$((` is a subshell the shell runs, so a substitution. ValueError when a quote or a
    substitution isn't closed"""
    found: list[str] = []
    i, quoted = 0, False
    while i < len(command):
        ch = command[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "'" and not quoted:
            i = _quote_end(command, i) + 1
            continue
        if command.startswith("$(", i):
            end = _paren_end(command, i + 2)
            body = command[i + 2 : end]
            if body.startswith("(") and _paren_end(body, 1) == len(body) - 1:  # else a subshell
                found += substitutions(body[1:-1])
            else:
                found.append(body)
            i = end + 1
            continue
        if ch == "`":
            end = _tick_end(command, i + 1)
            found.append(re.sub(r"\\([\\`$])", r"\1", command[i + 1 : end]))
            i = end + 1
            continue
        if ch == '"':
            quoted = not quoted
        i += 1
    if quoted:
        raise ValueError('an unclosed "')
    return found


# The wrappers Claude Code strips from a command before it matches a Bash rule, each with its
# options that take the next word as their value
WRAPPERS: Mapping[str, frozenset[str]] = {
    "timeout": frozenset({"-k", "--kill-after", "-s", "--signal"}),
    "nohup": frozenset(),
    "nice": frozenset({"-n", "--adjustment"}),
    "command": frozenset(),
    "xargs": frozenset(
        {"-a", "--arg-file", "-d", "--delimiter", "-E", "-I", "-L", "-n", "--max-args", "-P", "--max-procs", "-s"}
        | {"--max-chars", "--process-slot-var"}
    ),
}


def unwrap(words: Sequence[str]) -> list[str]:
    """The words past the wrappers that lead them, with each wrapper's options and timeout's
    duration; the words as they are when a wrapper wraps no command"""
    rest = list(words)
    while rest and os.path.basename(rest[0]) in WRAPPERS:
        name = os.path.basename(rest[0])
        i = 1
        while i < len(rest) and rest[i].startswith("-") and rest[i] != "-":
            if rest[i] == "--":
                i += 1
                break
            i += 2 if rest[i] in WRAPPERS[name] else 1
        if name == "timeout":
            i += 1  # its duration
        if i >= len(rest):
            return rest
        rest = rest[i:]
    return rest


def rules(text: str) -> tuple[str, ...]:
    """The rules of a tool list as --allowedTools takes it: names and Name(specifier) entries,
    apart by spaces or commas"""
    return tuple(m.group(0) for m in _RULE.finditer(text))


def flag_rules(args: Sequence[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The allow and deny rules of the gate's --claude-arg flags: the values after
    --allowedTools or --allowed-tools (and --disallowedTools, --disallowed-tools), up to the next
    flag, or the value after `=`"""
    allow: list[str] = []
    deny: list[str] = []
    into: list[str] | None = None
    for arg in args:
        if not arg.startswith("-"):
            if into is not None:
                into.extend(rules(arg))
            continue
        flag, eq, value = arg.partition("=")
        into = allow if flag in ALLOW_FLAGS else deny if flag in DENY_FLAGS else None
        if eq and into is not None:
            into.extend(rules(value))
            into = None
    return tuple(allow), tuple(deny)


def matches(rule: str, part: str) -> bool:
    """Whether a rule matches a part as Claude Code documents it: `Bash` and `Bash(*)` any part;
    `Bash(<prefix>:*)`, and `Bash(<prefix> *)` when that `*` is its only one, the prefix alone
    or followed by a space; `Bash(<pattern>)` with `*` matching any run of characters, else the
    exact text. A rule of another tool matches none"""
    if rule in ("Bash", "Bash(*)"):
        return True
    if not (rule.startswith("Bash(") and rule.endswith(")")):
        return False
    inner = rule[len("Bash(") : -1]
    if inner.endswith(":*") or (inner.endswith(" *") and inner.count("*") == 1):
        prefix = inner[:-2]
        return part == prefix or part.startswith(prefix + " ")
    if "*" in inner:
        return re.fullmatch(".*".join(re.escape(s) for s in inner.split("*")), part, re.DOTALL) is not None
    return part == inner


@dataclass(frozen=True, slots=True)
class Allowlist:
    """A headless session's Bash allow and deny rules"""

    allow: tuple[str, ...]
    deny: tuple[str, ...]

    def denial(self, part: Part) -> str | None:
        """Why the part is denied, naming it and any deny rule; None when it is allowed. A deny
        rule matches past any leading assignment, an allow rule doesn't; both match the part as
        written and past the wrappers Claude Code strips"""
        text, bare = part.unwrapped()
        denied = (part.text, part.bare, text, bare)
        if rule := next((r for r in self.deny if any(matches(r, form) for form in denied)), None):
            return f"`{part.text}` matches the deny rule {rule}"
        if not any(matches(r, form) for r in self.allow for form in (part.text, text)):
            return f"{NO_ALLOW}`{part.text}`"
        return None


@dataclass(frozen=True, slots=True)
class HookRefusal:
    """The hook's exit 2 on a part: the rule its first stderr line names, and its Instead line"""

    rule: str
    instead: str

    def detail(self, part: str) -> str:
        return f"the hook's {self.rule} rule refuses `{part}`" + (f"; {self.instead}" if self.instead else "")


class Hook(Protocol):
    """What the check asks of the delivery hook: a command's parts, and its verdict on each"""

    def parts(self, command: str, cwd: Path) -> list[Part]: ...

    def refusal(self, part: Part, cwd: Path, env: Mapping[str, str]) -> HookRefusal | None: ...


def every_part(command: str, where: Path, hook: Hook) -> list[Part]:
    """The command's parts and, after them, those of its substitutions, nested ones too;
    ValueError when a substitution can't be read"""
    found = hook.parts(command, where)
    for body in substitutions(command):
        found += every_part(body, where, hook)
    return found
