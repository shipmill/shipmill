"""`items show` run as the runner runs it, its reads and rules each test's own, and the triage rules
it sets on a host each test makes up (spec 169, slice 6)"""

import datetime as dt
import sys
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

from shipmill.commands import entry, find
from shipmill.commands.item_read import (
    GoalReads,
    Host,
    LoginOf,
    ReadSettings,
    ReadsOf,
    RulesOf,
    Sources,
    app_login_of,
    checkout_direction,
    no_permission,
    triage_rules,
)
from shipmill.commands.items_show import run
from shipmill.domain.author import Permission
from shipmill.domain.items.repo_reads import Answer
from shipmill.domain.items.state import Rules
from shipmill.forge import gh_call
from shipmill.forge.app_api import Api, UrllibApi
from shipmill.forge.app_installation import app_login
from shipmill.forge.item_list import GraphQL, checkout_graphql
from shipmill.host.app_key import Openssl, Signer
from shipmill.store.cache import Cache

from .moved_commands import StandIn

SETTINGS = 'name = "demo"\nmode = "off"\n'
"""The top of a config `policy.load` takes: the keys every one needs, with releases off"""


def no_goals(top: Path) -> GoalReads:
    raise AssertionError("no goal is read")


def main(
    argv: Sequence[str],
    *,
    item_reads: ReadsOf,
    item_rules: RulesOf,
    now: dt.datetime,
    goal_reads: Callable[[Path], GoalReads] = no_goals,
    item_graphql: Callable[[Path], GraphQL] = checkout_graphql,
    login_of: LoginOf | None = None,
    permission_of: Callable[[str], Permission] = no_permission,
) -> int:
    """`shipmill <argv>`, which names `items show`, printed on this process's stdout and stderr"""
    reading = Sources(
        item_reads,
        item_rules,
        lambda: now,
        item_graphql,
        login_of,
        goals_of=goal_reads,
        permission_of=permission_of,
    )
    found = find(argv)
    assert found is not None and found.words == ("items", "show"), argv
    command = StandIn("", partial(run, reading=reading))
    return entry.execute(found, sys.stdout, sys.stderr, lambda name: command)


def host(login: Callable[[], str], maintainer: str, signer: Signer, api: Api, home: Path) -> Host:
    return Host(lambda top: login(), maintainer, app_login(signer, api), home)


type Set = Callable[[Path, str, Cache, bool], Rules]
"""The checkout, whose settings are read, the repo, the cache and whether every read is live"""


def rules_on(
    login: Callable[[], str],
    maintainer: str,
    signer: Signer,
    api: Api,
    home: Path,
    execute: gh_call.Execute = gh_call.run,
    direction: Callable[[Path], Answer] = checkout_direction,
) -> Set:
    """The triage rules set by the checkout's settings on a made-up host"""
    on = host(login, maintainer, signer, api, home)
    rules_of = triage_rules(on, execute=execute, direction=direction)
    return lambda top, repo, cache, fresh: rules_of(ReadSettings.read(top), top, repo, cache, fresh)


def login_on(signer: Signer, api: Api, home: Path) -> Callable[[Path, str, Cache, bool], str | None]:
    """The App's login the rules are set with, by the checkout's settings"""

    def nobody() -> str:
        raise AssertionError("the host's login is not read")

    login_of = app_login_of(host(nobody, "", signer, api, home))
    return lambda top, repo, cache, fresh: login_of(ReadSettings.read(top), top, repo, cache, fresh)


def on_this_host(login: Callable[[], str]) -> RulesOf:
    """The triage rules as `items show` sets them, with a login of its own for the host's"""
    return triage_rules(host(login, "", Openssl(), UrllibApi(), Path.home()))


def login_on_this_host() -> LoginOf:
    def nobody() -> str:
        raise AssertionError("the host's login is not read")

    return app_login_of(host(nobody, "", Openssl(), UrllibApi(), Path.home()))
