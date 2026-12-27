"""The sandbox of one headless launch (spec 087), built as the launch starts: the host paths it
is built from, [agents.sandbox] as origin's default branch declares it, the checks that fail the
tick before any session is stopped, and what the item's labels grant. `host.sandbox` holds the
settings themselves. Lifted from `gate.py` (spec 173)"""

import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.app_identity import APP_KEY
from shipmill.host.git import Git
from shipmill.host.plugin import session_project
from shipmill.host.sandbox import Sandbox, Unconfined, Where, confinement, editable, launch, widening
from shipmill.host.sandbox_grant import Grant, GrantReads, granted
from shipmill.policy.sandbox import GrantKind, SandboxConfig
from shipmill.policy.table import CONFIG_PATH, loads

# [agents.sandbox.grant] as the launch reads it (None without it) -> the kinds its item was granted
Granting = Callable[[SandboxConfig | None], Collection[GrantKind]]


class Sandboxer(Protocol):
    """The session's env, the grant of its item (spec 087, Per item; None: none), and the
    session's own worktree above max_sessions 1 (spec 116; None: the gate's checkout) -> its
    sandbox, read at the launch"""

    def __call__(
        self, env: Mapping[str, str] | None, granting: Granting | None = None, tree: Path | None = None, /
    ) -> Sandbox: ...


def trusted_sandbox(git: Git, platform: str = sys.platform) -> SandboxConfig:
    """S-087-8: [agents.sandbox] as the config at origin's default branch has it, fetched first
    and read from git at that ref, never from the working tree, which a session may have
    changed (D-16); empty without the config, an [agents] table, or the table. A malformed key
    is dropped, so the session runs narrower (D-64), and so are local_ports and the tunnels off
    macOS (S-087-26); the tick names both from its own read of the config"""
    branch = git.default_branch()
    where = f"{CONFIG_PATH} at origin/{branch}"
    text = git.config_at(branch)  # fetched and read once a tick (D-158); the branch only inside a refspec (#889)
    if text is None:
        return SandboxConfig()
    agents = loads(text, where).get("agents")
    if not isinstance(agents, dict) or "sandbox" not in agents:
        return SandboxConfig()
    declared, _ = SandboxConfig.parse(agents["sandbox"], f"{where} [agents]")
    opened, _ = declared.on_host(platform)
    return opened


def sandbox_where(git: Git, repo: str, home: Path, ledger: Path | None = None, tree: Path | None = None) -> Where:
    """The host paths a sandboxed launch in git's checkout is built from: the checkout, its git
    common dir as git names it (a linked worktree's differs from the checkout's .git), the main
    working tree, the state dir, and ledger, the host's GitHub ledger (S-114-3). tree, the
    session's own worktree above max_sessions 1, takes the checkout's place (S-116-11): it
    shares the checkout's common dir, so every other path stays"""
    common = Path(git.run("rev-parse", "--path-format=absolute", "--git-common-dir").strip()).resolve()
    checkout = (git.root if tree is None else tree).resolve()
    main = session_project(checkout, str(common))
    return Where(home, checkout, common, main, common / "shipmill", repo, ledger)


def sandbox_preflight(where: Where, declared: SandboxConfig, confines: Callable[[], Unconfined | None]) -> None:
    """Before a sandboxed launch: a host that can't confine (S-087-17), then a settings file
    that would widen the session's sandbox (S-087-13), fails the tick with its fix, before any
    session is stopped or started"""
    unconfined = confines()
    if unconfined is not None:
        raise unconfined.error()
    widened = widening(where.checkout, where.home, editable(where, declared))
    if widened is not None:
        raise widened.error()


def sandbox_for(
    git: Git,
    repo: str,
    home: Path,
    state_files: Sequence[str],
    declared: Callable[[Git], SandboxConfig] = trusted_sandbox,
    confines: Callable[[], Unconfined | None] = confinement,
    ledger: Path | None = None,
) -> Sandboxer:
    """Spec 087: the sandbox of a headless launch in git's checkout, built at the launch from
    sandbox_where's paths, the App key the session's env names, and declared's
    [agents.sandbox], once sandbox_preflight passes; state_files, the entries the gate writes in
    its state dir, which the session may not write (S-087-6); ledger, the host's GitHub ledger, is
    writable (S-114-3); confines asks whether the host can confine at all. granting, given the
    declared [agents.sandbox.grant], names the kinds a trusted person granted the launch's item
    (S-087-22), read after the preflight, so a host that can't confine reads no label. tree,
    the session's own worktree above max_sessions 1, is its checkout (S-116-11)"""

    def build(env: Mapping[str, str] | None, granting: Granting | None = None, tree: Path | None = None, /) -> Sandbox:
        where = sandbox_where(git, repo, home, ledger, tree)
        found = declared(git)
        sandbox_preflight(where, found, confines)
        key = None if env is None or not env.get(APP_KEY) else Path(env[APP_KEY])
        kinds = () if granting is None else granting(found.grant)
        return launch(where, found, key, state_files, kinds)

    return build


def item_granting(
    numbers: Collection[int] | None, reads: GrantReads, app_login: str | None, found: list[Grant]
) -> Granting | None:
    """Spec 087, Per item: the grant of a launch that hands one issue or pull request, read
    when the sandbox is built, with what it read put in found; numbers, the subjects of the
    launch's one item. None for an item that names no subject or several, which reads no label
    and opens nothing"""
    if numbers is None or len(numbers) != 1:
        return None
    (number,) = numbers

    def granting(table: SandboxConfig | None) -> Collection[GrantKind]:
        found[:] = [granted(number, table, reads, app_login)]
        return found[0].kinds

    return granting
