"""`shipmill gh --product OWNER/NAME`: which of a product's repos a call may name and what it may do there.
In the product's home the coordinator writes to a listed repo with the App's product token, but lands
nothing (spec 038, D-47); in a component a read token reads the product's other repos (spec 065, D-84).
Every refusal here comes before any token"""

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import NotInstalled, session_key
from shipmill.domain.gate.app_tokens import HELPERS, read_cache, with_home
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.grammar import is_plain_repo
from shipmill.forge.app_api import contents
from shipmill.forge.app_tokens import cached_read_token, mint_read
from shipmill.forge.gh_kind import API_LONG, API_SHORT, METHOD_FLAGS, is_read, scan
from shipmill.forge.gh_merge import named_repo
from shipmill.forge.gh_run import GhRunner
from shipmill.forge.writer import App, AppReach, Folder, as_app
from shipmill.host.app_key import require_key
from shipmill.host.gh_path import resolve_gh
from shipmill.host.git import Git
from shipmill.policy.agents import ProductConfig
from shipmill.policy.table import CONFIG_PATH


def bundled_repo_flag(args: Sequence[str]) -> str | None:
    """The first short-flag cluster in args that holds -R after another flag (`-sR x`, `-dRx`),
    which gh's flag parser reads as -R naming a repo, though `named_repo` can't tell its value
    from another flag's; None when there is none. Nothing after `--` is a flag"""
    for arg in args:
        if arg == "--":
            return None
        if arg.startswith("-") and not arg.startswith("--") and len(arg) > 2 and arg[1] != "R" and "R" in arg:
            return arg
    return None


# S-038-9, D-47: under --product, the groups whose commands write code or pull requests. A
# group in _READS runs only the subcommands named; one in _WRITES runs all but those named
_READS = {
    "pr": frozenset({"list", "view", "diff", "checks", "status"}),
    "release": frozenset({"list", "view"}),
    "repo": frozenset({"view", "list"}),
}
_WRITES = {"workflow": frozenset({"run"}), "run": frozenset({"rerun", "cancel"})}


def product_refusal(args: Sequence[str]) -> str | None:
    """The gh command `--product` refuses (`gh pr merge`), or None for one it runs. The command
    comes first and its subcommand right after it, so no flag can make gh read another
    subcommand than the one checked: gh's parser takes `pr -R list merge` as `pr merge`. An
    alias isn't read: an allowlisted group runs only the subcommands it names"""
    if not args:
        return None
    group = args[0]
    if group.startswith("-"):
        return f"gh {group}"
    if group not in _READS and group not in _WRITES:
        return None
    sub = args[1] if len(args) > 1 else None
    if sub is None or sub.startswith("-"):
        return f"gh {group}" if sub is None else f"gh {group} {sub}"
    if group in _READS and sub not in _READS[group]:
        return f"gh {group} {sub}"
    if group in _WRITES and sub in _WRITES[group]:
        return f"gh {group} {sub}"
    return None


# S-065-7, D-84: under --product in a component, the commands its read token runs: a group runs
# only the subcommands named, or any (None); every other command is refused, so a gh command
# added later is refused until it is listed. `api` runs with no method or GET alone
_COMPONENT_READS: Mapping[str, frozenset[str] | None] = {
    "issue": frozenset({"list", "view", "status"}),
    "pr": frozenset({"list", "view", "diff", "checks", "status"}),
    "label": frozenset({"list"}),
    "release": frozenset({"list", "view"}),
    "repo": frozenset({"view", "list"}),
    "workflow": frozenset({"list", "view"}),
    "run": frozenset({"list", "view", "watch"}),
    "search": None,
}


def read_refusal(args: Sequence[str]) -> str | None:
    """The gh command a component's `--product` refuses (`gh issue comment`, `gh api -X POST`),
    or None for one it runs. The command comes first and its subcommand right after it, as
    `product_refusal` reads them, so no flag can make gh run another subcommand than the one
    checked. `api` is refused with any -X/--method other than GET, in every form gh reads
    (`-X POST`, `-XPOST`, `-X=POST`, `--method POST`, `--method=POST`); a write it makes without
    one (a GraphQL mutation, a field that makes it POST) is the token's to refuse"""
    if not args:
        return "gh"
    group = args[0]
    if group == "api":
        _, flags = scan(args[1:], API_LONG, API_SHORT)
        methods = [value for name, value in flags if name in METHOD_FLAGS]
        refused = next((m for m in methods if m.upper() != "GET"), None)
        return None if refused is None else f"gh api -X {refused}"
    if group.startswith("-") or group not in _COMPONENT_READS:
        return f"gh {group}"
    subs = _COMPONENT_READS[group]
    if subs is None:
        return None
    sub = args[1] if len(args) > 1 else None
    if sub is None or sub not in subs:
        return f"gh {group}" if sub is None else f"gh {group} {sub}"
    return None


# -- the coordinator, in the product's home --------------------------------------------------------


def coordinator(root: Path, repo: str, what: str) -> tuple[Path, tuple[str, ...], tuple[str, ...]]:
    """Spec 038: the home repo's checkout, the listed repos of repo's owner, and the repos one
    product token covers: those, plus the home repo when it has their owner (S-038-8, #1032).
    Exits 2 in a component (S-065-7), in a repo its own [product] names (S-038-3), and
    without [product] repos or with repo not listed (S-038-5, S-038-9); all before any token
    is minted"""
    if not is_plain_repo(repo):
        raise ShipmillError(f"{what} needs owner/name of letters, digits, '.', '-', or '_'; got {repo!r}")
    if not root.is_dir():
        raise ShipmillError(f"--repo {root} is not a folder")
    folder = Folder.of(root)
    if folder.top is None or not folder.readable:
        raise ShipmillError(
            f"{what} needs the product's home checkout, and git can't read {root}; `git -C {root} status` names why"
        )
    top = folder.top
    product = ProductConfig.load(top)
    if product is None:
        raise ShipmillError(f"{what} needs [product] repos in {CONFIG_PATH}; {top} has no [product] table")
    product.refuse_product()
    origin = folder.origin()
    product.refuse_self(origin)
    listed = product.coordinated(repo, what)
    return top, listed, with_home(listed, origin)


@dataclass(frozen=True, slots=True)
class Coordinated:
    """A call the coordinator may make: the home's checkout, the repo gh works on, the repos the token
    covers, and the App it comes from"""

    top: Path
    target: str
    covered: tuple[str, ...]
    app: App

    @property
    def bucket(self) -> Bucket:
        return self.app.bucket(self.target)

    def env(self, environ: Mapping[str, str]) -> dict[str, str]:
        """gh's env: the product token, and GH_REPO naming the repo, never the checkout's origin"""
        return {**as_app(environ, self.app.product_token(self.covered), self.bucket.name), "GH_REPO": self.target}


def coordinated(
    root: Path,
    wanted: str,
    args: Sequence[str],
    reach: AppReach,
    environ: Mapping[str, str],
    home: Path,
    key: Path | None,
) -> Coordinated:
    """S-038-9: a call in the home's checkout, with the token over the listed repos of wanted's owner, and the
    home when it has that owner (S-038-8, #1032), so a write that names both a home-repo issue and a listed
    repo's (a sub-issue) sees both. Refused in a component, without [product] repos, for a repo not listed,
    for a -R naming a repo not listed or of another owner (the home included: its own calls go through the
    session's gh), and for a command that writes code or pull requests (D-47)"""
    what = f"gh --product {wanted}"
    top, repos, covered = coordinator(root, wanted, what)
    refused = product_refusal(args)
    if refused is not None:
        raise ShipmillError(
            f"{refused} under --product is refused: the coordinator never changes files, pushes, opens, edits, "
            "or merges a pull request, or runs a workflow outside the home repo (D-47); name the gh command "
            "first and its subcommand right after it, from the ones that read"
        )
    _unbundled(args, "[product] repos (D-47)")
    named = named_repo(args)
    if named is not None and named.lower() not in {r.lower() for r in repos}:
        raise ShipmillError(
            f"gh's -R {named} isn't a listed repo of {wanted.partition('/')[0]}, which the token for "
            f"{wanted} covers: {', '.join(repos)}; name it with --product (D-47)"
        )
    agents = Folder.of(top).agents()
    if not is_read(args):
        agents.refuse_unknown()
    app_id = agents.app_id
    if app_id is None:
        raise ShipmillError(f"{what} needs [agents] app_id in {CONFIG_PATH}; the product's token comes from that App")
    return Coordinated(top, named or wanted, covered, App(app_id, top, reach, environ, home, key))


def session_gh(top: Path, environ: Mapping[str, str]) -> Path:
    """The gh on PATH but for the session's own helper, which comes first there and would put the session's
    token over the product's"""
    return resolve_gh(_state(top) / HELPERS, environ.get("PATH", ""))


def _state(top: Path) -> Path:
    return Git(top).common_dir() / "shipmill"


def _unbundled(args: Sequence[str], against: str) -> None:
    bundled = bundled_repo_flag(args)
    if bundled is not None:
        raise ShipmillError(
            f"gh's {bundled} bundles -R with another flag; under --product write -R owner/name on its own, so the "
            f"repo it names can be checked against {against}"
        )


# -- a component's reads ---------------------------------------------------------------------------


def component_home(root: Path) -> tuple[Path, str] | None:
    """Spec 065: the checkout's top and its [product] home when its config sets one; None for
    any other checkout, and for a folder or checkout git can't read, which `coordinated` refuses.
    A malformed config is refused here as it is there"""
    if not root.is_dir():
        return None
    folder = Folder.of(root)
    if folder.top is None or not folder.readable:
        return None
    product = ProductConfig.load(folder.top)
    return None if product is None or product.home is None else (folder.top, product.home)


def _no_read_set(component: str, home: str, why: str) -> ShipmillError:
    """S-065-3: the refusal of a read token over the set, naming D-84 and the fix"""
    return ShipmillError(
        f"gh --product reads no repo of {home}'s product: {why}, so this component's read token covers nothing "
        f'beyond the home (D-84); fix: add "{component}" to [product] repos in {home}\'s {CONFIG_PATH}'
    )


def _read_set(
    component: str, product_home: str, owner: str, reach: AppReach, app_id: int, key: Path
) -> tuple[str, ...]:
    """S-065-1, S-065-2, S-065-3: the repos of owner one read token covers: the home and every
    repo the home's own [product] repos lists, save the component, read from the home's config on
    its default branch with a read token over the home alone. The component's own config adds
    only the home. A home that doesn't list the component (case ignored), or whose config is
    missing or can't be parsed, exits 2 naming D-84 and the fix"""
    now = dt.datetime.now(dt.UTC)
    alone = mint_read(app_id, (product_home,), key, now, reach.signer, reach.api)
    where = f"{product_home}:{CONFIG_PATH}"
    try:
        text = contents(product_home, str(CONFIG_PATH), alone.value, reach.api)
        found = None if text is None else ProductConfig.of_text(text, where)
    except ShipmillError as exc:
        raise _no_read_set(component, product_home, f"{where} can't be read ({exc})") from None
    if text is None:
        raise _no_read_set(component, product_home, f"GitHub has no {where} on its default branch")
    if found is None or not found.lists(component):
        raise _no_read_set(component, product_home, f"its [product] repos doesn't list {component}")
    candidates = (product_home, *found.repos)
    return tuple(
        r for r in candidates if r.partition("/")[0].lower() == owner.lower() and r.lower() != component.lower()
    )


def read_other(
    checkout: tuple[Path, str],
    wanted: str,
    args: Sequence[str],
    reach: AppReach,
    environ: Mapping[str, str],
    user_home: Path,
    key: Path | None,
    run: GhRunner,
) -> int:
    """Spec 065, D-84: in a component, gh with the read token over the product's repos of
    wanted's owner, the home and every repo the home lists, save the component. Before gh runs
    it exits 2 for wanted naming the component itself or a repo outside the set, a -R outside the
    set or of another owner, a config without [agents] app_id, and every command that writes
    (S-065-6, S-065-7). gh works on -R's repo, else on wanted: GH_REPO names it. The token goes
    to gh in GH_TOKEN alone, and is cached apart from the session's and the coordinator's"""
    top, product_home = checkout
    what = f"gh --product {wanted}"
    if not is_plain_repo(wanted):
        raise ShipmillError(f"{what} needs owner/name of letters, digits, '.', '-', or '_'; got {wanted!r}")
    component = Folder.of(top).origin()
    if component is None:
        raise ShipmillError(
            f"{what}: {top}'s origin isn't a GitHub repo, so the component reading can't be told (D-84)"
        )
    ProductConfig(home=product_home).refuse_self(component)  # S-038-3
    if wanted.lower() == component.lower():
        raise ShipmillError(
            f"{what} names this checkout's own repo; a component reads its own repo with `{cli_command()} gh`, and "
            "--product only its product's other repos (D-84)"
        )
    refused = read_refusal(args)
    if refused is not None:
        raise ShipmillError(
            f"{refused} under --product is refused: this repo is a component of {product_home}, whose session reads "
            "its product's other repos and writes nothing there (D-84); name the gh command first and its "
            "subcommand right after it, from the ones that read"
        )
    _unbundled(args, "the product's repos (D-84)")
    owner = wanted.partition("/")[0]
    named = named_repo(args)
    if named is not None and named.partition("/")[0].lower() != owner.lower():
        raise ShipmillError(
            f"gh's -R {named} isn't a repo of {owner}, whose read token --product {wanted} asks for; name it with "
            "--product (D-84)"
        )
    target = wanted if named is None else named
    app_id = Folder.of(top).agents().app_id
    if app_id is None:
        raise ShipmillError(f"{what} needs [agents] app_id in {CONFIG_PATH}; the read token comes from that App (D-84)")
    path = require_key(key or session_key(app_id, environ, user_home))
    needed = (wanted,) if named is None or named.lower() == wanted.lower() else (wanted, named)
    cache = _state(top) / read_cache(owner)
    now = dt.datetime.now(dt.UTC)
    cached = cached_read_token(reach.kept, cache, needed, app_id, now)
    if cached is None:
        covered = _read_set(component, product_home, owner, reach, app_id, path)
        outside = [r for r in needed if r.lower() not in {c.lower() for c in covered}]
        if outside:
            listed = ", ".join(covered) or "none"
            raise ShipmillError(
                f"{what} names {outside[0]}, which isn't {product_home} or a repo its [product] repos lists, save this "
                f"one; the read token for {owner} covers: {listed} (D-84)"
            )
        try:
            cached = mint_read(app_id, covered, path, now, reach.signer, reach.api)
        except NotInstalled as exc:
            raise ShipmillError(f"{exc}; install it with `{cli_command()} app-install {' '.join(covered)}`") from None
        reach.kept.save_product_token(cache, cached)
    bucket = Bucket.app(app_id, owner).name  # S-155-3: the read token's, the App's on wanted's owner
    env = {**as_app(environ, cached.value, bucket), "GH_REPO": target}
    return run([str(session_gh(top, environ)), *args], env)
