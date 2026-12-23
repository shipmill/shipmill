"""[agents.sandbox] (spec 087): what a repo declares a sandboxed headless session may reach
beyond the default, in .github/shipmill.toml (D-4), read from the default branch as every
[agents] key is (D-16).

- domains: extra hosts a session's commands may reach, each a host name or `*.` and a name,
  with no scheme, port, or path
- read: paths taken out of the deny list; write: extra paths a session may write. Each is
  absolute or starts `~/`, without `..`
- local_ports: a boolean; true opens every local port (allowLocalBinding), on macOS only until
  the Linux probe (S-087-29) is recorded
- tunnels: tables of exactly ssh (`[user@]host`, no options), local (1024 to 65535, unique
  across both tables), and remote (`host:port`); parsed and checked, they open nothing until a
  probe finds how a sandboxed command reaches a local port (D-105, #1589)

[agents.sandbox.grant] holds the same keys, opened only for a launch whose item a trusted
person granted that kind (spec 087, Per item); its read and write entries may not name, hold,
or lie inside a credential store or ~/.config/gh/hosts.yml.

A malformed key is refused as D-64 says: the config still loads, the key is dropped, so the
session runs with the narrower default, never a wider one, and doctor, the tick, and every
command that loads the config name it. A key shipmill never knew fails the load (D-63).

`launch` builds what a sandboxed headless launch (`shipmill gate --sandbox`) adds to its one
`--settings` JSON: the sandbox, the permission rules that make the file tools see what Bash
sees, and the env's uv cache and gh config folders (#1531). `violations` reads the text the
sandbox writes when it refuses a host, for the tick and the check of [agents] verify (#1535).

The settings and their parser are `policy.sandbox`'s since spec 166 section 1; every name is
imported back, so its importers keep working."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.config import CONFIG_PATH
from shipmill.errors import ReleaseError
from shipmill.policy.sandbox import _HOST as _HOST
from shipmill.policy.sandbox import _HOST_MAX as _HOST_MAX
from shipmill.policy.sandbox import _LABEL as _LABEL
from shipmill.policy.sandbox import _OFF as _OFF
from shipmill.policy.sandbox import _PORT as _PORT
from shipmill.policy.sandbox import _USER as _USER
from shipmill.policy.sandbox import _WHAT as _WHAT
from shipmill.policy.sandbox import CREDENTIALS as CREDENTIALS
from shipmill.policy.sandbox import DOMAINS as DOMAINS
from shipmill.policy.sandbox import GRANT as GRANT
from shipmill.policy.sandbox import GRANT_TABLE as GRANT_TABLE
from shipmill.policy.sandbox import HOME as HOME
from shipmill.policy.sandbox import KEYS as KEYS
from shipmill.policy.sandbox import LINUX_PROBE as LINUX_PROBE
from shipmill.policy.sandbox import LOCAL as LOCAL
from shipmill.policy.sandbox import LOCAL_LOW as LOCAL_LOW
from shipmill.policy.sandbox import LOCAL_PORTS as LOCAL_PORTS
from shipmill.policy.sandbox import MACOS as MACOS
from shipmill.policy.sandbox import PORT_HIGH as PORT_HIGH
from shipmill.policy.sandbox import READ as READ
from shipmill.policy.sandbox import REMOTE as REMOTE
from shipmill.policy.sandbox import SPEC as SPEC
from shipmill.policy.sandbox import SSH as SSH
from shipmill.policy.sandbox import TABLE as TABLE
from shipmill.policy.sandbox import TUNNEL_KEYS as TUNNEL_KEYS
from shipmill.policy.sandbox import TUNNELS as TUNNELS
from shipmill.policy.sandbox import WILDCARD as WILDCARD
from shipmill.policy.sandbox import WRITE as WRITE
from shipmill.policy.sandbox import Domain as Domain
from shipmill.policy.sandbox import GrantKind as GrantKind
from shipmill.policy.sandbox import LocalPort as LocalPort
from shipmill.policy.sandbox import Paths as Paths
from shipmill.policy.sandbox import RemoteAddress as RemoteAddress
from shipmill.policy.sandbox import SandboxConfig as SandboxConfig
from shipmill.policy.sandbox import SandboxPath as SandboxPath
from shipmill.policy.sandbox import SshDestination as SshDestination
from shipmill.policy.sandbox import Tunnel as Tunnel
from shipmill.policy.sandbox import _domains as _domains
from shipmill.policy.sandbox import _fix as _fix
from shipmill.policy.sandbox import _flag as _flag
from shipmill.policy.sandbox import _host as _host
from shipmill.policy.sandbox import _key as _key
from shipmill.policy.sandbox import _outside as _outside
from shipmill.policy.sandbox import _paths as _paths
from shipmill.policy.sandbox import _texts as _texts
from shipmill.policy.sandbox import _tunnels as _tunnels
from shipmill.policy.sandbox import _what as _what
from shipmill.policy.sandbox import expand as expand
from shipmill.policy.sandbox import grant_refusal as grant_refusal
from shipmill.policy.sandbox import host_refusal as host_refusal
from shipmill.policy.sandbox import refusal as refusal
from shipmill.policy.sandbox import table_refusal as table_refusal

# #2082: the help of gate's and launchd's --sandbox, their stderr line, and doctor's sandbox row say
# this; it comes off with the pull request that closes the last of #2079 and #2080. It starts with
# neither `shipmill: ` nor a decision word, so status never reads it as a job's last line
EXPERIMENTAL = "--sandbox is experimental: a session under it can't reach GitHub yet (#2079, #2080)"


# The launch (spec 087, #1531): the `sandbox` and `permissions` a sandboxed headless session's
# one `--settings` JSON carries beside its env. Every path is absolute and expanded; the
# listings of ~/.config/shipmill and ~/.claude/projects are read at each launch, never cached

# What a session can't read, under the home, whether or not each exists. The credential stores
# and the host's own GitHub login come first (CREDENTIALS, `policy.sandbox`'s, since a grant's
# read or write entry may reach none of them)
DENIED = (
    *CREDENTIALS,
    ".claude.json",
    ".claude/.credentials.json",
    ".claude/history.jsonl",
)
SHIPMILL_CONFIG = ".config/shipmill"  # each entry denied but the App key the session writes with
PROJECTS = ".claude/projects"  # each folder denied but the session's own; ~/.claude/plugins stays readable
MEMORY = "memory"  # the session's own project memory, which its Edit and Write tools may reach
DEFAULT_DOMAINS = (
    "github.com",
    "*.github.com",
    "*.githubusercontent.com",
    "pypi.org",
    "files.pythonhosted.org",
    "astral.sh",
    "*.astral.sh",
)
UV_CACHE = ".cache/shipmill"  # <home>/.cache/shipmill/<owner>-<repo>/uv, outside the git dir (D-105)
GH_CONFIG = "gh-config"  # in the state dir, created empty before each launch (D-105)
TOKEN_CACHES = "app-token"  # the state dir's entries the session's helpers write start with it
SETTINGS_FILES = (".claude/settings.json", ".claude/settings.local.json", ".mcp.json")
FILE_TOOLS = ("Edit", "Write")  # narrowed to the write scope in a sandboxed launch (S-087-7)
UV_CACHE_DIR = "UV_CACHE_DIR"
GH_CONFIG_DIR = "GH_CONFIG_DIR"
_PLAIN = re.compile(r"[A-Za-z0-9._-]+")
_TOOL = re.compile(r"[A-Za-z]\w*(?:\([^)]*\))?")  # one entry of an allowlist: a name, or a name and its rule


@dataclass(frozen=True, slots=True)
class Where:
    """The host paths a sandboxed launch is built from, each absolute: the gate's checkout, its
    git common dir as git names it, the main working tree, and the gate's state dir; and the
    host's GitHub ledger the session's gh helper writes (spec 114), None to leave it out"""

    home: Path
    checkout: Path
    common: Path
    main: Path
    state: Path
    repo: str
    ledger: Path | None = None

    def __post_init__(self) -> None:
        for name in ("home", "checkout", "common", "main", "state", "ledger"):
            path = getattr(self, name)
            if path is None:
                continue
            if not path.is_absolute():
                raise ReleaseError(f"the sandbox's {name} must be an absolute path, got {str(path)!r}")
        owner, slash, name = self.repo.partition("/")
        if not slash or not all(_PLAIN.fullmatch(p) and p not in (".", "..") for p in (owner, name)):
            raise ReleaseError(f"repo must be owner/name, got {self.repo!r}")

    @property
    def uv_cache(self) -> Path:
        owner, _, name = self.repo.partition("/")
        return self.home / UV_CACHE / f"{owner}-{name}" / "uv"

    @property
    def gh_config(self) -> Path:
        return self.state / GH_CONFIG

    @property
    def projects(self) -> tuple[str, ...]:
        """The session's own project folders under ~/.claude/projects: its checkout's, where its
        transcript goes, and its main working tree's, whose memory every worktree shares"""
        return tuple(dict.fromkeys(project_folder(p) for p in (self.checkout, self.main)))


def project_folder(path: Path) -> str:
    """The folder name Claude Code gives a working directory under ~/.claude/projects"""
    return re.sub(r"[^A-Za-z0-9-]", "-", str(path))


def _listed(folder: Path) -> list[Path]:
    """The folder's entries, read now; none when it doesn't exist"""
    return sorted(folder.iterdir()) if folder.is_dir() else []


def denied_reads(where: Where, declared: SandboxConfig, app_key: Path | None) -> tuple[Path, ...]:
    """S-087-3, S-087-4: every path of "What a session can't read", existing or not, the
    entries of ~/.config/shipmill but the App key, and the folders of ~/.claude/projects but
    the session's own, less each path a declared read entry is or holds"""
    home = where.home
    key = None if app_key is None else app_key.resolve()
    found = [home / p for p in DENIED]
    found += [p for p in _listed(home / SHIPMILL_CONFIG) if key is None or p.resolve() != key]
    found += [p for p in _listed(home / PROJECTS) if p.name not in where.projects]
    allowed = [expand(p, home) for p in declared.read]
    return tuple(p for p in found if not any(p == a or a in p.parents for a in allowed))


def write_scope(where: Where, declared: SandboxConfig) -> tuple[Path, ...]:
    """S-087-5: the checkout, the main working tree's .claude/worktrees, the git common dir,
    the session's uv cache, the host's GitHub ledger its gh helper writes (S-114-3), and each
    declared write entry"""
    worktrees = where.main / ".claude" / "worktrees"
    ledger = () if where.ledger is None else (where.ledger,)
    declared_write = (expand(p, where.home) for p in declared.write)
    return (where.checkout, worktrees, where.common, where.uv_cache, *ledger, *declared_write)


def editable(where: Where, declared: SandboxConfig) -> tuple[Path, ...]:
    """The folders a session's Edit and Write tools may reach (S-087-7): the write scope and
    the session's own project memory folders; read only, nothing is created"""
    memory = tuple(where.home / PROJECTS / name / MEMORY for name in where.projects)
    return (*write_scope(where, declared), *memory)


def denied_writes(where: Where, state_files: Sequence[str]) -> tuple[Path, ...]:
    """S-087-6: the common dir's config and hooks, the state dir's entries (those there now
    and the ones the gate writes, state_files) but the token caches and gh-config, and the
    settings files of the checkout and of the main working tree"""
    names = {p.name for p in _listed(where.state)} | set(state_files)
    kept = sorted(n for n in names if n != GH_CONFIG and not n.startswith(TOKEN_CACHES))
    trees = dict.fromkeys((where.checkout, where.main))
    return (
        where.common / "config",
        where.common / "hooks",
        *(where.state / n for n in kept),
        *(tree / f for tree in trees for f in SETTINGS_FILES),
    )


def _rule(tool: str, path: Path) -> str:
    """A permission rule on an absolute path, which Claude Code writes with a leading //"""
    return f"{tool}(/{path})"


@dataclass(frozen=True, slots=True)
class Sandbox:
    """What a sandboxed headless launch adds: its env's UV_CACHE_DIR and GH_CONFIG_DIR, the
    settings' sandbox and permissions, and the folders its Edit and Write tools may reach.
    rules is its filesystem and network rules as the sandbox runtime (`srt --settings`) reads
    them, for the check of [agents] verify (S-087-16); pinned, the same rules without the
    folders of ~/.claude/projects, which every new worktree adds to, and without the state
    dir's entries the gate doesn't name, for that check's fingerprint"""

    env: Mapping[str, str]
    settings: Mapping[str, object]
    editable: tuple[Path, ...]
    rules: Mapping[str, object] = field(default_factory=dict)
    pinned: Mapping[str, object] = field(default_factory=dict)

    def tools(self, allowed: str) -> str:
        """allowed with each bare Edit and Write in it narrowed to one rule per editable
        folder, `Edit(//<path>/**)`; every other entry as it was (S-087-7)"""
        entries = _TOOL.findall(allowed)
        if " ".join(entries) != allowed:
            raise ReleaseError(f"the allowlist {allowed!r} is not space-separated tool entries")
        narrowed: list[str] = []
        for entry in entries:
            if entry in FILE_TOOLS:
                narrowed += [_rule(entry, p / "**") for p in self.editable]
            else:
                narrowed.append(entry)
        return " ".join(narrowed)


def launch(
    where: Where,
    declared: SandboxConfig,
    app_key: Path | None,
    state_files: Sequence[str],
    granted: Collection[GrantKind] = (),
    platform: str = sys.platform,
) -> Sandbox:
    """Spec 087's settings for one headless launch, read now: the listings it denies by path,
    and gh-config, created empty, and the uv cache, created, before the session starts.
    declared is [agents.sandbox] as origin's default branch has it; app_key, the path the
    session's SHIPMILL_APP_KEY names, None without an App; granted, the kinds of
    [agents.sandbox.grant] a trusted person granted this launch's item. local_ports opens
    every local port (allowLocalBinding) on a macOS gate only, and adds nothing to
    allowedDomains (S-087-26). No key, grant or platform opens a Unix socket or an unsandboxed
    command (S-087-27)"""
    declared = declared.granting(granted)
    deny = denied_reads(where, declared, app_key)
    scope = write_scope(where, declared)
    gh = where.gh_config  # what the last session's gh wrote there goes
    if gh.is_symlink() or gh.is_file():
        gh.unlink()
    elif gh.exists():
        shutil.rmtree(gh)
    gh.mkdir(parents=True)
    where.uv_cache.mkdir(parents=True, exist_ok=True)
    if where.ledger is not None:
        where.ledger.mkdir(parents=True, exist_ok=True)
    network: dict[str, object] = {"allowedDomains": [*DEFAULT_DOMAINS, *(str(d) for d in declared.domains)]}
    if declared.local_ports and platform == MACOS:
        network["allowLocalBinding"] = True
    writes = denied_writes(where, state_files)
    filesystem = {
        "denyRead": [str(p) for p in deny],
        "allowWrite": [str(p) for p in scope],
        "denyWrite": [str(p) for p in writes],
    }
    sandbox = {
        "enabled": True,
        "allowUnsandboxedCommands": False,
        "failIfUnavailable": True,
        "filesystem": filesystem,
        "network": network,
    }
    rules = [_rule(tool, q) for p in deny for tool in ("Read", "Edit") for q in (p, p / "**")]
    srt_network = {**network, "deniedDomains": []}  # the session's network rules, as srt reads them
    projects = where.home / PROJECTS
    steady = [str(p) for p in deny if p.parent != projects]
    # the state dir's entries the gate names, without those it lists now, such as an
    # atomic write's .<name>.tmp that comes and goes
    named = [str(p) for p in writes if p.parent != where.state or p.name in state_files]
    return Sandbox(
        env={UV_CACHE_DIR: str(where.uv_cache), GH_CONFIG_DIR: str(where.gh_config)},
        settings={"sandbox": sandbox, "permissions": {"deny": rules}},
        editable=editable(where, declared),
        rules={"filesystem": filesystem, "network": srt_network},
        pinned={"filesystem": filesystem | {"denyRead": steady, "denyWrite": named}, "network": srt_network},
    )


def deny_file(settings: Mapping[str, object], path: Path) -> dict[str, object]:
    """S-100-20: a session's --settings JSON with path, a file no session may read (the gate's
    Console API key file), added to sandbox.filesystem.denyRead and to permissions.deny as its
    Read and Edit rules. Applied to the settings as built, after spec 087's read entries and
    grants took their paths out of the deny list, so none of them takes this one out. Every
    other key stays as it was; settings without a sandbox gain only these two lists, which turn
    no sandbox on"""
    if not path.is_absolute():
        raise ReleaseError(f"the file a session is denied must be an absolute path, got {str(path)!r}")
    box = _object(settings, "sandbox")
    filesystem = _object(box, "filesystem")
    permissions = _object(settings, "permissions")
    reads = _added(_strings(filesystem, "denyRead"), str(path))
    rules = _added(_added(_strings(permissions, "deny"), _rule("Read", path)), _rule("Edit", path))
    return {
        **settings,
        "sandbox": {**box, "filesystem": {**filesystem, "denyRead": reads}},
        "permissions": {**permissions, "deny": rules},
    }


def _object(found: Mapping[str, object], key: str) -> dict[str, object]:
    """found's key, a JSON object, as a new dict; empty without it"""
    value = found.get(key, {})
    if not isinstance(value, dict):
        raise ReleaseError(f"the session's settings hold {key} as {type(value).__name__}, not an object")
    return {str(k): v for k, v in value.items()}


def _strings(found: Mapping[str, object], key: str) -> list[str]:
    """found's key, a JSON list of strings; empty without it"""
    value = found.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ReleaseError(f"the session's settings hold {key} as {value!r}, not a list of strings")
    return [v for v in value if isinstance(v, str)]


def _added(entries: list[str], entry: str) -> list[str]:
    return entries if entry in entries else [*entries, entry]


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
    where = f"in {CONFIG_PATH.as_posix()}, in a pull request the maintainer approves"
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


# Before a sandboxed launch (spec 087): what would widen the session's sandbox from outside its
# --settings (S-087-13), and whether a Linux host can confine at all (S-087-17). Either fails
# the tick, which then starts no session; doctor's sandbox row reads the same (S-087-18)

WIDENS = "which would widen a headless session's sandbox"
WIDENING_FIX = (
    "move it to a project's settings outside the gate's checkout, and declare what the gate's sessions need in "
    "[agents.sandbox] of .github/shipmill.toml"
)
ADDITIONAL_DIRECTORIES = "additionalDirectories"
DEFAULT_MODE = "defaultMode"
NARROW_MODES = ("default", "plan", "dontAsk")  # the permission modes that grant a session nothing more (#2028)
_GLOB = re.compile(r"[*?\[{]")
_FILE_RULE = re.compile(r"(Edit|Write)\((.*)\)", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Widening:
    """A settings file Claude Code merges into a headless session's own, and the key in it that
    would widen the session's sandbox (S-087-13)"""

    file: Path
    key: str

    @property
    def message(self) -> str:
        return f"{self.file} sets {self.key}, {WIDENS}"

    def error(self) -> ReleaseError:
        return ReleaseError(self.message, WIDENING_FIX)


def settings_files(checkout: Path, home: Path) -> tuple[Path, ...]:
    """The settings files whose keys merge into a session started in checkout: the checkout's
    .claude/settings.json and .claude/settings.local.json, and the user's ~/.claude/settings.json"""
    return (
        checkout / ".claude" / "settings.json",
        checkout / ".claude" / "settings.local.json",
        home / ".claude" / "settings.json",
    )


def widening(checkout: Path, home: Path, scope: Sequence[Path]) -> Widening | None:
    """S-087-13: the first key of settings_files that would widen a session whose Edit and
    Write tools may reach scope: a `sandbox` key, `permissions.additionalDirectories`, a
    `permissions.defaultMode` other than `default`, `plan`, or `dontAsk`, or a
    `permissions.allow` entry for Edit or Write that is bare or reaches beyond scope. None
    when no file holds one; a file that doesn't parse as a JSON object fails, as the gate
    can't tell what it would merge"""
    for path in settings_files(checkout, home):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ReleaseError(
                f"{path} can't be read ({exc}), so the gate can't tell whether it would widen a headless session's"
                " sandbox",
                "fix the file, or move it out of the way",
            ) from None
        try:
            found = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ReleaseError(
                f"{path} doesn't parse as JSON ({exc}), so the gate can't tell whether it would widen a headless"
                " session's sandbox",
                "fix the file, or move it out of the way",
            ) from None
        if not isinstance(found, dict):
            raise ReleaseError(
                f"{path} holds no JSON object, so the gate can't tell what it would merge", "fix the file"
            )
        key = _widening_key(found, path, checkout, home, scope)
        if key is not None:
            return Widening(path, key)
    return None


def _widening_key(
    found: Mapping[str, object], path: Path, checkout: Path, home: Path, scope: Sequence[Path]
) -> str | None:
    if "sandbox" in found:
        return "sandbox"
    permissions = found.get("permissions")
    if permissions is None:
        return None
    if not isinstance(permissions, dict):
        return "permissions"  # Claude Code's reading of it can't be told, so it counts
    if ADDITIONAL_DIRECTORIES in permissions:
        return f"permissions.{ADDITIONAL_DIRECTORIES}"
    if DEFAULT_MODE in permissions:
        mode = permissions[DEFAULT_MODE]
        if not (isinstance(mode, str) and mode in NARROW_MODES):
            return f"permissions.{DEFAULT_MODE}"
    allowed = permissions.get("allow", [])
    if not isinstance(allowed, list):
        return "permissions.allow"
    project = path.parent.parent  # .claude/settings.json's project, the home for ~/.claude/settings.json
    for entry in allowed:
        if not isinstance(entry, str):
            return "permissions.allow"
        if entry in FILE_TOOLS:
            return f'permissions.allow "{entry}"'
        rule = _FILE_RULE.fullmatch(entry)
        if rule is not None and not _inside(rule[2], (project, path.parent), checkout, home, scope):
            return f'permissions.allow "{entry}"'
    return None


def _inside(pattern: str, bases: Sequence[Path], checkout: Path, home: Path, scope: Sequence[Path]) -> bool:
    """Whether every file a rule's gitignore-style pattern can match lies in scope: `//p` is
    absolute, `~/p` under the home, `/p` relative to the settings file (read both as its
    project and as its folder, so either reading must stay in scope), and anything else
    relative to the session's working directory, the checkout. The part before the first
    glob character is the folder it reaches; an empty pattern reaches everything"""
    if not pattern:
        return False
    if pattern.startswith("//"):
        roots = [Path(pattern[1:])]
    elif pattern.startswith("~/"):
        roots = [home / pattern[2:]]
    elif pattern.startswith("/"):
        roots = [base / pattern[1:] for base in bases]
    else:
        roots = [checkout / pattern]
    return all(_within(_fixed(root), scope) for root in roots)


def _fixed(path: Path) -> Path:
    """The folder a pattern reaches: its parts up to the first one holding a glob character,
    with `..` folded"""
    parts: list[str] = []
    for part in path.parts:
        if _GLOB.search(part):
            break
        parts.append(part)
    return Path(os.path.normpath(Path(*parts))) if parts else Path("/")


def _within(path: Path, scope: Sequence[Path]) -> bool:
    return any(path == folder or folder in path.parents for folder in scope)


@dataclass(frozen=True, slots=True)
class Unconfined:
    """S-087-17: what keeps Claude Code's sandbox from starting on this host, and its fix"""

    failed: str
    fix: str

    @property
    def message(self) -> str:
        return f"the sandbox can't start on this host: {self.failed}"

    def error(self) -> ReleaseError:
        return ReleaseError(self.message, self.fix)


BWRAP_PROBE = ("bwrap", "--ro-bind", "/", "/", "--unshare-user", "true")
PACKAGES = "install bubblewrap and socat (apt install bubblewrap socat, or dnf install bubblewrap socat)"
USERNS_FIX = (
    "let unprivileged users create user namespaces: sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0, "
    "and the same line in /etc/sysctl.d to keep it"
)
type Probe = Callable[[Sequence[str]], tuple[int, str]]  # a command -> its exit code and stderr


def _probe(cmd: Sequence[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(list(cmd), capture_output=True, text=True, timeout=30, check=False)
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{shlex.join(cmd)} didn't finish within 30 seconds"
    return done.returncode, done.stderr


def confinement(
    platform: str = sys.platform, run: Probe = _probe, which: Callable[[str], str | None] = shutil.which
) -> Unconfined | None:
    """S-087-17: on Linux, whether bubblewrap can make a user namespace (`bwrap --ro-bind / /
    --unshare-user true`) and socat is on PATH, which Claude Code's sandbox needs; None when
    both hold, or on any other platform. A user-namespace refusal's fix is the sysctl"""
    if not platform.startswith("linux"):
        return None
    failed: list[str] = []
    fixes: list[str] = []
    if which(BWRAP_PROBE[0]) is None:
        failed.append("bwrap is not on PATH")
        fixes.append(PACKAGES)
    else:
        code, err = run(BWRAP_PROBE)
        if code != 0:
            last = next((line.strip() for line in reversed(err.splitlines()) if line.strip()), "no output")
            failed.append(f"`{shlex.join(BWRAP_PROBE)}` exited {code}: {last}")
            fixes.append(USERNS_FIX if "namespace" in err.lower() or "uid map" in err.lower() else PACKAGES)
    if which("socat") is None:
        failed.append("socat is not on PATH")
        if PACKAGES not in fixes:
            fixes.append(PACKAGES)
    return Unconfined("; ".join(failed), "; ".join(fixes)) if failed else None
