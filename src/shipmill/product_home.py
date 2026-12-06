"""Spec 071: a component reads its product's direction, the home's docs/product.md and the
files under docs/product/ its moved sections link, as committed on the home's default branch.
It reads them through spec 065's read token (D-84): an installation token of the App over the
home repo alone, asking only reads, whose every request is a GET of the contents API on the
home. A token is minted only while the home's .github/shipmill.toml lists the component
(S-065-3), and is reused from, and saved to, the component's read-token cache. Whatever keeps
the home's direction from being read exits 2 naming the home and the fix (S-071-7).

Spec 104: `status --item`'s search of the product's repos for what waits on the item reads the
home's config once, through the command's own reads (product_search)"""

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.agents import ProductConfig, app_id_of
from shipmill.app import (
    APP_KEY,
    Api,
    NotInstalled,
    Signer,
    cached_read_token,
    contents,
    install_fix,
    mint_read,
    read_cache,
    require_key,
    save_product_token,
    session_key,
)
from shipmill.config import CONFIG_PATH
from shipmill.errors import ReleaseError
from shipmill.gate import StateRunner, last_line, state_dir
from shipmill.gitrepo import Git
from shipmill.item_links import ProductSearch, cleaned, gh_search
from shipmill.product import Fetch, Inherited, read_home
from shipmill.product import home_refusal as _refused


@dataclass(frozen=True, slots=True)
class HomeReach:
    """What a component reaches its home with: GitHub's REST API, the JWT's signer, this
    process's environment (SHIPMILL_APP_KEY), and the user's home, under which the App's key
    lies by default"""

    api: Api
    signer: Signer
    environ: Mapping[str, str]
    home: Path


def inherited(root: Path, home: str, component: str | None, reach: HomeReach, now: dt.datetime) -> Inherited:
    """The product's direction for the component checked out at root, whose [product] home is
    home and whose GitHub repo is component (None when its origin can't be told)"""
    return read_home(home, _fetcher(root, home, component, reach, now))


def _fetcher(root: Path, home: str, component: str | None, reach: HomeReach, now: dt.datetime) -> Fetch:
    if component is None:
        raise _refused(
            home,
            "this checkout's origin isn't a GitHub repo, so the component reading can't be told (D-84)",
            "point origin at the component's GitHub repo",
        )
    app_id = app_id_of(root)
    if app_id is None:
        raise _refused(
            home,
            f"{CONFIG_PATH} sets no [agents] app_id, and the read token comes from that App (spec 065)",
            f"set [agents] app_id in {CONFIG_PATH}",
        )
    cache = state_dir(Git(root)) / read_cache(home.partition("/")[0])
    cached = cached_read_token(cache, (home,), app_id, now)
    if cached is not None:
        token = cached.value
    else:
        key = session_key(app_id, reach.environ, reach.home)
        try:
            require_key(key)
            minted = mint_read(app_id, (home,), key, now, reach.signer, reach.api)
        except NotInstalled as exc:
            raise _refused(home, f"the read token can't be minted: {exc}", f"run `{install_fix(home)}`") from None
        except ReleaseError as exc:
            first = str(exc).splitlines()[0]
            raise _refused(
                home,
                f"the read token can't be minted: {first}",
                f"put the App's key at {key} or name it in {APP_KEY}, and check the App's installation on {home}",
            ) from None
        token = minted.value
        _require_listed(home, component, token, reach.api)
        save_product_token(cache, minted)

    def fetch(file: str) -> str | None:
        try:
            return contents(home, file, token, reach.api)
        except ReleaseError as exc:
            raise _refused(home, f"{home}:{file} can't be read ({exc})", "retry once GitHub answers") from None

    return fetch


def product_search(
    top: Path, repo: str, bot_login: str | None, run: StateRunner
) -> tuple[ProductSearch | None, str | None]:
    """S-104-8, S-104-9: the search `status --item`'s blocks: makes in the product's repos other
    than repo, through run, the command's own reads (spec 112's read token where the App is
    configured, D-84: it reads, never writes): with [product] repos, those repos; with [product]
    home, the home and the repos the home's config on its default branch lists, read once, only
    while it lists repo. None with no [product], or no other repo; None and why when the
    product's repos can't be read"""
    try:
        product = ProductConfig.load(top)
    except ReleaseError as exc:
        return None, f"{CONFIG_PATH}'s [product] can't be read: {_first(exc)}"
    if product is None:
        return None, None
    named = product.repos
    if product.home is not None:
        where = f"{product.home}:{CONFIG_PATH}"
        try:
            text = home_config(product.home, run)
            found = None if text is None else ProductConfig.of_text(text, where)
        except ReleaseError as exc:
            return None, f"{where} can't be read: {_first(exc)}"
        if text is None:
            return None, f"GitHub has no {where} on its default branch"
        if found is None or not found.lists(repo):
            return None, f"{where}'s [product] repos doesn't list {repo}, so the product's repos aren't read (D-84)"
        named = (product.home, *found.repos)
    others = tuple({r.casefold(): r for r in named if r.casefold() != repo.casefold()}.values())
    return (ProductSearch(others, gh_search(run), bot_login), None) if others else (None, None)


def home_config(home: str, run: StateRunner) -> str | None:
    """The home's config on its default branch, one read through run; None when GitHub has none
    (404), any other failure raising its first line"""
    cmd = [
        "gh",
        "api",
        f"repos/{home}/contents/{CONFIG_PATH.as_posix()}",
        "-H",
        "Accept: application/vnd.github.raw+json",
    ]
    proc = run(cmd)
    if proc.returncode == 0:
        return proc.stdout
    if "HTTP 404" in proc.stderr:
        return None
    raise ReleaseError(last_line(proc.stderr) or f"gh api repos/{home}/contents exited {proc.returncode}")


def _first(exc: ReleaseError) -> str:
    return cleaned((str(exc).strip().splitlines() or ["no reason given"])[0])


def _require_listed(home: str, component: str, token: str, api: Api) -> None:
    """S-065-3: the home's config on its default branch lists the component"""
    where = f"{home}:{CONFIG_PATH}"
    fix = f'add "{component}" to [product] repos in {home}\'s {CONFIG_PATH}'
    try:
        text = contents(home, str(CONFIG_PATH), token, api)
        found = None if text is None else ProductConfig.of_text(text, where)
    except ReleaseError as exc:
        raise _refused(home, f"{where} can't be read ({exc})", fix) from None
    if text is None:
        raise _refused(home, f"GitHub has no {where} on its default branch", fix)
    if found is None or not found.lists(component):
        raise _refused(home, f"its [product] repos doesn't list {component} (D-84)", fix)
