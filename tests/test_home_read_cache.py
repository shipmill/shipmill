"""#3771: a component's home read (spec 071) keeps its token over the home alone in its own cache,
`app-token-home-<owner>.json`, so `read_cache(owner)` holds only the read token `gh --product`
minted over the product's read set (S-065-5), and a `gh --product <home>` read never takes the
home-only token. No test reaches the network: GitHub is ReadApi"""

import datetime as dt
from pathlib import Path

import pytest

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_tokens import CACHE, home_read_cache, product_cache, read_cache
from shipmill.forge.product_home import Component, HomeReach, product_repos
from shipmill.host.git import Git, state_dir
from shipmill.store.app_files import load_product_token
from shipmill.store.token_files import TokenFiles

from .test_app import APP_ID, REPO, FakeSigner, key_file
from .test_app_gh import Host, Runner, checkout
from .test_component_read import COMPONENT, HOME, LISTED, ReadApi, gh, host

__all__ = ["host"]  # the fixture, imported for this module's tests


def home_read(root: Path, tmp_path: Path, api: ReadApi) -> tuple[str, ...]:
    """The home's listed repos, read as `shipmill product show` reads the home"""
    environ = {"SHIPMILL_APP_KEY": str(key_file(tmp_path))}
    reach = HomeReach(environ, tmp_path / "home", api, FakeSigner(), TokenFiles())
    return product_repos(HOME, Component(REPO, APP_ID, state_dir(Git(root))), reach, dt.datetime.now(dt.UTC))


def test_s065_5_gh_product_of_the_home_after_a_home_read_mints_over_every_repo_of_the_product(
    tmp_path: Path, host: Host
) -> None:
    root = checkout(tmp_path, COMPONENT)
    home = ReadApi()
    assert home_read(root, tmp_path, home) == LISTED
    assert home.minted() == [["product"]]  # the home read's token, over the home alone
    api, runner = ReadApi(), Runner()
    assert gh(root, tmp_path, ["--product", HOME, "issue", "list"], host, api, runner) == 7
    # the home-only token isn't in the read cache: the read set is read and minted over
    assert api.minted() == [["product"], ["product", "web"]]
    assert runner.calls[0][1]["GH_TOKEN"] == "token-2"
    cached = load_product_token(state_dir(Git(root)) / read_cache("romamo"))
    assert cached is not None and cached.repos == (HOME, "romamo/web")


def test_s065_5_the_home_read_reuses_its_token_from_its_own_cache(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, COMPONENT)
    home_read(root, tmp_path, ReadApi())
    state = state_dir(Git(root))
    kept = load_product_token(state / "app-token-home-romamo.json")
    assert kept is not None and (kept.value, kept.repos, kept.app_id) == ("token-1", (HOME,), APP_ID)
    assert not (state / read_cache("romamo")).exists()
    assert not (state / product_cache("romamo")).exists() and not (state / CACHE).exists()
    again = ReadApi()
    assert home_read(root, tmp_path, again) == LISTED
    assert again.posts == []  # reused: no second mint
    # a gh --product read beside it leaves the home read's token where it was
    assert gh(root, tmp_path, ["--product", HOME, "issue", "list"], host, ReadApi(), Runner()) == 7
    after = ReadApi()
    home_read(root, tmp_path, after)
    assert after.posts == []
    reread = load_product_token(state / home_read_cache("romamo"))
    assert reread is not None and reread.value == "token-1"


def test_home_read_cache_names_its_own_file_apart_from_the_other_token_caches() -> None:
    assert home_read_cache("Romamo") == "app-token-home-romamo.json"
    assert len({home_read_cache("romamo"), read_cache("romamo"), product_cache("romamo"), CACHE}) == 4


@pytest.mark.parametrize("owner", ["", "romamo/demo", "../x", "a b"])
def test_home_read_cache_refuses_an_owner_that_isnt_plain(owner: str) -> None:
    with pytest.raises(ShipmillError, match="the owner is letters"):
        home_read_cache(owner)
