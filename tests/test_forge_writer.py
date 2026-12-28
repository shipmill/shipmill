"""`forge.writer`: whom a write goes out as, and what a body passes before it is sent (S-171-6). The
refusals `shipmill gh` prints of it are also held by `test_app_gh.py`"""

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import ops
from shipmill.agents import gh_identity_of
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items.hub import Unsettled
from shipmill.domain.leaks import LeakRefused
from shipmill.domain.marks.agent_marker import BODY_LIMIT, carries
from shipmill.domain.reference import ItemRef
from shipmill.forge.call_path import BUCKET_ENV
from shipmill.forge.item_hub import ItemHub
from shipmill.forge.writer import App, AppReach, Decided, Folder, Host, OneCall, Writer, identity
from shipmill.store.token_files import TokenFiles

from .test_app import APP_ID, FakeSigner, key_file
from .test_decider_token import ACCESS, FakeWeb, UserApi, now, store
from .write_world import CONFIG, NUMBER, REPO, World

AS_APP = CONFIG.replace('identity = "host"', f"app_id = {APP_ID}")
NO_CHOICE = CONFIG.replace('identity = "host"\n', "")
NONE = CONFIG.replace('"host"', '"none"')
REF = ItemRef(REPO, NUMBER)
TOKEN = "ghp_" + "a1B2" * 9


@dataclass
class Asked:
    """gh, recording the environment of each call"""

    world: World
    envs: list[dict[str, str]] = field(default_factory=list)

    def __call__(self, args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        self.envs.append(dict(env))
        return self.world.replay.gh(args, env, stdin)


def reach() -> AppReach:
    return AppReach(UserApi(expires_from=now()), FakeSigner(), FakeWeb(), TokenFiles())


def as_app(tmp_path: Path) -> tuple[World, Writer, Asked]:
    world = World.at(tmp_path, config=AS_APP)
    gh = Asked(world)
    environ = {"SHIPMILL_APP_KEY": str(key_file(tmp_path)), "GH_TOKEN": "the-hosts"}
    writer = Writer(world.root, REPO, "decision answer", environ=environ, home=world.home, reach=reach(), gh=gh)
    return world, writer, gh


# proves: S-171-6
@pytest.mark.parametrize(
    ("config", "host", "write", "chosen"),
    [
        (CONFIG, False, True, Host),
        (NO_CHOICE, True, True, Host),  # --as-host
        (NO_CHOICE, False, False, Host),  # a read
        (NONE, False, False, Host),
        (AS_APP, False, True, App),
        (AS_APP, False, False, App),
        (NO_CHOICE, False, True, "refusing a write to romamo/demo as the host's gh login"),
        (NONE, True, True, "owner chose that agents don't write"),
        (AS_APP, True, True, "--as-host is refused"),
    ],
)
def test_s171_6_the_config_and_as_host_choose_the_identity(
    tmp_path: Path, config: str, host: bool, write: bool, chosen: type | str
) -> None:
    world = World.at(tmp_path, config=config)
    folder, agents = Folder.of(world.root), gh_identity_of(world.root)
    once = OneCall("decision answer", ("7",), host)
    if isinstance(chosen, type):
        found = identity(folder, agents, reach(), {"GH_TOKEN": ""}, world.home, write=write, once=once)
        assert isinstance(found, chosen)
        assert not isinstance(found, Host) or found.env == {}  # GH_TOKEN is never set but empty
        return
    with pytest.raises(ShipmillError, match=chosen):
        identity(folder, agents, reach(), {}, world.home, write=write, once=once)
    writer = Writer(
        world.root,
        REPO,
        "decision answer",
        environ={},
        home=world.home,
        once=once,
        gh=world.replay.gh,
        reach=AppReach.real(TokenFiles()),
    )
    with pytest.raises(ShipmillError, match=chosen):
        ItemHub(writer).comment(REF, "x")
    assert world.replay.state["calls"] == []


def test_s171_6_a_folder_in_no_checkout_has_no_identity_to_write_as(tmp_path: Path) -> None:
    folder = Folder.of(tmp_path)
    with pytest.raises(ShipmillError, match="is in no git checkout"):
        identity(folder, gh_identity_of(tmp_path), reach(), {}, tmp_path, write=True)


def test_s171_6_the_app_writes_with_its_token_on_its_own_bucket(tmp_path: Path) -> None:
    world, writer, gh = as_app(tmp_path)
    ItemHub(writer).comment(REF, "x")
    assert {(env["GH_TOKEN"], env[BUCKET_ENV]) for env in gh.envs} == {("token-1", f"app-{APP_ID}-romamo")}
    assert carries(world.bodies[-1])


def test_s171_6_the_app_without_its_key_is_refused_before_any_call(tmp_path: Path) -> None:
    world = World.at(tmp_path, config=AS_APP)
    writer = Writer(world.root, REPO, "decision answer", environ={}, home=world.home, reach=reach(), gh=world.replay.gh)
    with pytest.raises(ShipmillError, match="no App private key at"):
        ItemHub(writer).comment(REF, "x")
    assert world.replay.state["calls"] == []


# proves: S-171-6
def test_s171_6_the_deciders_own_token_writes_and_without_one_the_app_says_why(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    decider = AS_APP.replace("[agents.roles]", 'author = "decider"\n\n[agents.roles]')
    world = World.at(tmp_path, config=decider)
    store(tmp_path)
    environ = {"SHIPMILL_APP_KEY": str(key_file(tmp_path))}
    gh = Asked(world)
    writer = Writer(world.root, REPO, "decision answer", environ=environ, home=world.home, reach=reach(), gh=gh)
    route = f"repos/{REPO}/issues/{NUMBER}/comments"
    for decided, token, line in (
        (Decided("octocat", "filed #9"), ACCESS, "author: `@octocat`, who filed #9"),
        (Decided("hubot", "filed #9"), "token-1", "author: the App; `@hubot` has not run"),
        (Decided(None, "nobody decided it"), "token-1", "author: the App; nobody decided it"),
    ):
        writer.write(REF, ["api", route, "-f", "body=x"], speaker=writer.speaker(decided))
        assert gh.envs[-1]["GH_TOKEN"] == token
        assert (BUCKET_ENV in gh.envs[-1]) is (token != ACCESS)  # a person's token spends none of shipmill's
        assert line in capsys.readouterr().err


# -- what a body passes ------------------------------------------------------------------------


def test_s171_6_a_text_over_githubs_limit_or_leaking_is_never_sent(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    hub = ItemHub(world.writer(world.root, REPO, "decision answer"))
    with pytest.raises(ShipmillError, match="over GitHub's limit"):
        hub.comment(REF, "x" * BODY_LIMIT)
    with pytest.raises(LeakRefused) as refused:
        hub.vet(f"the key is {TOKEN}")
    assert refused.value.kinds and TOKEN not in str(refused.value)
    assert world.steps == []


@pytest.mark.parametrize(
    ("stderr", "unsettled"),
    [("gh: Validation Failed (HTTP 422)", False), ("HTTP 502: Bad Gateway", True), ("unexpected EOF", True)],
)
def test_s171_6_a_failed_write_says_whether_it_may_have_landed(tmp_path: Path, stderr: str, unsettled: bool) -> None:
    world = World.at(tmp_path)
    world.fail(0, stderr)
    with pytest.raises(ShipmillError) as raised:
        ItemHub(world.writer(world.root, REPO, "decision answer")).comment(REF, "x")
    assert isinstance(raised.value, Unsettled) is unsettled


def test_s171_6_a_write_is_no_read(tmp_path: Path) -> None:
    world = World.at(tmp_path)
    with pytest.raises(ValueError, match="is a write"):
        world.writer(world.root, REPO, "decision answer").read("issue", "edit", "7", "--add-label", "x")


# -- the other hubs ----------------------------------------------------------------------------


def test_the_item_hub_edits_labels_files_and_closes(tmp_path: Path) -> None:
    from shipmill.domain.items.item import Closed

    world = World.at(tmp_path)
    hub = ItemHub(world.writer(world.root, REPO, "decision answer"))
    posted = hub.comment(REF, "first")
    assert hub.edit_comment(REF, posted.id, "second").url == posted.url
    assert world.bodies[-1].startswith("second")
    thread = hub.thread(NUMBER)
    assert thread.posts[-1].id == posted.id and thread.viewer == hub.viewer()
    hub.add_label(thread, "held")
    assert "held" in hub.thread(NUMBER).labels
    filed = hub.create_issue("A title", "Its text", ["held"])
    assert world.replay.sent()[-1]["body"]["labels"] == ["held"]
    assert filed.ref.repo == REPO and hub.close_issue(REF, Closed.NOT_PLANNED).ref == REF
    assert world.item["issue"]["state_reason"] == "not_planned"


@pytest.mark.parametrize("stderr", ["HTTP 502: Bad Gateway", "gh: Validation Failed (HTTP 422)"])
def test_s171_3_an_issue_that_may_have_been_filed_says_where_to_look(tmp_path: Path, stderr: str) -> None:
    world = World.at(tmp_path)
    world.fail(0, stderr)
    hub = ItemHub(world.writer(world.root, REPO, "decision answer"))
    with pytest.raises(ShipmillError) as raised, ops.Writes() as writes:
        writes.made(hub.create_issue("A title", "Its text"))
    assert isinstance(raised.value, ops.Partial) is ("502" in stderr)
    if isinstance(raised.value, ops.Partial):
        assert "may have gone through" in str(raised.value) and raised.value.written == ()
        assert raised.value.refusals[0].fix == "read the repo's newest items before running it again"


def test_s171_3_a_gh_killed_during_a_write_leaves_it_unknown(tmp_path: Path) -> None:
    def killed(args: list[str], env: Mapping[str, str], stdin: str | None) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, -9, "", "")

    world = World.at(tmp_path)
    writer = Writer(
        world.root, REPO, "decision answer", environ={}, home=world.home, gh=killed, reach=AppReach.real(TokenFiles())
    )
    with pytest.raises(Unsettled):
        writer.write(REF, ["issue", "edit", "7", "--add-label", "held"])


def test_s171_6_a_desk_hands_its_writer_to_an_adapter_of_the_commands_own(tmp_path: Path) -> None:
    """A call beside `ItemHub`'s, such as a review, goes through the same writer, so as the same identity"""
    world = World.at(tmp_path)
    found = world.desk(world.root, "review record", write=True)
    ItemHub(found.writer).comment(ItemRef(REPO, NUMBER), "by an adapter of its own")
    assert world.steps == [f"POST repos/{REPO}/issues/{NUMBER}/comments"]
    assert found.writer.identity() == found.hub._writer.identity()
