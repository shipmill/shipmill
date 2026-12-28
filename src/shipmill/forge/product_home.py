"""Spec 071: the files of a product's home as a component reads them, on the home's default branch,
through spec 065's read token (D-84): an installation token of the App over the home repo alone, for
reads alone. A token is minted only while the home's config lists the component (S-065-3), and is
reused from, and saved to, the component's cache. Whatever keeps a file from being read is refused
naming the home and the fix (S-071-7)"""

import datetime as dt
import functools
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY, NotInstalled, session_key
from shipmill.domain.gate.app_tokens import home_read_cache
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.forge.app_api import Api, UrllibApi, contents
from shipmill.forge.app_installation import install_fix
from shipmill.forge.app_tokens import cached_read_token, mint_read
from shipmill.host import checkout
from shipmill.host.app_key import Openssl, Signer, require_key
from shipmill.host.origin_head import state_folder
from shipmill.policy import direction
from shipmill.policy.agents import ProductConfig
from shipmill.policy.direction import DIRECTION, Direction, Problem
from shipmill.policy.settings import Settings
from shipmill.policy.table import CONFIG_PATH

type Texts = Callable[[str], str | None]
"""A file's text by its path in the home repo, None when its default branch has none"""


@dataclass(frozen=True, slots=True)
class HomeReach:
    """What a component reaches its home with: GitHub's REST API, the JWT's signer, the environment
    that may name the App's key, the user's home, under which the key lies by default, and the tokens
    this host keeps"""

    environ: Mapping[str, str]
    home: Path
    api: Api
    signer: Signer
    kept: KeptTokens

    @classmethod
    def of_host(cls, environ: Mapping[str, str], home: Path, kept: KeptTokens) -> HomeReach:
        return cls(environ, home, UrllibApi(), Openssl(), kept)


class HomeUnread(ShipmillError):
    """A file of the home that can't be read: why, and the fix"""

    def __init__(self, why: str, fix: str) -> None:
        super().__init__(why, fix)
        self.why, self.way_out = why, fix


def unread(home: str, why: str, fix: str) -> ShipmillError:
    """S-071-7: the product's direction can't be read: the home, why, the fix, and how to go on
    without the home"""
    return ShipmillError(
        f"{home}'s product direction can't be read, so nothing of this component's is given either: {why}",
        f"{fix}, or pass --local to read only this checkout's {DIRECTION} (spec 071)",
    )


@dataclass(frozen=True, slots=True)
class Component:
    """The component that reads: its GitHub repo, None when its origin can't be told; its App; and the
    folder its read token is kept in, the gate's state folder, None outside a git checkout"""

    repo: str | None
    app_id: int | None
    state: Path | None


def home_texts(home: str, component: Component, reach: HomeReach, now: dt.datetime) -> Texts:
    """The home's files, each read once, for the component; one that can't be read is refused as the
    product's direction (S-071-7)"""
    try:
        read = _files(home, component, reach, now)
    except HomeUnread as exc:
        raise unread(home, exc.why, exc.way_out) from None

    @functools.cache
    def text(file: str) -> str | None:
        try:
            return read(file)
        except HomeUnread as exc:
            raise unread(home, exc.why, exc.way_out) from None

    return text


def product_repos(home: str, component: Component, reach: HomeReach, now: dt.datetime) -> tuple[str, ...]:
    """The repos that the home's `[product] repos` lists on its default branch, read anew, so one the home
    has just listed counts (D-241). `HomeUnread` where they can't be read or don't name the component"""
    return _listing(home, component.repo, _files(home, component, reach, now)(CONFIG_PATH.as_posix()))


def _files(home: str, component: Component, reach: HomeReach, now: dt.datetime) -> Texts:
    if component.repo is None or component.state is None:
        raise HomeUnread(
            "this checkout's origin isn't a GitHub repo, so the component reading can't be told (D-84)",
            "point origin at the component's GitHub repo",
        )
    if component.app_id is None:
        raise HomeUnread(
            f"{CONFIG_PATH} sets no [agents] app_id, and the read token comes from that App (spec 065)",
            f"set [agents] app_id in {CONFIG_PATH}",
        )
    token = _token(home, component.repo, component.app_id, component.state, reach, now)

    def text(file: str) -> str | None:
        try:
            return contents(home, file, token, reach.api)
        except ShipmillError as exc:
            raise HomeUnread(f"{home}:{file} can't be read ({exc})", "retry once GitHub answers") from None

    return text


def _token(home: str, component: str, app_id: int, state: Path, reach: HomeReach, now: dt.datetime) -> str:
    """The kept read token, or a new one, kept once the home's config is seen to list the component"""
    cache = state / home_read_cache(home.partition("/")[0])
    cached = cached_read_token(reach.kept, cache, (home,), app_id, now)
    if cached is not None:
        return cached.value
    key = session_key(app_id, reach.environ, reach.home)
    try:
        require_key(key)
        minted = mint_read(app_id, (home,), key, now, reach.signer, reach.api)
    except NotInstalled as exc:
        raise HomeUnread(f"the read token can't be minted: {exc}", f"run `{install_fix(home)}`") from None
    except ShipmillError as exc:
        raise HomeUnread(
            f"the read token can't be minted: {str(exc).splitlines()[0]}",
            f"put the App's key at {key} or name it in {APP_KEY}, and check the App's installation on {home}",
        ) from None
    _require_listed(home, component, minted.value, reach.api)
    reach.kept.save_product_token(cache, minted)
    return minted.value


def _require_listed(home: str, component: str, token: str, api: Api) -> None:
    """S-065-3: the home's config on its default branch lists the component"""
    try:
        text = contents(home, CONFIG_PATH.as_posix(), token, api)
    except ShipmillError as exc:
        raise HomeUnread(f"{home}:{CONFIG_PATH} can't be read ({exc})", _add(home, component)) from None
    _listing(home, component, text)


def _listing(home: str, component: str | None, text: str | None) -> tuple[str, ...]:
    """The repos that the text of the home's config lists, the component among them"""
    where, fix = f"{home}:{CONFIG_PATH}", _add(home, component)
    if text is None:
        raise HomeUnread(f"GitHub has no {where} on its default branch", fix)
    try:
        found = ProductConfig.of_text(text, where)
    except ShipmillError as exc:
        raise HomeUnread(f"{where} can't be read ({exc})", fix) from None
    if found is None or component is None or not found.lists(component):
        raise HomeUnread(f"its [product] repos doesn't list {component} (D-84)", fix)
    return found.repos


def _add(home: str, component: str | None) -> str:
    return f'add "{component}" to [product] repos in {home}\'s {CONFIG_PATH}'


def home_direction(home: str, texts: Texts) -> Direction:
    """The product's direction, by the grammar a repo's own is read by. A home without
    docs/product.md, or whose direction breaks the grammar, is refused (S-071-7); the home serves no
    product above it, so a serves line there breaks it too"""
    if texts(DIRECTION.as_posix()) is None:
        raise unread(
            home,
            f"GitHub has no {DIRECTION} on {home}'s default branch",
            f"ask the maintainer to write {home}'s {DIRECTION} (spec 024)",
        )
    reading = direction.read(texts)
    above = "a serves line names a component's product goals; the product's home serves none"
    problems = (*reading.problems, *(Problem(s.path, s.line, above) for s in reading.served))
    if problems or reading.direction is None:
        listed = "".join(f"\n  {home}:{problem}" for problem in problems)
        raise unread(
            home,
            f"its {DIRECTION} on its default branch breaks the grammar of spec 024:{listed}",
            f"ask the maintainer to fix it (`{cli_command()} product check` in {home}'s checkout names each line)",
        )
    return reading.direction


def inherited(
    root: Path, settings: Settings | None, reach: HomeReach, now: dt.datetime
) -> tuple[str, Direction] | None:
    """The home repo and the product's direction, for the component checked out at root with these
    settings; None in a repo whose config names no home"""
    if settings is None or settings.product is None or settings.product.home is None:
        return None
    home = settings.product.home
    app_id = None if settings.agents is None else settings.agents.app_id
    component = Component(checkout.origin(root), app_id, state_folder(root))
    return home, home_direction(home, home_texts(home, component, reach, now))
