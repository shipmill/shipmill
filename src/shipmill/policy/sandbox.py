"""[agents.sandbox] (spec 087): what a repo declares a sandboxed headless session may reach
beyond the default, in .github/shipmill.toml (D-4). The settings and their parser, lifted from
`sandbox.py` (spec 166 section 1). `host.sandbox` holds the launch and the confinement checks, and
`domain.gate.sandbox_refusal` the refusals' reader.

A malformed key is refused as D-64 says, and as D-220 rewords it for `policy/`: the config still
loads, the key is dropped with a `RefusedKey` (O-10, R-4), so the session runs with the narrower
default, never a wider one. A key shipmill doesn't know fails the load."""

import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path, PurePosixPath

from shipmill.domain import ShipmillError
from shipmill.domain.gate.sandbox_refusal import DOMAINS as DOMAINS
from shipmill.domain.gate.sandbox_refusal import READ as READ
from shipmill.domain.gate.sandbox_refusal import TABLE as TABLE
from shipmill.domain.gate.sandbox_refusal import WRITE as WRITE
from shipmill.policy.refused_key import KeyCode, RefusedKey
from shipmill.policy.table import Table

GRANT_TABLE = "[agents.sandbox.grant]"
SPEC = "087"
LOCAL_PORTS = "local_ports"
TUNNELS = "tunnels"
GRANT = "grant"
KEYS = (DOMAINS, READ, WRITE, LOCAL_PORTS, TUNNELS)
MACOS = "darwin"  # the one platform whose local ports the probe recorded (#1588)
LINUX_PROBE = "local ports wait for the Linux probe (S-087-29)"
SSH = "ssh"
LOCAL = "local"
REMOTE = "remote"
TUNNEL_KEYS = (SSH, LOCAL, REMOTE)
WILDCARD = "*."
HOME = "~/"
LOCAL_LOW = 1024  # below it a port is privileged
PORT_HIGH = 65535

_LABEL = r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL})*")
_HOST_MAX = 253
_USER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")  # never starts with '-', so ssh can't read it as an option
_PORT = re.compile(r"[0-9]{1,5}")

# What a session can't read, under the home, whether or not each exists. The credential stores
# and the host's own GitHub login come first: a grant's read or write entry may reach none of them
CREDENTIALS = (
    ".ssh",
    ".gnupg",
    ".netrc",
    ".git-credentials",
    ".pypirc",
    ".npmrc",
    ".docker/config.json",
    ".kube",
    ".aws",
    ".azure",
    ".config/gcloud",
    ".password-store",
    "Library/Keychains",
    ".config/gh/hosts.yml",  # the host's own GitHub login; the session's gh reads GH_CONFIG_DIR (D-105)
)


def _host(text: str) -> bool:
    return len(text) <= _HOST_MAX and _HOST.fullmatch(text) is not None


@dataclass(frozen=True, slots=True)
class Domain:
    """A host a session's commands may reach: a name, such as registry.npmjs.org, or `*.` and
    a name, such as *.npmjs.org"""

    value: str

    def __post_init__(self) -> None:
        text = self.value
        if not text:
            raise ShipmillError("'' is empty")
        if "://" in text:
            raise ShipmillError(f"{text!r} has a scheme")
        if "/" in text:
            raise ShipmillError(f"{text!r} has a path")
        if ":" in text:
            raise ShipmillError(f"{text!r} has a port")
        if not _host(text.removeprefix(WILDCARD)):
            raise ShipmillError(f"{text!r} is not a host name")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class SandboxPath:
    """A path of the host as the config writes it: absolute, or under the home as `~/...`,
    without `..`"""

    value: str

    def __post_init__(self) -> None:
        text = self.value
        if not text:
            raise ShipmillError("'' is empty")
        if not text.startswith(("/", HOME)):
            raise ShipmillError(f"{text!r} is relative")
        if ".." in PurePosixPath(text).parts:
            raise ShipmillError(f"{text!r} holds ..")

    def __str__(self) -> str:
        return self.value


def expand(path: SandboxPath, home: Path) -> Path:
    """A declared path, absolute: `~/` is the home"""
    text = str(path)
    return home / text.removeprefix(HOME) if text.startswith(HOME) else Path(text)


@dataclass(frozen=True, slots=True)
class SshDestination:
    """Where a tunnel's ssh connects: `[user@]host`, which the host's own ssh config resolves;
    no option, port, or command"""

    value: str

    def __post_init__(self) -> None:
        user, at, host = self.value.rpartition("@")
        if (at and _USER.fullmatch(user) is None) or not _host(host):
            raise ShipmillError(f"{SSH} {self.value!r} is not [user@]host")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class LocalPort:
    """The port on 127.0.0.1 a session reaches a tunnel at: 1024 to 65535"""

    value: int

    def __post_init__(self) -> None:
        port = self.value
        if not isinstance(port, int) or isinstance(port, bool) or not LOCAL_LOW <= port <= PORT_HIGH:
            raise ShipmillError(f"{LOCAL} {port!r} is not a port from {LOCAL_LOW} to {PORT_HIGH}")

    def __int__(self) -> int:
        return self.value


@dataclass(frozen=True, slots=True)
class RemoteAddress:
    """What a tunnel forwards to, on the far side: `host:port`"""

    value: str

    def __post_init__(self) -> None:
        host, colon, port = self.value.rpartition(":")
        if not colon or not _host(host) or _PORT.fullmatch(port) is None or not 1 <= int(port) <= PORT_HIGH:
            raise ShipmillError(f"{REMOTE} {self.value!r} is not host:port")

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True, slots=True)
class Tunnel:
    """A port the gate opens before the session starts (spec 087, #1589)"""

    ssh: SshDestination
    local: LocalPort
    remote: RemoteAddress

    @classmethod
    def parse(cls, raw: object) -> Tunnel:
        if not isinstance(raw, Mapping):
            raise ShipmillError(f"{raw!r} is not a table of {', '.join(TUNNEL_KEYS)}")
        missing = [k for k in TUNNEL_KEYS if k not in raw]
        if missing:
            raise ShipmillError(f"a tunnel lacks {', '.join(missing)}")
        extra = sorted(str(k) for k in raw if k not in TUNNEL_KEYS)
        if extra:
            raise ShipmillError(f"a tunnel sets {', '.join(extra)}, beyond {', '.join(TUNNEL_KEYS)}")
        ssh, remote = raw[SSH], raw[REMOTE]
        if not isinstance(ssh, str):
            raise ShipmillError(f"{SSH} {ssh!r} is not [user@]host")
        if not isinstance(remote, str):
            raise ShipmillError(f"{REMOTE} {remote!r} is not host:port")
        return cls(SshDestination(ssh), LocalPort(raw[LOCAL]), RemoteAddress(remote))


_OFF = {
    DOMAINS: "each declared domain",
    READ: "each declared read exception",
    WRITE: "each declared write path",
    LOCAL_PORTS: "local ports",
    TUNNELS: "each declared tunnel",
}
_WHAT = {
    DOMAINS: "a list of host names",
    READ: "a list of paths",
    WRITE: "a list of paths",
    LOCAL_PORTS: "a boolean",
}


def _fix(key: str, table: str) -> str:
    if key == DOMAINS:
        return "write each entry as a host name, or *. and a name, such as registry.npmjs.org"
    if key in (READ, WRITE):
        example = "~/.config/some-tool" if key == READ else "~/.cache/pnpm"
        outside = ", outside the credential stores and ~/.config/gh/hosts.yml" if table == GRANT_TABLE else ""
        return f"write each entry as an absolute path or one starting ~/, without ..{outside}, such as {example}"
    if key == LOCAL_PORTS:
        return f"write {LOCAL_PORTS} = true or {LOCAL_PORTS} = false"
    return (
        f'write each as [[{table[1:-1]}.{TUNNELS}]] with exactly ssh = "[user@]host", local = <1024..65535, '
        'each once across [agents.sandbox] and its grant> and remote = "host:port"'
    )


def _what(key: str, table: str) -> str:
    return _WHAT[key] if key in _WHAT else f"an array of tables, [[{table[1:-1]}.{TUNNELS}]]"


def refusal(key: str, why: str, table: str = TABLE) -> RefusedKey:
    """The refusal of a malformed [agents.sandbox] or [agents.sandbox.grant] key: dropped, so
    the session runs without it"""
    return RefusedKey(table, key, SPEC, _OFF[key], _fix(key, table), why=why, code=KeyCode.MALFORMED)


def table_refusal(value: object) -> RefusedKey:
    """The refusal of an [agents] sandbox that isn't a table: every exception is dropped"""
    return RefusedKey(
        "[agents]",
        "sandbox",
        SPEC,
        f"each {TABLE} exception",
        f"write {TABLE} as a table of {', '.join(KEYS)}",
        why=f"must be a table, {TABLE}, got {value!r}",
        code=KeyCode.MALFORMED,
    )


def grant_refusal(value: object) -> RefusedKey:
    """The refusal of an [agents.sandbox] grant that isn't a table: no kind can be granted"""
    return RefusedKey(
        TABLE,
        GRANT,
        SPEC,
        "every sandbox grant",
        f"write {GRANT_TABLE} as a table of {', '.join(KEYS)}",
        why=f"must be a table, {GRANT_TABLE}, got {value!r}",
        code=KeyCode.MALFORMED,
    )


def host_refusal(key: str, table: str, platform: str) -> RefusedKey:
    """S-087-26: local_ports or a tunnel on a gate whose host isn't macOS, dropped until the
    Linux probe records how a sandboxed command there reaches a local port (D-64)"""
    return RefusedKey(
        table,
        key,
        SPEC,
        _OFF[key],
        "a macOS gate opens it; on this host, leave it for the probe or delete it",
        why=f"is dropped on {platform}: {LINUX_PROBE}",
        code=KeyCode.OFF_HOST,
    )


type Paths = tuple[SandboxPath, ...]


class GrantKind(StrEnum):
    """A kind of resource a trusted person's `sandbox:<kind>` label grants one launch (spec 087,
    Per item); each opens the [agents.sandbox.grant] key of the same name"""

    DOMAINS = DOMAINS
    READ = READ
    WRITE = WRITE
    LOCAL_PORTS = "local-ports"
    TUNNELS = TUNNELS

    @property
    def label(self) -> str:
        return f"sandbox:{self.value}"


@dataclass(frozen=True, slots=True)
class SandboxConfig:
    """The [agents.sandbox] table, each key as declared; empty without the table, or with a key
    that was refused. grant is its [agents.sandbox.grant] table, read the same way, whose own
    grant is always None; None without the table"""

    domains: tuple[Domain, ...] = ()
    read: tuple[SandboxPath, ...] = ()
    write: tuple[SandboxPath, ...] = ()
    tunnels: tuple[Tunnel, ...] = ()
    local_ports: bool = False
    grant: SandboxConfig | None = None

    @classmethod
    def parse(cls, raw: object, where: str, home: Path | None = None) -> tuple[SandboxConfig, tuple[RefusedKey, ...]]:
        """The table, and the refusal of each malformed key, which is left out; where names the
        [agents] table for an unknown key, which fails the load (D-63). home, Path.home() when
        None, places the credential stores a grant's read or write entry may not reach"""
        if not isinstance(raw, dict):
            return cls(), (table_refusal(raw),)
        Table(raw, f"{where} [sandbox]").allow(*KEYS, GRANT)
        refusals: list[RefusedKey] = []
        found = cls._keys(raw, TABLE, refusals, _paths)
        if GRANT not in raw:
            return found, tuple(refusals)
        granted = raw[GRANT]
        if not isinstance(granted, dict):
            return found, (*refusals, grant_refusal(granted))
        Table(granted, f"{where} [sandbox.grant]").allow(*KEYS)
        grant = cls._keys(granted, GRANT_TABLE, refusals, _outside(Path.home() if home is None else home))
        repeated = sorted({int(t.local) for t in found.tunnels} & {int(t.local) for t in grant.tunnels})
        if repeated:  # the grant's tunnels go: the table every session runs with stays as declared
            why = f"is malformed: {LOCAL} {repeated[0]} is given in {TABLE} {TUNNELS} too"
            refusals.append(refusal(TUNNELS, why, GRANT_TABLE))
            grant = replace(grant, tunnels=())
        return replace(found, grant=grant), tuple(refusals)

    @classmethod
    def _keys(
        cls, raw: Mapping[str, object], table: str, refusals: list[RefusedKey], paths: Callable[[list[object]], Paths]
    ) -> SandboxConfig:
        return cls(
            domains=_key(raw, DOMAINS, _domains, refusals, table),
            read=_key(raw, READ, paths, refusals, table),
            write=_key(raw, WRITE, paths, refusals, table),
            tunnels=_key(raw, TUNNELS, _tunnels, refusals, table),
            local_ports=_flag(raw, LOCAL_PORTS, refusals, table),
        )

    def on_host(self, platform: str) -> tuple[SandboxConfig, tuple[RefusedKey, ...]]:
        """S-087-26: the table as a gate on platform opens it. Off macOS, local_ports and every
        tunnel, in either table, are dropped with a refusal each (D-64), until the Linux probe
        (S-087-29) records how a sandboxed command there reaches a local port"""
        if platform == MACOS:
            return self, ()
        refusals: list[RefusedKey] = []
        tables = ((self, TABLE), (self.grant, GRANT_TABLE))
        for table, name in tables:
            if table is not None and table.local_ports:
                refusals.append(host_refusal(LOCAL_PORTS, name, platform))
            if table is not None and table.tunnels:
                refusals.append(host_refusal(TUNNELS, name, platform))
        grant = None if self.grant is None else replace(self.grant, local_ports=False, tunnels=())
        return replace(self, local_ports=False, tunnels=(), grant=grant), tuple(refusals)

    def granting(self, kinds: Collection[GrantKind]) -> SandboxConfig:
        """What one launch opens: this table with the entries of each granted kind its grant
        declares added, and no grant left; a kind the grant doesn't declare adds nothing"""
        grant = self.grant if self.grant is not None else SandboxConfig()

        def given[T](kind: GrantKind, entries: tuple[T, ...]) -> tuple[T, ...]:
            return entries if kind in kinds else ()

        return SandboxConfig(
            domains=(*self.domains, *given(GrantKind.DOMAINS, grant.domains)),
            read=(*self.read, *given(GrantKind.READ, grant.read)),
            write=(*self.write, *given(GrantKind.WRITE, grant.write)),
            tunnels=(*self.tunnels, *given(GrantKind.TUNNELS, grant.tunnels)),
            local_ports=self.local_ports or (GrantKind.LOCAL_PORTS in kinds and grant.local_ports),
        )


def _flag(raw: Mapping[str, object], key: str, refusals: list[RefusedKey], table: str) -> bool:
    """A boolean key, false without it, and false with its refusal added when it isn't one"""
    value = raw.get(key, False)
    if isinstance(value, bool):
        return value
    refusals.append(refusal(key, f"must be {_WHAT[key]}, got {value!r}", table))
    return False


def _key[T](
    raw: Mapping[str, object],
    key: str,
    parse: Callable[[list[object]], tuple[T, ...]],
    refusals: list[RefusedKey],
    table: str,
) -> tuple[T, ...]:
    """The key's entries, or none with its refusal added when it is malformed; none without it"""
    if key not in raw:
        return ()
    value = raw[key]
    if not isinstance(value, list):
        refusals.append(refusal(key, f"must be {_what(key, table)}, got {value!r}", table))
        return ()
    try:
        return parse(value)
    except ShipmillError as exc:  # the first malformed entry, named; the whole key is dropped
        refusals.append(refusal(key, f"is malformed: {exc}", table))
        return ()


def _texts(value: list[object]) -> list[str]:
    for entry in value:
        if not isinstance(entry, str):
            raise ShipmillError(f"{entry!r} is not a string")
    return [entry for entry in value if isinstance(entry, str)]


def _domains(value: list[object]) -> tuple[Domain, ...]:
    return tuple(Domain(text) for text in _texts(value))


def _paths(value: list[object]) -> Paths:
    return tuple(SandboxPath(text) for text in _texts(value))


def _outside(home: Path) -> Callable[[list[object]], Paths]:
    """_paths for a grant: an entry that names, holds, or lies inside a credential store or
    ~/.config/gh/hosts.yml is malformed, since a key is full access, never a narrow grant. The
    home is taken as given and resolved, the entry as written and resolved (a link's target, a
    leading // as /, since the sandbox opens what a path resolves to), and names compare
    case-folded, as macOS's file system does, so another spelling of a store can't reach it"""
    homes = dict.fromkeys((home, home.resolve()))
    stores = [(PurePosixPath(HOME) / name, [h / name for h in homes]) for name in CREDENTIALS]

    def folded(path: PurePosixPath | Path) -> tuple[str, ...]:
        return tuple(part.casefold() for part in path.parts)

    def reaches(path: tuple[str, ...], store: tuple[str, ...]) -> bool:
        shorter = min(len(path), len(store))
        return path[:shorter] == store[:shorter]  # the same path, or one holds the other

    def parse(value: list[object]) -> Paths:
        paths = _paths(value)
        for path in paths:
            spelled = [expand(path, h) for h in homes]
            targets = [folded(t) for t in dict.fromkeys((*spelled, *(s.resolve() for s in spelled)))]
            for named, places in stores:
                if any(reaches(t, folded(p)) for t in targets for p in places):
                    raise ShipmillError(f"{str(path)!r} reaches {named}, a credential store a grant can't open")
        return paths

    return parse


def _tunnels(value: list[object]) -> tuple[Tunnel, ...]:
    tunnels = tuple(Tunnel.parse(entry) for entry in value)
    seen: set[int] = set()
    for tunnel in tunnels:
        port = int(tunnel.local)
        if port in seen:
            raise ShipmillError(f"{LOCAL} {port} is given twice")
        seen.add(port)
    return tunnels
