"""Spec 169 slice 19 (S-169-30): the watch's rows of the shipmill plugin on this host (specs 031 and
039): the installs that apply to the repo against the latest release, the keyed ones that shadow the user
install, the person's shipmill on PATH, and a user skill that answers in place of the plugin's.
`store.watch_host` reads the host.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_release import PLUGIN, SHIPMILL_REPO, version_key
from shipmill.domain.gate.watch_row import PLUGIN_SHADOWING, SHIPMILL_VERSION, WatchRow, made

type Cli = Callable[[], Sequence[str]]
"""How the plugin runs its pinned shipmill, read only when a fix names it"""


# Spec 039: the one supported install is at user scope; its update refreshes the marketplace
# first (Claude Code updates from its local copy of it, #477) and names no folder. shipmill's
# plugin.USER_UPDATE and USER_INSTALL, the same text
USER_UPDATE = (
    f"claude plugin marketplace update {PLUGIN.partition('@')[2]} && claude plugin update {PLUGIN} --scope user"
)
USER_INSTALL = f"claude plugin install {PLUGIN} --scope user"
KEYED_SCOPES = ("local", "project")  # the scopes Claude Code keys an install on a folder at


def shadow_fix(user: bool, cli: Cli) -> str:
    """S-039-4, S-039-5: plugin-clean's dry run, run as the plugin pins the CLI (spec 031);
    without a user install, that install first"""
    clean = " ".join([*cli(), "plugin-clean"])
    return clean if user else f"{USER_INSTALL} && {clean}"


def plugin_fix(scope: str, user: bool, cli: Cli) -> str:
    """The fix for one install (spec 039): the user install's single update; a project- or
    local-scope one is removed with plugin-clean, never updated in its folder"""
    return shadow_fix(user, cli) if scope in KEYED_SCOPES else USER_UPDATE


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def shadowing_row(
    keyed: list[tuple[str, Path]],
    versions: dict[tuple[str, Path], str],
    user: bool,
    is_dir: Callable[[Path], bool],
    cli: Cli,
) -> WatchRow | None:
    """S-039-4: the project- and local-scope installs of the plugin given, the repo's or every
    one on the host (#764), at any version, as one row: their count, lowest and highest
    versions, folders, and how many of those are missing, with plugin-clean's fix. None without"""
    if not keyed:
        return None
    keys = {}
    for k in keyed:
        key = version_key(f"v{versions[k]}")
        if key is None:
            raise WatchRefused(f"{PLUGIN} {k[0]} install keyed on {k[1]} has version {versions[k]!r}")
        keys[versions[k]] = key
    found = sorted(keys, key=lambda v: keys[v])
    span = found[0] if len(found) == 1 else f"{found[0]} to {found[-1]}"
    folders = {p for _, p in keyed}
    missing = sum(1 for p in folders if not is_dir(p))
    installs = plural(len(keyed), "project- or local-scope install", "project- or local-scope installs")
    what = f"{installs} of {PLUGIN} ({span}, {plural(len(folders), 'folder', 'folders')}, {missing} missing)"
    fix = shadow_fix(user, cli)
    verb = "shadows" if len(keyed) == 1 else "shadow"
    said = f"{verb} the user install" if user else "with no user install to load in their place"
    finding = f"{what} {said}"  # #3818: what the row finds, without its fix
    return made(PLUGIN_SHADOWING, "plugin keyed", f"{finding}; {fix}", fix, finding=finding)


SESSION_PRECEDENCE = ("local", "project", "user", "managed")


def session_install(
    keyed: list[tuple[str, Path]], unkeyed: list[tuple[str, str]], versions: dict[tuple[str, Path], str], project: Path
) -> tuple[str, str] | None:
    """The scope and version of the install a session in the project loads (D-35), as
    shipmill's gate reads it (plugin.py's effective()): the most specific scope the plugin is
    installed at for the project, local, then project, then user, then managed; None without"""
    for scope in SESSION_PRECEDENCE:
        found = [versions[(s, p)] for s, p in keyed if s == scope and p == project]
        found += [v for s, v in unkeyed if s == scope]
        if len(found) > 1:
            raise WatchRefused(f"claude plugin list --json lists {PLUGIN} twice at {scope} scope for {project}")
        if found:
            return scope, found[0]
    return None


PATH_CLI = "shipmill on PATH"  # the subject of the person's CLI's SHIPMILL_OUTDATED row (#583)
UV_UPGRADE = "uv tool upgrade shipmill"  # the fix for a lagging `uv tool install shipmill`, shipmill's launchd.UPGRADE
ANSWER_SHOWN = 80  # characters of an answer that isn't `shipmill X.Y.Z` its row shows (#628)


@dataclass(frozen=True)
class PathCli:
    """The person's shipmill on PATH (#583): its path as PATH names it, and the version its
    --version printed; None for a release from before --version, which answers it exit 2, for
    one that never answered, whose reason is silent (a timeout, or it can't start), and for one
    that exits 0 printing something else, whose answer is its first line, bounded (#628)"""

    path: Path
    version: str | None
    silent: str | None = None
    answer: str | None = None


def shown_answer(stdout: str) -> str:
    """What a row shows of a --version answer that isn't `shipmill X.Y.Z`: its first line,
    cut to ANSWER_SHOWN characters; the row quotes it with control characters escaped"""
    lines = stdout.strip().splitlines()
    first = lines[0] if lines else ""
    return first if len(first) <= ANSWER_SHOWN else first[:ANSWER_SHOWN] + "..."


def path_cli_row(cli: PathCli, plugin: str, update: str) -> WatchRow | None:
    """S-031-26, S-031-27: the person's shipmill against the plugin a session loads (plugin, its
    version), one SHIPMILL_OUTDATED row when they differ. Older, or from before --version: uv's
    upgrade. Newer: the plugin is behind, so update, S-031-15's update of that install. None
    when they match. One that never answered is the row too, with its reason and uv's upgrade,
    and so is one whose exit 0 printed something else, with that answer quoted (#628)"""
    if cli.silent is not None:
        detail = f"{cli.path} doesn't answer shipmill --version: {cli.silent}, the plugin is {plugin}; {UV_UPGRADE}"
        return made("SHIPMILL_OUTDATED", PATH_CLI, detail, UV_UPGRADE)
    if cli.answer is not None:
        detail = f"{cli.path} answers shipmill --version with {cli.answer!r}, the plugin is {plugin}; {UV_UPGRADE}"
        return made("SHIPMILL_OUTDATED", PATH_CLI, detail, UV_UPGRADE)
    if cli.version is None:
        detail = f"{cli.path} predates shipmill --version, the plugin is {plugin}; {UV_UPGRADE}"
        return made("SHIPMILL_OUTDATED", PATH_CLI, detail, UV_UPGRADE)
    mine, theirs = version_key(f"v{cli.version}"), version_key(f"v{plugin}")
    if mine is None or theirs is None:
        raise WatchRefused(f"can't compare shipmill {cli.version!r} on PATH with the plugin's {plugin!r}")
    if mine == theirs:
        return None
    fix = UV_UPGRADE if mine < theirs else update
    return made("SHIPMILL_OUTDATED", PATH_CLI, f"{cli.path} is {cli.version}, the plugin is {plugin}; {fix}", fix)


def plugin_rows(
    plugins: object,
    marketplaces: object,
    latest: str,
    folders: list[Path],
    gates: list[Path] | None,
    session: Path | None,
    cli: Callable[[], PathCli | None] | None,
    counted: Sequence[Path] | None,
    *,
    is_dir: Callable[[Path], bool],
    resolve: Callable[[Path], Path],
    pinned_cli: Cli,
) -> list[WatchRow]:
    """The plugin's installs that apply to the repo, against the latest release: from `claude
    plugin list --json` and `claude plugin marketplace list --json`, parsed (None when claude
    isn't on PATH). An install applies at user scope, or at local or project scope in one of
    the folders (the projects Claude Code loads) or the gates. The user install behind the
    release is a SHIPMILL_OUTDATED row with its single update (S-039-2). The project- and
    local-scope installs keyed on a folder of counted (repo_folders, a repo's report), or with
    counted None on any folder of the host (shipmill factory's), at any version, are counted in
    one PLUGIN_SHADOWING row, whose fix is plugin-clean (S-039-4, #764): none is a row of its
    own. A folder is matched with symlinks resolved on both sides.
    session, the project a session in the gate's folder loads as, adds the install that
    session would load to SHIPMILL_VERSION, and says when it is behind; the gate reports it
    and still starts sessions (spec 031). cli, read only when a session loads an install, is
    the person's shipmill on PATH (path_cli), compared with that install's version (#583)"""
    newest = version_key(latest)
    if newest is None:
        raise WatchRefused(f"{SHIPMILL_REPO}'s latest release {latest!r} is not a version tag")
    if plugins is None:
        unread = "claude isn't on PATH, not read"
        return [made(SHIPMILL_VERSION, "shipmill", f"latest {latest}; plugin: {unread}", latest=latest, plugin=unread)]
    if not isinstance(plugins, list):
        raise WatchRefused("claude plugin list --json: expected a JSON array")
    installs = []
    keyed = []  # every scope and folder an install of the plugin is keyed on
    unkeyed = []  # the user- and managed-scope installs: scope and version
    versions = {}
    for e in plugins:
        if not isinstance(e, dict) or e.get("id") != PLUGIN:
            continue
        if not isinstance(e.get("scope"), str) or not isinstance(e.get("version"), str):
            raise WatchRefused(f"claude plugin list --json: {PLUGIN} install {e!r}")
        where = e.get("projectPath")
        if where is not None and not isinstance(where, str):
            raise WatchRefused(f"claude plugin list --json: {PLUGIN} install {e!r}")
        if where is not None:
            keyed.append((e["scope"], Path(where)))
            versions[(e["scope"], Path(where))] = e["version"]
        elif e["scope"] in ("user", "managed"):
            unkeyed.append((e["scope"], e["version"]))
        if e["scope"] == "user" or (where is not None and (Path(where) in folders or Path(where) in (gates or []))):
            installs.append((e["scope"], e["version"], where))
    user = any(scope == "user" for scope, _ in unkeyed)
    rows = []
    for scope, version, where in installs:
        key = version_key(f"v{version}")
        if key is None:
            raise WatchRefused(f"{PLUGIN} {scope} install has version {version!r}")
        if where is None and key < newest:  # a keyed install is the shadowing row's (S-039-4)
            rows.append(
                made("SHIPMILL_OUTDATED", f"plugin {scope}", f"{version}, latest {latest}; {USER_UPDATE}", USER_UPDATE)
            )
    # #3818: what the row says of the installs, with their folders for the detail and without them for
    # a line of its own (`plugin`), and the versions it names (`versions`)
    found = ", ".join(f"{scope} {version}" + (f" ({where})" if where else "") for scope, version, where in installs)
    bare = ", ".join(f"{scope} {version}" for scope, version, _ in installs)
    none = "not installed for this repo on this host"
    said, shown = [found or none], [bare or none]
    named = [version for _, version, _ in installs]
    loads: tuple[str, str] | None = None
    older = False  # #3818: the install a session loads is older than the latest release
    if session is not None:
        loads = session_install(keyed, unkeyed, versions, session)
        if loads is None:
            said.append(f"a session loads none ({session})")
            shown.append("a session loads none")
        else:
            key = version_key(f"v{loads[1]}")
            if key is None:
                raise WatchRefused(f"{PLUGIN} {loads[0]} install has version {loads[1]!r}")
            older = key < newest
            behind = f", older than {latest}" if older else ""
            said.append(f"a session loads {loads[0]} {loads[1]} ({session}){behind}")
            shown.append(f"a session loads {loads[0]} {loads[1]}{behind}")
            named += [loads[1], *([latest.removeprefix("v")] if behind else [])]
            person = None if cli is None else cli()
            if person is not None:
                row = path_cli_row(person, loads[1], plugin_fix(loads[0], user, pinned_cli))
                rows += [] if row is None else [row]
    own = None if counted is None else {resolve(p) for p in counted}
    shadows = [k for k in keyed if k[0] in KEYED_SCOPES and (own is None or resolve(k[1]) in own)]
    shadowing = shadowing_row(shadows, versions, user, is_dir, pinned_cli)
    rows += [] if shadowing is None else [shadowing]
    market = PLUGIN.partition("@")[2]
    for m in marketplaces if isinstance(marketplaces, list) else []:
        origin = m.get("repo") if isinstance(m, dict) and m.get("name") == market else None
        if isinstance(origin, str) and origin.lower() != SHIPMILL_REPO:
            said.append(f"marketplace source {origin}, now {SHIPMILL_REPO}")
            shown.append(said[-1])
    plugin = "; ".join(shown)
    detail = f"latest {latest}; plugin: {'; '.join(said)}"
    version = made(
        SHIPMILL_VERSION,
        "shipmill",
        detail,
        latest=latest,
        plugin=plugin,
        versions=tuple(named),
        loads=loads,
        session=session,
        behind=older,
    )
    return [version, *rows]


def skill_shadowed_row(name: str, path: Path, target: Path | None) -> WatchRow:
    """#236: the row of one of shipmill's skills, name, that the home folder's user skills hold at
    path, a link to target or, without one, a copy: a prompt's /<name> loads it in place of the
    plugin's. A person's fix in their home folder, never an agent's"""
    what, remove = ("a copy", f"rm -r {path}") if target is None else (f"a link to {target}", f"rm {path}")
    fix = f"remove it ({remove}) or call the skill as /shipmill:{name}"
    return made("SKILL_SHADOWED", name, f"{path} is {what}: /{name} loads it, not the plugin's; {fix}", fix)
