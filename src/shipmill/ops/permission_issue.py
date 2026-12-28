"""Spec 060: the gate's sweep files one item per installation for the App's owner when an
optional permission (D-77) a repo of the installation needs is one the installation lacks.

The notice reads the installation through `forge.installation_reads`: it lists the repos, reads
each one's `.github/shipmill.toml` and its `shipmill-permission` issues. Every write goes through the
gate's own token, limited to its repo (D-14): the issue it files in its own repo when that repo
is the carrier, and the verified comment and close of an issue its own repo holds once the
installation grants the permission.

The carrier is the same for every gate of the installation (S-060-12): among the repos whose
config parses, sets this App's `[agents] app_id`, and needs the permission, a product's home
(`[product] repos`, spec 038) when exactly one is among them, else the first by full name with
case ignored. An issue by the App with the permission's pair (spec 160, `config_marks`) in any
repo of the installation, open or closed, means none is filed again (S-060-4). One by the App
with no permission pair, such as one in the legacy spelling, is unread (spec 160 D3): no sweep
parses it, so it counts as the item of every optional permission the installation lacks, and
none is filed beside it; a sweep never closes it on a grant, since nothing says which permission
it asks for, so the App's owner closes it.

A failure of the notice is its line's, never the tick's, as an upgrade proposal's is (S-060-8,
S-060-15)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AppRecord, Installation
from shipmill.domain.gate.app_permissions import OPTIONAL_PERMISSIONS, OptionalPermission, missing
from shipmill.domain.gate.sweep_writes import Notice
from shipmill.domain.items import item_marks
from shipmill.domain.items.label import ROLE
from shipmill.domain.items.label_registry import PERMISSION
from shipmill.domain.items.permission_item import InstalledRepo, PermissionItem
from shipmill.domain.marks import config_marks, thread_marks
from shipmill.policy import Settings
from shipmill.policy.agents import MAINTAINER
from shipmill.policy.gate_job import first_line
from shipmill.policy.settings import KEYS, judged
from shipmill.policy.table import CONFIG_PATH

LABEL = PERMISSION  # the label the gate finds the item by
ROLE_LABEL = ROLE + MAINTAINER  # a person's item, the maintainer role's (spec 036)


class Reads(Protocol):
    """What the notice reads of the App's installation, through its installation-wide token"""

    @property
    def app(self) -> AppRecord:
        """The App's slug and owner (GET /app)"""
        ...

    @property
    def installation(self) -> Installation:
        """The installation on the gate's repo: its permissions and page"""
        ...

    def repos(self) -> tuple[InstalledRepo, ...]:
        """Every repo of the installation"""
        ...

    def issues(self, repo: str) -> tuple[PermissionItem, ...]:
        """The repo's issues by the App labelled shipmill-permission, any state"""
        ...

    def config(self, repo: str) -> str | None:
        """The repo's .github/shipmill.toml on its default branch; None without one"""
        ...


class Writer(Protocol):
    """GitHub as the App, with the gate's token limited to its repo (D-14)"""

    def create_issue(self, title: str, body: str, labels: Sequence[str] = (), assignees: Sequence[str] = ()) -> int: ...

    def close_issue(self, number: int, comment: str) -> None: ...


class AppIdentity(Protocol):
    @property
    def app_id(self) -> int: ...


@dataclass(frozen=True, slots=True)
class Seams[I]:
    """What the notice reads and writes with, as tests pass fakes: the installation's reads,
    opened with the App's key, and GitHub as the App with the gate's repo-limited token"""

    reads: Callable[[I], Reads]
    writer: Callable[[I], Writer]


def mark(permission: OptionalPermission) -> config_marks.PermissionMark:
    """What the permission pair of the notice's item for permission says"""
    return config_marks.PermissionMark(permission.key, str(permission.access))


@dataclass(frozen=True, slots=True)
class Candidate:
    """A repo whose config turns the permission on: its name, and whether it is a product's home"""

    repo: str
    home: bool


def carrier(candidates: Sequence[Candidate]) -> Candidate:
    """S-060-12: the one home among the candidates, else the first by full name, case ignored"""
    homes = [c for c in candidates if c.home]
    if len(homes) == 1:
        return homes[0]
    return min(candidates, key=lambda c: (c.repo.lower(), c.repo))


def configured(text: str | None, repo: str, app_id: int) -> Settings | None:
    """The repo's config when it parses and sets this App's [agents] app_id; else None, since
    such a repo runs no gate of this App (S-060-13)"""
    if text is None:
        return None
    try:
        policy = judged(text, f"{repo}:{CONFIG_PATH}", tables=KEYS)
    except ShipmillError:  # a config that doesn't parse runs no gate: no candidate
        return None
    return policy if policy.agents is not None and policy.agents.app_id == app_id else None


def title(permission: OptionalPermission) -> str:
    return f"Grant the App {permission.named()} and accept it on its installation"


def body(permission: OptionalPermission, app: AppRecord, page: str, candidates: Sequence[Candidate], repo: str) -> str:
    """S-060-3: the `item check=yes` pair the check's readers read (spec 160), the permission's
    pair, the permission, what it serves, each candidate with the config that needs it, the two
    steps with their links, and the check"""
    repos = "\n".join(f"- `{c.repo}`: its `{permission.by}`" for c in candidates)
    return (
        f"{item_marks.pair(repo, check=True)}\n"
        f"{config_marks.permission_pair(mark(permission))}\n"
        f"The App `{app.slug}` asks for **{permission.named()}** as an optional permission, and its installation"
        f" doesn't grant it yet: {permission.serves}. These repos of the installation turn it on:\n\n"
        f"{repos}\n\n"
        "One accept covers every repo of the installation.\n\n"
        f"1. In the App's settings, set {permission.label} to {permission.access}: {app.permissions_page}\n"
        f"2. Accept the new permission on the installation's page: {page}\n\n"
        "## Check\n\n"
        f"`{cli_command()} doctor` in `{repo}` shows the `app` row as PASS for {permission.named()}, not WARN.\n"
    )


def verified(permission: OptionalPermission) -> str:
    """The verified comment the App closes a granted permission's item with: the `verified` pair
    (spec 160 part 3d), then why its check holds"""
    grants = f"The App's installation grants {permission.named()} now, so this item's check holds."
    return f"{thread_marks.pair(thread_marks.VERIFIED)}\n{grants}"


def _same(one: str, other: str) -> bool:
    return one.lower() == other.lower()


def notice(
    reads: Reads,
    writer: Callable[[], Writer],
    repo: str,
    app_id: int,
    maintainers: Sequence[str],
    dry_run: bool,
    table: tuple[OptionalPermission, ...] = OPTIONAL_PERMISSIONS,
) -> Notice:
    """One sweep's notice for the gate of repo, as spec 060's Later sweeps and The carrier say.
    writer is asked for only to write, and never on a dry run"""
    gone = missing(reads.installation.permissions, table)
    lacking = [p for p in table if p in gone]
    own = reads.issues(repo)
    parts: list[str] = []
    for permission in table:
        if permission in lacking:
            continue
        for item in own:  # S-060-6: granted now, and its item open here
            if item.open and item.asks(mark(permission)):
                if not dry_run:
                    writer().close_issue(item.number, verified(permission))
                parts.append(f"{'would close' if dry_run else 'closed'} #{item.number}")
    if not lacking:
        return Notice(tuple(parts))
    listed = reads.repos()
    names = [r.name for r in listed]
    filed = [*own, *(f for r in names if not _same(r, repo) for f in reads.issues(r))]
    policies: dict[str, Settings | None] = {}

    def policy(name: str) -> Settings | None:
        if name not in policies:
            policies[name] = configured(reads.config(name), name, app_id)
        return policies[name]

    for permission in lacking:
        counted = (f for f in filed if f.asks(mark(permission)) or f.mark is None)
        existing = sorted(counted, key=lambda f: (f.mark is None, f.repo.lower(), f.number))
        if existing:  # S-060-4: open or closed, here or in another repo; spec 160 D3: an unread one too
            first = existing[0]
            notes = [note for note, holds in (("closed", not first.open), ("unread", first.mark is None)) if holds]
            shown = f" ({', '.join(notes)})" if notes else ""
            parts.append(f"{permission.named()} in {first.name}{shown}")
            continue
        candidates = [
            Candidate(name, found.product is not None and bool(found.product.repos))
            for name in sorted((r.name for r in listed if not r.archived), key=str.lower)  # read-only: no gate files
            if (found := policy(name)) is not None and permission.needed(found)
        ]
        if not candidates:  # S-060-5, D-9
            parts.append(f"{permission.named()} needed by no repo")
            continue
        chosen = carrier(candidates)
        if not _same(chosen.repo, repo):  # S-060-12
            parts.append(f"carried by {chosen.repo}")
            continue
        if dry_run:
            parts.append(f"would file {permission.named()}")
            continue
        number = writer().create_issue(
            title(permission),
            body(permission, reads.app, reads.installation.settings, candidates, repo),
            (LABEL, ROLE_LABEL),
            tuple(maintainers),
        )
        parts.append(f"filed #{number} {permission.named()}")
    return Notice(tuple(parts))


@dataclass(frozen=True, slots=True)
class SweptPermissions:
    """What a sweep's notice did: the decision line's part, and what sweep.json keeps, None for
    a gate without an App and for a dry run, which write nothing"""

    line: str
    stored: Notice | None


NO_APP = "permissions: none read, [agents] sets no app_id"


def sweep_permissions[I: AppIdentity](
    seams: Seams[I], identity: I | None, repo: str, maintainers: Sequence[str], dry_run: bool
) -> SweptPermissions:
    """Spec 060 on the first tick after the gate's version changed (D-171): without the App it
    reads and writes nothing (D-54); a shipmill error, a refused token, read, or write, is the
    result's, never the tick's"""
    if identity is None:
        return SweptPermissions(NO_APP, None)
    try:
        reads = seams.reads(identity)
        done = notice(reads, lambda: seams.writer(identity), repo, identity.app_id, maintainers, dry_run)
    except ShipmillError as exc:
        failed = Notice(error=first_line(exc))
        return SweptPermissions(failed.line(), None if dry_run else failed)
    return SweptPermissions(done.line(), None if dry_run else done)
