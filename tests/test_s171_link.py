"""Spec 171, S-171-27 and S-171-28: `link`, `unlink`, `wait` and the `script chains` forms on the parts a
recording of one login can't show: whose token each call goes out with, what that token can't see, and a
run that fails between two writes. What each command writes otherwise is in `tests/fixtures/replay/`"""

import copy
import datetime as dt
import json
import re
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from shipmill import cli_command
from shipmill.domain.items import item_marks, listing
from shipmill.domain.marks.agent_marker import carries, marked
from shipmill.domain.reference import ItemRef
from shipmill.forge import item_list
from shipmill.forge.item_facts import THREAD_WINDOW, issue_facts
from shipmill.forge.person_login import UrllibWeb
from shipmill.forge.writer import AppReach, Gh
from shipmill.ops.link import hold_text
from shipmill.store.token_files import TokenFiles

from . import test_list_read_line_waits as listed
from .linking import asked
from .replay import MUTATION, Replay
from .test_app import APP_ID, GRANTED, FakeSigner, key_file
from .test_product_token import ProductApi
from .write_world import BOT, CONFIG, REPO, World, comment, landed

APP = CONFIG.replace('identity = "host"', f"app_id = {APP_ID}")
API, SDK = "romamo/api", "other-org/sdk"  # listed repos: of the home's owner, and of another
HOME = f'{APP}\n[product]\nrepos = ["{API}", "{SDK}"]\n'
ABOVE = "romamo/home"
COMPONENT = f'{APP}\n[product]\nhome = "{ABOVE}"\n'
ABOVE_CONFIG = f'{APP}\n[product]\nrepos = ["{REPO}", "{API}", "{SDK}"]\n'
OUTSIDE = "else/where"  # a repo of no product
OWN = marked("Work to do")
HOST = "host"
DECLINED = {"type": "UNPROCESSABLE", "message": "Issue dependencies are not enabled"}


def issue(number: int, *, login: str = BOT, body: str = OWN, labels: Sequence[str] = ()) -> dict[str, Any]:
    kind = "Bot" if login.endswith("[bot]") else "User"
    return {
        "issue": {
            "number": number,
            "state": "open",
            "title": f"Item {number}",
            "body": body,
            "labels": [{"name": name} for name in labels],
            "user": {"login": login, "type": kind},
            "author_association": "NONE" if kind == "Bot" else "OWNER",
            "created_at": "2026-12-20T10:00:00Z",
        },
        "comments": [],
    }


@dataclass
class Tokens:
    """gh in front of a recording, which shows each login only the repos it reads: `hidden` by login. A
    login is `host`, or an App token's repos as the App's API was asked for them. `calls` keeps the login
    of each call, and what it was: `read`, a relation's mutation, or a REST call's route"""

    replay: Replay
    api: ProductApi
    hidden: dict[str, set[str]] = field(default_factory=dict)
    renamed: dict[str, str] = field(default_factory=dict)  # a repo's name today, by the one asked for
    calls: list[tuple[str, str]] = field(default_factory=list)

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        login = self.login(env.get("GH_TOKEN"))
        words = " ".join(args)
        writes = MUTATION.search(words)
        self.calls.append((login, writes[1] + writes[2] if writes else "read" if "graphql" in args else args[1]))
        hidden = self.hidden.get(login, set())
        if writes and any(f"I_{repo}#" in words for repo in hidden):
            errors = [{"type": "NOT_FOUND", "message": "Could not resolve to a node"}]
            return subprocess.CompletedProcess(args, 1, json.dumps({"errors": errors}), "gh: not found")
        if writes or not hidden or "graphql" not in args:
            done = self.replay.gh(args, env, stdin)
            for old, new in self.renamed.items():
                done.stdout = done.stdout.replace(f'"{old}"', f'"{new}"')
            return done
        seen = Replay(copy.deepcopy(self.replay.state))
        seen.state["items"] = {k: v for k, v in seen.state["items"].items() if k.partition("#")[0] not in hidden}
        seen.state["blocked_by"] = [p for p in seen.state["blocked_by"] if p[1].partition("#")[0] not in hidden]
        return seen.gh(args, env, stdin)

    def login(self, token: str | None) -> str:
        if token is None:
            return HOST
        names = self.api.posts[int(token.removeprefix("token-")) - 1][1]["repositories"]
        assert isinstance(names, list)
        return "+".join(sorted(names))

    def of(self, what: str) -> list[str]:
        """The login of each call of this kind"""
        return [login for login, done in self.calls if done == what]


@dataclass
class Product(World):
    """A world whose gh knows who calls"""

    tokens: Tokens | None = None

    @property
    def gh(self) -> Tokens:
        assert self.tokens is not None
        return self.tokens

    @property
    def state(self) -> dict[str, Any]:
        return self.replay.state


def product(tmp_path: Path, config: str = HOME, hidden: dict[str, set[str]] | None = None) -> Product:
    """The home `REPO` with the App on it and on both listed repos, and items 7 and 9 of each, or with
    `COMPONENT` a component of `ABOVE`, which lists the same repos; `OUTSIDE` has both items too"""
    world = Product.at(tmp_path, config=config)
    assert isinstance(world, Product)
    installs = {REPO: 55, API: 55, ABOVE: 55, SDK: 66}
    api = ProductApi(installs=installs, configs={ABOVE: ABOVE_CONFIG}, now=dt.datetime.now(dt.UTC))
    world.reach = AppReach(api, FakeSigner(), UrllibWeb(), TokenFiles())
    world.environ = {"SHIPMILL_APP_KEY": str(key_file(tmp_path)), "PATH": "/usr/bin"}
    items = world.state["items"]
    items.update({str(n): issue(n) for n in (7, 9)})
    items.update({f"{repo}#{n}": issue(n) for repo in (API, SDK, ABOVE, OUTSIDE) for n in (7, 9)})
    world.tokens = Tokens(world.replay, api, hidden or {})
    return world


SESSION, SAME, OTHER = "demo", "api+demo", "sdk"  # the App's tokens: the home's, one over it and `api`, and `sdk`'s


# -- whose token a link goes out with ------------------------------------------------------------


# proves: S-171-27, S-038-29, S-126-19
@pytest.mark.parametrize(
    ("argv", "token", "write"),
    [
        ((f"{API}#7", "--child", f"{SDK}#9"), SAME, "addSubIssue"),
        ((f"{SDK}#7", "--child", "#9"), OTHER, "addSubIssue"),
        (("#7", "--child", f"{API}#9"), SAME, "addSubIssue"),
        (("#7", "--child", f"{SDK}#9"), SESSION, "addSubIssue"),
        (("#7", "--child", "#9"), SESSION, "addSubIssue"),
        ((f"{API}#7", "--blocked-by", f"{API}#9"), SAME, "addBlockedBy"),
        (("#7", "--blocked-by", f"{API}#9"), SAME, "addBlockedBy"),
        (("#7", "--blocked-by", f"{SDK}#9"), SESSION, "addBlockedBy"),
    ],
)
def test_s171_27_a_product_link_writes_with_the_token_that_covers_it(
    tmp_path: Path, argv: tuple[str, ...], token: str, write: str
) -> None:
    world = product(tmp_path)
    done = world.run("link", *argv, "--product", "--json")
    assert (done.code, done.json.get("link")) == (0, "linked"), done.out
    assert world.gh.of(write) == [token]
    again = world.run("link", *argv, "--product", "--json")
    assert again.json["link"] == "already linked" and world.gh.of(write) == [token]


# proves: S-038-29
def test_s171_27_a_listed_repo_is_read_with_its_own_token_and_the_home_as_the_host(tmp_path: Path) -> None:
    world = product(tmp_path, hidden={HOST: {API, SDK}})
    assert world.run("link", f"{SDK}#7", "--child", f"{API}#9", "--product").code == 0
    assert set(world.gh.of("read")) <= {SAME, OTHER, SESSION}
    world.gh.calls.clear()
    assert world.run("link", "#7", "--child", "#9", "--product").code == 0
    assert HOST in world.gh.of("read") and SAME not in world.gh.of("read")


# proves: S-126-19
def test_s171_27_a_private_blocker_the_host_cant_see_is_found_with_the_products_token(tmp_path: Path) -> None:
    world = product(tmp_path, hidden={HOST: {API}, SESSION: {API}})
    world.state["blocked_by"].append([f"{REPO}#7", f"{API}#9"])
    done = world.run("link", "#7", "--blocked-by", f"{API}#9", "--product", "--json")
    assert done.json["link"] == "already linked" and world.steps == []


# proves: S-126-20, S-171-27
def test_s171_27_a_blocker_the_writing_token_cant_read_is_named(tmp_path: Path) -> None:
    world = product(tmp_path, hidden={SESSION: {SDK}})
    done = world.run("link", "#7", "--blocked-by", f"{SDK}#9", "--product", "--json")
    assert (done.code, done.json["link"]) == (0, "text only")
    assert f"can't read {SDK}#9" in done.json["error"] and world.labels == []
    alone = world.run("link", "#9", "--blocked-by", f"{SDK}#9", "--product", "--no-text", "--json")
    assert (alone.code, alone.codes) == (2, ["UNREAD_BLOCKER"])


# proves: S-038-11, S-126-21, S-126-19, S-038-29
@pytest.mark.parametrize(
    ("config", "argv", "code", "said"),
    [
        (COMPONENT, ("#7", "--blocked-by", f"{API}#9"), "CROSS_REPO", "D-84"),
        (COMPONENT, (f"{API}#7", "--child", "#9"), "CROSS_REPO", "coordinator's"),
        (COMPONENT, ("#7", "--child", "#9", "--product"), "BAD_ARGUMENTS", "[product] repos"),
        (HOME, ("#7", "--child", "else/where#9", "--product"), "CROSS_REPO", "else/where#9"),
        (HOME, (f"{API}#7", "--blocked-by", "#9", "--product"), "CROSS_REPO", "no component issue"),
    ],
)
def test_s171_27_a_link_the_product_doesnt_allow_is_refused_before_any_read(
    tmp_path: Path, config: str, argv: tuple[str, ...], code: str, said: str
) -> None:
    world = product(tmp_path, config)
    done = world.run("link", *argv, "--json")
    assert (done.code, done.codes, world.gh.calls) == (2, [code], [])
    assert said in done.json["refusals"][0]["message"]


# proves: S-038-11
def test_s171_27_a_component_links_its_own_items_as_the_app(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT)
    assert world.run("link", "#7", "--blocked-by", "#9").code == 0
    assert world.gh.of("addBlockedBy") == [SESSION] and set(world.gh.of("read")) <= {HOST, SESSION}


# -- an issue outside the product (D-241) ----------------------------------------------------------


def both(on: str, item: str = "#7") -> list[tuple[str, ...]]:
    """The commands that record a wait of the checkout's item on another"""
    waited = ("wait", item.partition("#")[2], "--on", on, "--why", "the fix")
    return [("link", item, "--blocked-by", on), waited]


# proves: S-038-11
@pytest.mark.parametrize("argv", both(f"{OUTSIDE}#9"), ids=["link", "wait"])
def test_2862_a_component_records_a_wait_on_an_issue_outside_its_product(tmp_path: Path, argv: tuple[str, ...]) -> None:
    world = product(tmp_path, COMPONENT)
    done = world.run(*argv, "--json")
    assert (done.code, done.json.get("link")) == (0, "linked"), done.out
    assert world.state["blocked_by"] == [[f"{REPO}#7", f"{OUTSIDE}#9"]]
    assert world.gh.of("addBlockedBy") == [SESSION]
    assert all(OUTSIDE not in step.split("?")[0] or "graphql" in step for step in world.steps), world.steps
    if argv[0] == "wait":
        assert f"{OUTSIDE}#9" in world.bodies[0]
    assert world.run("unlink", "#7", "--blocked-by", f"{OUTSIDE}#9").code == 0
    assert world.state["blocked_by"] == []


# proves: S-038-11
@pytest.mark.parametrize("on", [f"{API}#9", f"{SDK.upper()}#9", f"{ABOVE}#9"])
def test_2862_a_wait_between_the_products_repos_stays_the_coordinators(tmp_path: Path, on: str) -> None:
    world = product(tmp_path, COMPONENT)
    for argv in both(on):
        done = world.run(*argv, "--json")
        assert (done.code, done.codes, world.steps) == (2, ["CROSS_REPO"], [])
        assert "coordinator's" in done.json["refusals"][0]["message"]


# proves: S-038-11, S-038-29
@pytest.mark.parametrize(("config", "flags"), [(COMPONENT, ()), (HOME, ()), (HOME, ("--product",))])
def test_2862_an_outside_issue_is_never_a_sub_issue(tmp_path: Path, config: str, flags: tuple[str, ...]) -> None:
    world = product(tmp_path, config)
    done = world.run("link", "#7", "--child", f"{OUTSIDE}#9", *flags, "--json")
    assert (done.code, done.codes, world.gh.calls) == (2, ["CROSS_REPO"], [])


UNLISTED = ABOVE_CONFIG.replace(f'"{REPO}", ', "")


# proves: S-038-11
@pytest.mark.parametrize(
    ("above", "installed", "said"),
    [
        (None, True, "GitHub has no romamo/home:.github/shipmill.toml"),
        ("[product", True, "can't be read"),
        (UNLISTED, True, f"doesn't list {REPO}"),
        (ABOVE_CONFIG, False, "the read token can't be minted"),
    ],
    ids=["no config", "malformed", "not listed", "no App on the home"],
)
def test_2862_a_component_that_cant_read_the_homes_list_refuses(
    tmp_path: Path, above: str | None, installed: bool, said: str
) -> None:
    world = product(tmp_path, COMPONENT)
    api = world.gh.api
    api.configs[ABOVE] = above
    if not installed:
        del api.installs[ABOVE]
    for argv in both(f"{OUTSIDE}#9"):
        done = world.run(*argv, "--json")
        assert (done.code, done.codes, world.steps) == (2, ["CROSS_REPO"], [])
        refusal = done.json["refusals"][0]
        assert said in refusal["message"] and refusal["fix"]


# proves: S-038-11
def test_2862_a_component_with_no_app_cant_read_the_homes_list(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT.replace(f"app_id = {APP_ID}", 'identity = "host"'))
    for argv in both(f"{OUTSIDE}#9"):
        done = world.run(*argv, "--json")
        assert (done.code, done.codes, world.steps) == (2, ["CROSS_REPO"], [])
        assert "app_id" in done.json["refusals"][0]["message"]


# proves: S-038-11
def test_2862_a_list_read_a_moment_ago_is_read_again(tmp_path: Path) -> None:
    """The home lists a repo while the read token is still kept: its items stop being outside at once"""
    world = product(tmp_path, COMPONENT)
    link, wait = both(f"{OUTSIDE}#9")
    assert world.run(*link).code == 0
    world.gh.api.configs[ABOVE] = ABOVE_CONFIG.replace(f'"{API}"', f'"{OUTSIDE}"')
    assert world.run(*wait, "--json").codes == ["CROSS_REPO"]


# proves: S-038-11, S-081-18
def test_2862_no_text_of_a_public_item_names_a_private_one_outside(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT)
    world.state["private"].append(OUTSIDE)
    link, wait = both(f"{OUTSIDE}#9")
    held = world.run(*wait, "--json")
    assert (held.codes, world.steps) == (["PRIVATE_NAMED"], [])
    assert f"link {REPO}#7 --blocked-by {OUTSIDE}#9 --no-text" in held.json["refusals"][0]["fix"]
    assert world.run(*link, "--no-text", "--json").json["link"] == "linked"
    world.state["blocked_by"].clear()
    refusing(world, "addBlockedBy")
    before = list(world.steps)
    assert world.run(*link, "--json").codes == ["PRIVATE_NAMED"]
    assert world.run(*link, "--no-text", "--json").codes == ["RELATION_REFUSED"]
    assert world.steps == before and world.bodies == []


# proves: S-038-29, S-081-18
@pytest.mark.parametrize("item", [f"{REPO}#7", f"{API}#7"])
def test_2862_the_link_a_refused_wait_names_is_one_that_works(tmp_path: Path, item: str) -> None:
    world = product(tmp_path)
    world.gh.api.granted[API] = GRANTED
    world.state["private"].append(OUTSIDE)
    waited = both(f"{OUTSIDE}#9")[1]
    held = world.run(*waited, *(("-R", API) if item.startswith(API) else ()), "--json")
    assert held.codes == ["PRIVATE_NAMED"]
    named = held.json["refusals"][0]["fix"].partition(" link ")[2]
    assert named.startswith(item)
    assert world.run("link", *shlex.split(named)).code == 0
    assert world.state["blocked_by"] == [[item, f"{OUTSIDE}#9"]]


# proves: S-038-11
def test_2862_a_wait_the_hosts_login_cant_see_is_found_and_taken_off(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT, hidden={HOST: {OUTSIDE}})
    link, wait = both(f"{OUTSIDE}#9")
    assert world.run(*link, "--json").json["link"] == "linked"
    assert world.run(*link, "--json").json["link"] == "already linked"
    assert world.run(*wait, "--json").json["link"] == "already linked"
    assert world.gh.of("addBlockedBy") == [SESSION]
    assert world.run("unlink", "#7", "--blocked-by", f"{OUTSIDE}#9").code == 0
    assert world.state["blocked_by"] == []


# proves: S-038-11
def test_2862_a_wait_is_taken_off_an_issue_the_app_no_longer_reads(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT)
    refusing(world, "addBlockedBy")
    assert world.run(*both(f"{OUTSIDE}#9")[0], "--json").json["link"] == "text only"
    world.gh.hidden[SESSION] = {OUTSIDE}
    assert world.run("unlink", "#7", "--blocked-by", f"{OUTSIDE}#9").code == 0
    assert OUTSIDE not in world.item["issue"]["body"] and world.labels == []


def gone(world: Product, *repos: str) -> None:
    """Issues deleted or made private after a wait on them was recorded: no login reads them any more"""
    for login in (HOST, SESSION):
        world.gh.hidden[login] = set(repos)


# proves: S-038-11
@pytest.mark.parametrize("config", [COMPONENT, HOME, APP], ids=["component", "home", "no product"])
@pytest.mark.parametrize("record", ["pair", "comment", "pull"])
def test_3758_the_records_of_a_wait_on_an_issue_no_login_reads_are_taken_off(
    tmp_path: Path, config: str, record: str
) -> None:
    world = product(tmp_path, config)
    if record == "comment":
        world.state["items"]["7"] = issue(7, login="amy")
    if record == "pull":
        world.item["issue"]["pull_request"] = {}
    refusing(world, "addBlockedBy")
    link, _ = both(f"{OUTSIDE}#9")
    assert world.run(*link).code == 0
    assert OUTSIDE in "".join((world.item["issue"]["body"], *world.bodies))
    gone(world, OUTSIDE)
    done = world.run("unlink", *link[1:], "--json")
    assert done.code == 0, done.out
    assert OUTSIDE not in "".join((world.item["issue"]["body"], *world.bodies)) and world.labels == []
    assert ["an issue that can't be read" in body for body in world.bodies] == [True]
    if record == "pull":  # no relation holds a pull request, so nothing is left
        assert (done.json["link"], done.json["error"]) == ("not linked", None)
    else:
        assert done.json["link"] == "text only" and done.json["lines"][-1] == f"not removed: {done.json['error']}"
        assert f"GitHub's own blocked-by relation to {OUTSIDE}#9" in done.json["error"]


# proves: S-038-11, S-126-20
def test_3758_a_wait_no_record_holds_is_refused_with_what_is_left_to_do(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT)
    link, _ = both(f"{OUTSIDE}#9")
    assert world.run(*link, "--json").json["link"] == "linked"
    gone(world, OUTSIDE)
    before = list(world.steps)
    done = world.run("unlink", *link[1:], "--json")
    assert (done.code, done.codes, world.steps) == (2, ["UNREAD_BLOCKER"], before)
    assert f"{OUTSIDE}#9" in done.json["refusals"][0]["message"] and done.json["refusals"][0]["fix"]


# proves: S-038-11
@pytest.mark.parametrize("broken", [0, 1])
def test_3758_an_unlink_from_an_unreadable_issue_that_fails_is_finished_by_a_rerun(tmp_path: Path, broken: int) -> None:
    world = product(tmp_path, COMPONENT)
    body = item_marks.with_depends(OWN, REPO, (ItemRef(OUTSIDE, 9),))
    assert body is not None
    world.state["items"]["7"] = issue(7, body=body)
    gone(world, OUTSIDE)
    world.fail(broken)
    argv = ("unlink", "#7", "--blocked-by", f"{OUTSIDE}#9", "--json")
    assert world.run(*argv).code == 2
    again = world.run(*argv)
    assert OUTSIDE not in world.item["issue"]["body"] and len(world.bodies) == 1
    assert again.code == 0 and world.labels == []


# proves: S-038-29
def test_3758_an_unreadable_issue_of_the_products_own_repos_keeps_its_records(tmp_path: Path) -> None:
    """The product's token may still see the relation, so no note says that nothing holds the item"""
    world = product(tmp_path)
    body = item_marks.with_depends(OWN, REPO, (ItemRef(API, 9),))
    assert body is not None
    world.state["items"]["7"] = issue(7, body=body)
    gone(world, API)
    done = world.run("unlink", "#7", "--blocked-by", f"{API}#9", "--json")
    assert (done.code, done.codes, world.steps) == (2, ["FAILED"], [])


# proves: S-038-11, S-038-29
@pytest.mark.parametrize(
    ("config", "login", "argv"),
    [
        *((COMPONENT, SESSION, argv) for argv in both(f"{OUTSIDE}#9")),
        *((HOME, SESSION, argv) for argv in both(f"{OUTSIDE}#9")),
        (HOME, SESSION, (*both(f"{OUTSIDE}#9")[0], "--product")),
        (HOME, SAME, (*both(f"{OUTSIDE}#9", f"{API}#7")[0], "--product")),
        (HOME, "api", (*both(f"{OUTSIDE}#9")[1], "-R", API)),
    ],
)
def test_2862_a_wait_on_a_repo_the_app_cant_read_is_refused_with_the_reason(
    tmp_path: Path, config: str, login: str, argv: tuple[str, ...]
) -> None:
    """The host's login reads it, which doesn't count: the App would never see it close"""
    world = product(tmp_path, config, hidden={login: {OUTSIDE}})
    world.gh.api.granted[API] = GRANTED
    done = world.run(*argv, "--json")
    assert (done.code, done.codes, world.steps) == (2, ["UNREAD_BLOCKER"], []), done.out
    assert f"the App can't read {OUTSIDE}#9" in done.json["refusals"][0]["message"]


# proves: S-038-29
@pytest.mark.parametrize(
    ("argv", "token"),
    [
        ((*both(f"{OUTSIDE}#9")[0], "--product"), SESSION),
        ((*both(f"{OUTSIDE}#9", f"{API}#7")[0], "--product"), SAME),
        ((*both(f"{OUTSIDE}#9", f"{SDK}#7")[0], "--product"), OTHER),
        (both(f"{OUTSIDE}#9")[1], SESSION),
        ((*both(f"{OUTSIDE}#9")[1], "-R", API), "api"),
    ],
)
def test_2862_the_coordinator_records_a_products_wait_outside_it(
    tmp_path: Path, argv: tuple[str, ...], token: str
) -> None:
    world = product(tmp_path)
    world.gh.api.granted[API] = GRANTED  # `wait -R` writes with a session's token over that repo
    done = world.run(*argv, "--json")
    assert (done.code, done.json.get("link")) == (0, "linked"), done.out
    assert world.gh.of("addBlockedBy") == [token]


# proves: S-038-29
def test_2862_a_wait_the_forge_cant_relate_is_said_on_a_listed_repos_item_with_its_own_token(tmp_path: Path) -> None:
    world = product(tmp_path)
    world.gh.api.granted[API] = GRANTED
    refusing(world, "addBlockedBy")
    done = world.run(*both(f"{OUTSIDE}#9")[1], "-R", API, "--json")
    assert (done.code, done.json["link"]) == (0, "text only")
    assert world.gh.of(f"repos/{API}/issues/7/comments") == ["api"]


def as_read(item: dict[str, Any]) -> dict[str, Any]:
    """An issue of the recording with its comments, as the triage read's GraphQL node gives it"""

    def said(text: dict[str, Any]) -> dict[str, Any]:
        user = text["user"]
        return {
            "body": text["body"],
            "createdAt": text["created_at"],
            "lastEditedAt": None,
            "author": {"__typename": user["type"], "login": user["login"].removesuffix("[bot]")},
            "authorAssociation": text["author_association"],
        }

    one = item["issue"]
    return {
        **said(one),
        "number": one["number"],
        "title": one["title"],
        "updatedAt": listed.UPDATED,
        "labels": {"nodes": one["labels"]},
        "comments": {"nodes": [{**said(c), "databaseId": c["id"]} for c in item["comments"]]},
        "timelineItems": {"nodes": []},
        "blockedBy": {"nodes": []},
        "subIssues": {"nodes": []},
        "parent": None,
    }


# proves: S-173-34, S-038-11
@pytest.mark.parametrize("config", [COMPONENT, HOME], ids=["component", "home"])
@pytest.mark.parametrize("author", [BOT, "amy"], ids=["pair", "comment"])
@pytest.mark.parametrize("command", [0, 1], ids=["link", "wait"])
def test_s173_34_a_recorded_wait_outside_the_product_wakes_the_issue_with_no_label(
    tmp_path: Path, config: str, author: str, command: int
) -> None:
    """What the command writes where the forge refuses the relation, read as the triage read reads it, kept in
    the item cache and given to the gate's list read"""
    world = product(tmp_path, config)
    world.state["items"]["7"] = issue(7, login=author)
    refusing(world, "addBlockedBy")
    done = world.run(*both(f"{OUTSIDE}#9")[command], "--json")
    assert (done.code, done.json["link"]) == (0, "text only"), done.out
    assert world.labels == []
    owner, name = REPO.split("/")
    facts = issue_facts(as_read(world.item), (owner, name), BOT)
    cache = world.cache()
    try:
        assert cache.write(facts, dt.datetime.now(dt.UTC))
        recorded = cache.recorded(REPO)
    finally:
        cache.close()
    assert recorded == {7: listed.recorded(f"{OUTSIDE}#9")}
    for state, freed in ((listed.state("OPEN"), False), (listed.state("CLOSED", listed.CLOSED_AT), True)):
        github = listed.GitHub([listed.page([listed.node(7)])], items={f"{OUTSIDE}#9": state})
        seven = item_list.read(REPO, github, recorded).items[7]
        assert [(b.repo, b.number, b.source) for b in seven.blockers] == [(OUTSIDE, 9, listing.Source.LINE)]
        assert seven.freed(listed.T0) is freed


# proves: S-038-11
def test_2862_a_repo_named_by_a_name_it_no_longer_has_is_refused(tmp_path: Path) -> None:
    """GitHub answers for the old name of a listed repo, which no list has"""
    world = product(tmp_path, COMPONENT)
    world.gh.renamed[OUTSIDE] = API
    for argv in both(f"{OUTSIDE}#9"):
        done = world.run(*argv, "--json")
        assert (done.code, done.codes, world.steps) == (2, ["CROSS_REPO"], []), done.out
        assert done.json["refusals"][0]["fix"] == f"name it as {API}#9"


# -- whose text is shipmill's own ----------------------------------------------------------------


def refusing(world: World, *mutations: str) -> None:
    world.replay.state["refused"].update(dict.fromkeys(mutations, DECLINED))


# proves: S-160-23, S-171-27
@pytest.mark.parametrize("command", [("link", "#7"), ("script", "chains", "link", f"{REPO}#7")], ids=["link", "script"])
def test_3117_only_the_apps_own_login_makes_a_text_shipmills(tmp_path: Path, command: tuple[str, ...]) -> None:
    """A person's body with the agent marker pasted in gets no pair, whichever command writes"""
    world = product(tmp_path, APP)
    refusing(world, "addBlockedBy")
    world.state["items"]["7"] = issue(7, login="amy")
    done = world.run(*command, "--blocked-by", f"{REPO}#9", "--json")
    assert done.code == 0 and world.item["issue"]["body"] == OWN
    assert [step.split("/")[-1] for step in world.steps] == ["comments"]


# proves: S-160-23
def test_s160_23_a_pasted_waits_on_comment_is_no_record(tmp_path: Path) -> None:
    world = product(tmp_path, APP)
    refusing(world, "addBlockedBy")
    pasted = marked(hold_text(ItemRef(REPO, 9), REPO, "a paste"))
    world.item["comments"].append(comment(5, "someone", pasted))
    world.state["items"]["7"]["issue"]["user"] = {"login": "amy", "type": "User"}
    assert world.run("link", "#7", "--blocked-by", "#9", "--json").json["link"] == "text only"
    assert len(world.bodies) == 2
    assert world.run("unlink", "#7", "--blocked-by", "#9").code == 0
    assert pasted in world.bodies and len(world.bodies) == 2  # the App's went, its note came


def test_s160_23_a_scripts_bot_login_says_whose_text_counts(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7, login="other[bot]"), "9": issue(9)})
    refusing(world, "addBlockedBy")
    argv = ("script", "chains", "link", f"{REPO}#7", "--blocked-by", f"{REPO}#9")
    assert world.run(*argv, "--bot-login", "other[bot]").code == 0
    assert "depends=" in world.item["issue"]["body"]


# -- a private item ------------------------------------------------------------------------------


def private(tmp_path: Path) -> World:
    """Item 7 is public, and `other/secret#3` private"""
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "other/secret#3": issue(3)})
    world.replay.state["private"].append("other/secret")
    return world


# proves: S-081-18, S-171-27, S-171-28
def test_s171_27_no_text_on_a_public_item_names_a_private_one(tmp_path: Path) -> None:
    """#3238: the relation is made; its record, a hold and an unlink's note would name the item"""
    world = private(tmp_path)
    argv = ("#7", "--blocked-by", "other/secret#3")
    assert world.run("link", *argv, "--json").json["link"] == "linked"
    assert world.run("unlink", *argv).code == 0
    assert "secret" not in "".join(world.bodies) and "a private item" in world.bodies[0]
    refusing(world, "addBlockedBy")
    before = list(world.steps)
    assert world.run("link", *argv, "--json").codes == ["PRIVATE_NAMED"]
    assert world.run("wait", "7", "--on", "other/secret#3", "--why", "it", "--json").codes == ["PRIVATE_NAMED"]
    assert world.steps == before


# -- the forge's answers -------------------------------------------------------------------------


# proves: S-017-8
@pytest.mark.parametrize("error", [{"type": "RATE_LIMITED", "message": "limit"}, {"message": "Something went wrong"}])
def test_s171_27_a_failed_call_is_no_refusal_and_writes_no_record(tmp_path: Path, error: dict[str, str]) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    world.replay.state["refused"]["addBlockedBy"] = error
    done = world.run("link", "#7", "--blocked-by", "#9", "--json")
    assert (done.code, done.json["ok"], world.steps) == (2, False, []) and error["message"] in done.out


@pytest.mark.parametrize("error", [DECLINED, {"type": "FORBIDDEN", "message": "Resource not accessible"}])
def test_s017_8_a_forge_that_declines_the_relation_gets_the_record(tmp_path: Path, error: dict[str, str]) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    world.replay.state["refused"]["addBlockedBy"] = error
    done = world.run("link", "#7", "--blocked-by", "#9", "--json").json
    assert (done["link"], done["error"]) == ("text only", error["message"])


# -- a long thread -------------------------------------------------------------------------------


OLDER = re.compile(r'issueOrPullRequest\(number: (\d+)\) .*?before: "([^"]+)"')


@dataclass
class LongThreads(World):
    """A world that gives a thread as GitHub does, its newest THREAD_WINDOW comments and where older ones
    start, then the older ones; `stuck` answers with the cursor it was asked for"""

    stuck: bool = False
    older_reads: int = 0

    @property
    def gh(self) -> Gh:
        return self._windowed

    def query(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """The same GitHub to a reader that takes a GraphQL runner"""
        fields = [
            word
            for name, value in variables.items()
            for word in ("-F" if isinstance(value, int) else "-f", f"{name}={value}")
        ]
        done = self._windowed(["api", "graphql", "-f", f"query={query}", *fields], {}, None)
        found = json.loads(done.stdout)
        assert isinstance(found, dict)
        return found

    def _windowed(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        words = " ".join(args)
        if (older := OLDER.search(words)) is not None:
            _, given = asked(args)
            return self._older(args, f"{given['owner']}/{given['name']}#{older[1]}", older[2])
        done = self.replay.gh(args, env, stdin)
        if "graphql" not in args or "comments(" not in words or done.returncode:
            return done
        answer = json.loads(done.stdout)
        for held in answer["data"].values():
            thread = held["issueOrPullRequest"]["comments"]
            nodes = thread["nodes"]
            if len(nodes) > THREAD_WINDOW:
                info = {"hasPreviousPage": True, "startCursor": "older"}
                thread.update(pageInfo=info, nodes=nodes[-THREAD_WINDOW:])
        return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")

    def _older(self, args: list[str], ref: str, cursor: str) -> subprocess.CompletedProcess[str]:
        self.older_reads += 1
        nodes = [] if self.stuck else self.replay.node(ref)["comments"]["nodes"][:-THREAD_WINDOW]
        page = {"pageInfo": {"hasPreviousPage": self.stuck, "startCursor": cursor}, "nodes": nodes}
        answer = {"data": {"repository": {"issueOrPullRequest": {"comments": page}}}}
        return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")


def long_thread(tmp_path: Path) -> LongThreads:
    """A person's #7 held on #9 by the App's waits-on comment, buried under THREAD_WINDOW+1 of eve's"""
    world = LongThreads.at(tmp_path)
    assert isinstance(world, LongThreads)
    world.replay.state["items"].update({"7": issue(7, login="amy"), "9": issue(9)})
    said = [comment(5, BOT, marked(hold_text(ItemRef(REPO, 9), REPO, "the parser")))]
    said += [comment(100 + n, "eve", f"+1 ({n})", association="OWNER") for n in range(THREAD_WINDOW + 1)]
    world.replay.state["items"]["7"]["comments"] = said
    return world


# proves: S-160-23, S-171-27
def test_3041_unlink_reads_a_long_thread_back(tmp_path: Path) -> None:
    world = long_thread(tmp_path)
    assert world.run("unlink", "#7", "--blocked-by", "#9").code == 0
    assert not any("waits-on" in body for body in world.bodies) and world.labels == []


@pytest.mark.parametrize("argv", [("link", "#7", "--blocked-by", "#8"), ("link", "#8", "--blocked-by", "#7")])
def test_3110_f2_a_cursor_that_sticks_is_a_failure_that_names_the_item(tmp_path: Path, argv: tuple[str, ...]) -> None:
    """The item's own read, and the cycle walk's"""
    world = long_thread(tmp_path)
    world.replay.state["items"]["8"] = issue(8)
    world.stuck = True
    done = world.run(*argv, "--json")
    assert (done.code, done.codes, world.steps) == (2, ["FAILED"], [])
    assert f"{REPO}#7" in done.out and "did not advance" in done.out


# -- a cycle -------------------------------------------------------------------------------------


# proves: S-171-27, S-041-11
@pytest.mark.parametrize("command", ["link", "wait"])
def test_s171_27_a_cycle_through_a_relation_and_a_record_is_refused_before_any_write(
    tmp_path: Path, command: str
) -> None:
    """#9 waits on #10 by a relation, and #10 on #7 by its own body's pair"""
    world = World.at(tmp_path)
    body = item_marks.with_depends(OWN, REPO, (ItemRef(REPO, 7),))
    assert body is not None
    world.replay.state["items"].update({"7": issue(7), "9": issue(9), "10": issue(10, body=body)})
    world.replay.state["blocked_by"].append([f"{REPO}#9", f"{REPO}#10"])
    argv = ("#7", "--blocked-by", "#9") if command == "link" else ("7", "--on", f"{REPO}#9", "--why", "it")
    done = world.run(command, *argv, "--json")
    assert (done.code, done.codes, world.steps) == (2, ["CYCLE"], [])
    assert " -> ".join(f"{REPO}#{n}" for n in (7, 9, 10, 7)) in done.json["refusals"][0]["message"]


# proves: S-041-11
def test_s041_11_a_parent_may_not_take_as_child_an_item_that_waits_on_it(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    world.replay.state["blocked_by"].append([f"{REPO}#9", f"{REPO}#7"])
    assert world.run("link", "#7", "--child", "#9", "--json").codes == ["CYCLE"]
    world.item["issue"]["state"] = "closed"  # a closed item holds nothing
    assert world.run("link", "#7", "--child", "#9").code == 0


# proves: S-137-3
def test_s137_3_a_cycle_through_pull_requests_is_refused_and_a_closed_one_ends_none(tmp_path: Path) -> None:
    """#9 waits on #10 and #10 on #7 by the App's waits-on comments, each a pull request"""
    world = World.at(tmp_path)
    for number, on in ((7, None), (9, 10), (10, 7)):
        found = issue(number)
        found["issue"]["pull_request"] = {}
        if on is not None:
            found["comments"] = [comment(5, BOT, marked(hold_text(ItemRef(REPO, on), REPO, "it lands first")))]
        world.replay.state["items"][str(number)] = found
    assert world.run("link", "#7", "--blocked-by", "#9", "--json").codes == ["CYCLE"]
    world.replay.state["items"]["10"]["issue"]["state"] = "closed"
    assert world.run("link", "#7", "--blocked-by", "#9").code == 0


# -- a long list of blockers ---------------------------------------------------------------------


@dataclass
class Paged(World):
    """A world that gives an issue's blockers one a page; `stuck` never moves its cursor on"""

    stuck: bool = False

    @property
    def gh(self) -> Gh:
        return self._paged

    def _paged(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        done = self.replay.gh(args, env, stdin)
        if "after: $cursor" not in " ".join(args):
            return done
        answer = json.loads(done.stdout)
        page = answer["data"]["node"]["blockedBy"]
        start = next((int(word.partition("=")[2]) for word in args if word.startswith("cursor=")), 0)
        end = str(start if self.stuck else start + 1)
        more = self.stuck or start + 1 < len(page["nodes"])
        page.update(nodes=page["nodes"][start : start + 1], pageInfo={"hasNextPage": more, "endCursor": end})
        return subprocess.CompletedProcess(args, 0, json.dumps(answer), "")


# proves: S-017-6
def test_s017_6_a_relation_past_the_first_page_is_found_and_a_page_given_twice_fails(tmp_path: Path) -> None:
    world = Paged.at(tmp_path)
    assert isinstance(world, Paged)
    world.replay.state["items"].update({str(n): issue(n) for n in (7, 9, 10, 11)})
    world.replay.state["blocked_by"] += [[f"{REPO}#7", f"{REPO}#{n}"] for n in (10, 11, 9)]
    argv = ("link", "#7", "--blocked-by", "#9", "--json")
    assert world.run(*argv).json["link"] == "already linked"
    world.stuck = True
    done = world.run(*argv)
    assert (done.code, done.codes, world.steps) == (2, ["FAILED"], []) and "twice" in done.out


# -- the reads after a write ---------------------------------------------------------------------


# proves: S-158-33, S-158-34
@pytest.mark.parametrize("command", ["link", "wait"])
def test_s158_33_the_cache_shows_the_link_on_the_next_read(tmp_path: Path, command: str) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    world.seed()
    argv = ("#7", "--blocked-by", "#9") if command == "link" else ("7", "--on", f"{REPO}#9", "--why", "it")
    assert world.run(command, *argv).code == 0
    row = world.row()
    if command == "wait":
        assert row is None  # the comment records the wait too, so the next read takes both from GitHub
    else:
        assert row is not None and row.blocked_by == (ItemRef(REPO, 9),)
        assert row.waits_on == (ItemRef(REPO, 9),)
        assert world.run("unlink", *argv).code == 0
        row = world.row()
        assert row is None or row.blocked_by == ()


# proves: S-158-34
def test_s158_34_a_record_in_the_items_text_leaves_no_stale_row(tmp_path: Path) -> None:
    """A row either shows the wait or is gone, so the next read asks GitHub"""
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    world.seed()
    refusing(world, "addBlockedBy")
    assert world.run("link", "#7", "--blocked-by", "#9", "--json").json["link"] == "text only"
    row = world.row()
    assert row is None or row.waits_on == (ItemRef(REPO, 9),)


# -- a hold's text -------------------------------------------------------------------------------


# proves: S-147-7, S-147-2
def test_s147_7_a_why_no_text_may_hold_is_refused_before_the_link(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    argv = ("wait", "7", "--on", f"{REPO}#9", "--json", "--why")
    assert world.run(*argv, "ask @amy").codes == ["MENTION"]
    assert world.run(*argv, "key AKIA" + "QWERTYUIOPASDFGH").codes == ["LEAK"]
    assert world.steps == []


# -- arguments -----------------------------------------------------------------------------------


# proves: S-041-17, S-017-9
@pytest.mark.parametrize("command", ["link", "unlink"])
def test_s041_17_a_malformed_reference_is_refused_before_any_call(tmp_path: Path, command: str) -> None:
    world = World.at(tmp_path)
    for argv in (("seven", "--blocked-by", "#9"), ("#7", "--blocked-by", "o/r/9"), ("#7",)):
        assert world.run(command, *argv, "--json").codes == ["BAD_ARGUMENTS"]
    script = world.run("script", "chains", command, "#7", "--blocked-by", f"{REPO}#9", "--json")
    assert script.codes == ["BAD_ARGUMENTS"] and world.replay.state["calls"] == []


# proves: S-041-18
def test_s041_18_no_text_on_a_pull_request_is_refused(tmp_path: Path) -> None:
    """GitHub has no relation for one, and --no-text writes nothing else"""
    world = World.at(tmp_path)
    pull = issue(7)
    pull["issue"]["pull_request"] = {}
    world.replay.state["items"].update({"7": pull, "9": issue(9)})
    done = world.run("link", "#7", "--blocked-by", "#9", "--no-text", "--json")
    assert done.code == 2 and "is a pull request" in done.out and world.steps == []


class AnyCase(World):
    """A world whose GitHub finds a repo by its name in capitals, and answers with its own spelling"""

    @property
    def gh(self) -> Gh:
        def spelled(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
            words = [re.sub(r"\b(other|lib)\b", lambda m: m[0].lower(), a, flags=re.I) for a in args]
            return self.replay.gh(words, env, stdin)

        return spelled


# proves: S-147-6
def test_s147_6_a_hold_names_the_repo_as_github_spells_it(tmp_path: Path) -> None:
    world = AnyCase.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "other/lib#3": issue(3)})
    assert world.run("wait", "7", "--on", "Other/LIB#3", "--why", "the change").code == 0
    [hold] = world.bodies
    assert "item=other/lib#3" in hold and "Other/LIB" not in hold


# -- no key to write with -------------------------------------------------------------------------


# proves: S-108-11, S-171-27, S-171-28
@pytest.mark.parametrize(
    "argv",
    [
        ("link", "#7", "--blocked-by", "#9"),
        ("unlink", "#7", "--blocked-by", "#9"),
        ("script", "chains", "link", f"{REPO}#7", "--blocked-by", f"{REPO}#9"),
        ("script", "chains", "unlink", f"{REPO}#7", "--blocked-by", f"{REPO}#9"),
        ("wait", "7", "--on", f"{REPO}#9", "--why", "the change"),
    ],
    ids=["link", "unlink", "script link", "script unlink", "wait"],
)
def test_s108_11_without_the_apps_key_nothing_is_called(tmp_path: Path, argv: tuple[str, ...]) -> None:
    world = World.at(tmp_path, config=APP)
    done = world.run(*argv, "--json")
    assert (done.code, world.replay.state["calls"]) == (2, [])
    assert "no App private key at" in done.json["refusals"][0]["message"]


# -- a repo whose config sets no identity --------------------------------------------------------

RELEASE = CONFIG.partition("[agents]")[0]
NO_CHOICE = CONFIG.replace('identity = "host"\n', "")
NOBODY = CONFIG.replace('identity = "host"', 'identity = "none"')
UNSET = {"no config": None, "no agents": RELEASE, "no identity": NO_CHOICE}
FORMS = {
    "link": ("link", "#7"),
    "unlink": ("unlink", "#7"),
    "script link": ("script", "chains", "link", f"{REPO}#7"),
    "script unlink": ("script", "chains", "unlink", f"{REPO}#7"),
}
of_each_form = pytest.mark.parametrize("form", FORMS.values(), ids=FORMS)
taken_or_refused = pytest.mark.parametrize("refused", [False, True], ids=["taken", "refused"])


def unset(tmp_path: Path, config: str | None, form: tuple[str, ...], refused: bool) -> tuple[World, tuple[str, ...]]:
    """A world of two items of a person's, linked already for an unlink, and the form's arguments. The
    forge refuses every relation with refused"""
    world = World.at(tmp_path, config=config or RELEASE)
    if config is None:
        landed(world.root, None)
    state = world.replay.state
    state["items"].update({"7": issue(7, login="amy", body="Slow"), "9": issue(9)})
    if "unlink" in form:
        state["blocked_by"].append([f"{REPO}#7", f"{REPO}#9"])
    if refused:
        state["refused"] = {"addBlockedBy": DECLINED, "removeBlockedBy": DECLINED}
    return world, (*form, "--blocked-by", f"{REPO}#9")


# proves: S-171-27, S-037-1, S-037-2
@of_each_form
@taken_or_refused
@pytest.mark.parametrize("config", UNSET.values(), ids=UNSET)
def test_s171_27_where_no_identity_is_set_a_link_is_refused_and_names_as_host(
    tmp_path: Path, config: str | None, form: tuple[str, ...], refused: bool
) -> None:
    world, argv = unset(tmp_path, config, form, refused)
    done = world.run(*argv, "--json")
    assert (done.code, world.replay.state["calls"]) == (2, [])
    named = f"allow this one call: {cli_command()} {' '.join(form[:-1])} --as-host "
    [line] = [said for said in done.json["refusals"][0]["message"].splitlines() if said.startswith(named)]
    assert world.run(*form[:-1], "--as-host", *shlex.split(line.removeprefix(named))).code == 0


# proves: S-171-27, S-037-9
@of_each_form
@taken_or_refused
@pytest.mark.parametrize("config", [*UNSET.values(), CONFIG], ids=[*UNSET, "host"])
def test_s171_27_as_host_writes_as_the_hosts_login_with_the_agent_marker(
    tmp_path: Path, config: str | None, form: tuple[str, ...], refused: bool
) -> None:
    world, argv = unset(tmp_path, config, form, refused)
    done = world.run(*argv, "--as-host", "--json")
    taking = "unlink" in form
    assert (done.code, done.json["link"]) == (0, "text only" if refused else "not linked" if taking else "linked")
    item = world.replay.state["items"]["7"]
    labels = [label["name"] for label in item["issue"]["labels"]]
    if refused and not taking:  # the wait's record alone
        [record] = world.bodies
        assert "item=#9" in record and carries(record) and labels == []
    elif taking and not refused:
        [note] = world.bodies
        assert carries(note) and world.replay.state["blocked_by"] == [] and labels == []
    else:
        assert world.bodies == [] and labels == []


# proves: S-171-27, S-037-10, S-082-3
@of_each_form
@taken_or_refused
@pytest.mark.parametrize("flag", [(), ("--as-host",)], ids=["without", "with"])
@pytest.mark.parametrize(
    ("config", "said"),
    [(APP, ("no App private key at", "--as-host is refused")), (NOBODY, ("owner chose that agents don't write",) * 2)],
    ids=["app", "none"],
)
def test_s171_27_as_host_never_outranks_the_repos_own_choice(
    tmp_path: Path, form: tuple[str, ...], refused: bool, flag: tuple[str, ...], config: str, said: tuple[str, str]
) -> None:
    world, argv = unset(tmp_path, config, form, refused)
    done = world.run(*argv, *flag, "--json")
    assert (done.code, world.replay.state["calls"]) == (2, [])
    assert said[bool(flag)] in done.json["refusals"][0]["message"]
    assert "allow this one call" not in done.out


# proves: S-171-27
@pytest.mark.parametrize("config", UNSET.values(), ids=UNSET)
def test_s171_27_a_wait_no_identity_allows_is_refused_before_it_links(tmp_path: Path, config: str | None) -> None:
    world, _ = unset(tmp_path, config, FORMS["link"], False)  # the release linked, then had its comment refused
    done = world.run("wait", "7", "--on", f"{REPO}#9", "--why", "the change", "--json")
    assert (done.code, world.replay.state["calls"]) == (2, [])
    assert "--as-host" not in done.out


# -- a failure between two writes ----------------------------------------------------------------


# proves: S-171-3, S-171-28
def test_s171_28_a_wait_whose_comment_fails_names_its_link_and_a_rerun_posts_it(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7, login="amy", body="Please"), "9": issue(9)})
    argv = ("wait", "7", "--on", f"{REPO}#9", "--why", "the change", "--json")
    world.fail(1)
    done = world.run(*argv)
    assert (done.code, done.codes) == (2, ["FAILED"])
    assert done.json["written"] == [f"https://github.com/{REPO}/issues/{n}" for n in (7, 9)]  # the link's two ends
    again = world.run(*argv).json
    assert (again["link"], len(world.bodies)) == ("already linked", 1)
    assert [step.split()[0] for step in world.steps] == ["RELATE", "POST", "POST"]


# proves: S-171-3, S-171-27
@pytest.mark.parametrize("broken", [1, 2])
def test_s171_27_an_unlink_that_fails_anywhere_is_finished_by_a_rerun(tmp_path: Path, broken: int) -> None:
    """The item is held until its last record goes, so no failure drops a hold in silence"""
    world = World.at(tmp_path)
    body = item_marks.with_depends(OWN, REPO, (ItemRef(REPO, 9),))
    assert body is not None
    world.replay.state["items"].update({"7": issue(7, body=body), "9": issue(9)})
    world.replay.state["blocked_by"].append([f"{REPO}#7", f"{REPO}#9"])
    world.fail(broken)
    argv = ("unlink", "#7", "--blocked-by", "#9", "--json")
    done = world.run(*argv)
    assert (done.code, done.codes) == (2, ["FAILED"]) and done.json["written"] != []
    assert world.run(*argv).code == 0
    assert world.replay.state["blocked_by"] == [] and "depends=" not in world.item["issue"]["body"]
    assert len(world.bodies) == 1 and world.labels == []


# proves: S-041-19, S-171-27
@pytest.mark.parametrize("kind", ["--blocked-by", "--child"])
def test_s171_27_a_relation_the_forge_wont_remove_still_holds_so_no_note_says_it_is_gone(
    tmp_path: Path, kind: str
) -> None:
    world = World.at(tmp_path)
    world.replay.state["items"].update({"7": issue(7), "9": issue(9)})
    relations = "blocked_by" if kind == "--blocked-by" else "children"
    world.replay.state[relations].append([f"{REPO}#7", f"{REPO}#9"])
    refusing(world, "removeBlockedBy", "removeSubIssue")
    for _ in range(2):
        done = world.run("unlink", "#7", kind, "#9", "--json")
        assert (done.code, done.json["link"], done.json["error"]) == (0, "text only", DECLINED["message"])
        assert done.json["lines"] == [f"text only: {DECLINED['message']}"]
    assert world.bodies == [] and len(world.replay.state[relations]) == 1


# proves: S-041-19, S-171-27
@pytest.mark.parametrize("own", [True, False], ids=["pair", "comment"])
def test_s171_27_a_relation_the_forge_wont_remove_loses_its_records_alone(tmp_path: Path, own: bool) -> None:
    world = World.at(tmp_path)
    body = item_marks.with_depends(OWN, REPO, (ItemRef(REPO, 9),)) if own else "Please"
    assert body is not None
    held = issue(7, login=BOT if own else "amy", body=body, labels=("text-wait",))
    if not own:
        held["comments"].append(comment(5, BOT, marked(hold_text(ItemRef(REPO, 9), REPO, "the change"))))
    world.replay.state["items"].update({"7": held, "9": issue(9)})
    world.replay.state["blocked_by"].append([f"{REPO}#7", f"{REPO}#9"])
    refusing(world, "removeBlockedBy")
    done = world.run("unlink", "#7", "--blocked-by", "#9", "--json")
    assert (done.code, done.json["link"], done.json["error"]) == (0, "text only", DECLINED["message"])
    assert "depends=" not in world.item["issue"]["body"] and world.bodies == []
    assert world.labels == ["text-wait"]  # S-173-34: a label an older release left is no one's to read or move
    assert world.replay.state["blocked_by"] == [[f"{REPO}#7", f"{REPO}#9"]]


def test_s171_27_the_config_is_the_default_branchs(tmp_path: Path) -> None:
    world = product(tmp_path, COMPONENT)
    path = world.root / ".github" / "shipmill.toml"
    path.write_text(APP, encoding="utf-8")  # a branch that drops its [product] home
    assert world.run("link", "#7", "--blocked-by", f"{API}#9", "--json").codes == ["CROSS_REPO"]
    landed(world.root, APP)
    assert world.run("link", "#7", "--blocked-by", f"{API}#9").code == 0
