"""What Claude Code's sandbox says when it refuses a command (spec 087), and the [agents.sandbox]
entry that would allow it, for the tick and the check of [agents] verify (#1535). Lifted from
`sandbox.py` (spec 173)"""

import re
from dataclasses import dataclass

from shipmill.domain.gate.watch_landing import CONFIG

TABLE = "[agents.sandbox]"
DOMAINS = "domains"  # the table's keys a refusal names; `policy.sandbox` reads them under these names
READ = "read"
WRITE = "write"

# What the sandbox says when it refuses (#1524, #1588, docs/design/agent-modes.md): a refused
# host leaves a <sandbox_violations> block of `deny <operation> <target> (<why>)` lines in the
# tool result, and the proxy's own answer reads BLOCKED. A refused path leaves only the
# program's own error (EPERM on macOS; ENOENT or EROFS on Linux), with no block
VIOLATIONS = "<sandbox_violations>"
BLOCKED = "Connection blocked by network allowlist"
_BLOCK = re.compile(rf"{VIOLATIONS}[ \t]*\r?\n((?:[ \t]*deny [^\n]*(?:\n|$))+)")
_DENY = re.compile(r"[ \t]*deny (?P<operation>[\w*-]+) (?P<target>\S+)(?: \([^)]*\))?[ \t]*\r?")
_SAID = {DOMAINS: "a connection to", READ: "reading", WRITE: "writing"}
_REFUSED = "the sandbox refused "  # the start of a refused command's detail in the verify check


@dataclass(frozen=True, slots=True)
class Violation:
    """One `deny <operation> <target>` line of a <sandbox_violations> block"""

    operation: str  # such as network-outbound, file-read-data, file-write-create
    target: str  # host:port for a connection, a path for a file

    @property
    def key(self) -> str | None:
        """The [agents.sandbox] key that would allow it; None for an operation no key opens"""
        if self.operation.startswith("network"):
            return DOMAINS
        if self.operation.startswith("file-read"):
            return READ
        if self.operation.startswith("file-write"):
            return WRITE
        return None

    @property
    def named(self) -> str:
        """The host without its port, for a connection; the path, for a file"""
        if self.key != DOMAINS:
            return self.target
        host, colon, port = self.target.rpartition(":")
        return host if colon and port.isdigit() else self.target

    @property
    def said(self) -> str:
        """What it refused, as a detail says it: `a connection to example.com`"""
        key = self.key
        return f"{self.operation} {self.target}" if key is None else f"{_SAID[key]} {self.named}"

    def fix(self) -> str:
        return entry_fix(self.key, self.named)


def entry_fix(key: str | None, named: str) -> str:
    """S-087-14, S-087-16: the [agents.sandbox] entry that allows what the sandbox refused,
    reviewed as any widening is; never an allowlist change or a --claude-arg"""
    where = f"in {CONFIG}, in a pull request the maintainer approves"
    if key is None:
        return f"declare what it needs in {TABLE} {where}"
    return f'add "{named}" to {TABLE} {key} {where}'


def violations(text: str) -> tuple[Violation, ...]:
    """Each `deny` line of each <sandbox_violations> block in text, in order; none in a text
    that only quotes the tag, as a document about it does"""
    found: list[Violation] = []
    for block in _BLOCK.finditer(text):
        for line in block.group(1).splitlines():
            if (m := _DENY.fullmatch(line)) is not None:
                found.append(Violation(m["operation"], m["target"]))
    return tuple(found)


def refused_detail(text: str) -> str | None:
    """The verify check's detail for a command whose output says the sandbox refused it
    (S-087-16): the first violation, naming the host or path, else the proxy's refusal; None
    when the output says neither"""
    found = violations(text)
    if found:
        return f"{_REFUSED}{found[0].said}"
    if BLOCKED in text:
        return f"the sandbox's proxy refused a host outside the allowed domains: {BLOCKED}"
    return None


def detail_fix(detail: str) -> str:
    """The fix for a refused_detail: the [agents.sandbox] entry its host or path needs"""
    said = detail.removeprefix(_REFUSED)
    for key, verb in _SAID.items():
        if detail.startswith(_REFUSED) and said.startswith(f"{verb} "):
            return entry_fix(key, said.removeprefix(f"{verb} "))
    return entry_fix(DOMAINS if BLOCKED in detail else None, "<host>")
