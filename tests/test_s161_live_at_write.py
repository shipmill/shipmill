"""Spec 161 section 10 (D-217, #3196): the writes that depend on holds read them live.
`claim N --build` checks N's start at the claim, and `progress N --holds` appends the still-open
list from its own live read. GitHub is a Forge for the item reads, a FakeHub for the claim refs
and an Item for the status comment's gh calls"""

import datetime as dt
import functools
import io
import json
import re
from pathlib import Path

import pytest

from shipmill import cli, item_cache, item_list, model
from shipmill.claims import Claim, ClaimNumber, Until, take
from shipmill.claims import Holder as ClaimHolder
from shipmill.commands import items_show
from shipmill.errors import ReleaseError
from shipmill.model import AS_IS, Holder, ItemFacts, ItemRef, Kind, Triaged
from shipmill.progress import STILL_OPEN, holds_text  # spec 166 build 11 (P-5): out of present
from shipmill.start import unread_take

from . import item_commands
from .test_app import BOT, FakeSigner, key_file
from .test_app import REPO as DEMO
from .test_app_gh import WITH_APP, Host
from .test_app_gh import checkout as demo_checkout
from .test_app_token import MintApi
from .test_claim_cli import GATE, MINE, Hubs, tip_claim
from .test_progress_wait import Chains, Item
from .test_progress_wait import host as host  # noqa: F401  (a fixture)
from .test_s158_item_cache import LOCAL, REPO, T0, Clock, Forge, iso, issue, ref
from .test_s158_items_show import BLOCKER, ISSUE, NOW, PULL
from .test_s158_items_show import checkout as checkout  # noqa: F401  (a fixture)
from .test_s158_items_show import forge as forge  # noqa: F401  (a fixture)
from .test_s161_items_show import WIP, candidate
from .test_s161_items_show import lone as lone  # noqa: F401  (a fixture)

HOLD = model.Labels.of(["shipmill-hold"])
YES = model.Take(model.Answer.YES, model.Action.BUILD, None, ())
CLAIMED = re.compile(r"claimed #4 until \S+ as (\S+)")


def no_graphql(top: Path) -> item_list.GraphQL:
    def graphql(query: str, variables: object) -> dict[str, object]:
        raise AssertionError("no GraphQL read past the item cache's reads")

    return graphql


def reading(forge: Forge, rules: model.Rules = WIP) -> items_show.Sources:
    """What the CLI reads an item's graph through, the start record `candidate`'s"""
    return items_show.Sources(
        lambda top, bot_login: forge,
        lambda settings, top, repo, cache, fresh: rules,
        lambda: NOW,
        no_graphql,
        start_of=lambda rules: candidate,
    )


def hold(hubs: Hubs, holder: ClaimHolder, minutes: int) -> None:
    """holder's claim on #4 until NOW plus minutes, written before the call"""
    until = Until.at(NOW + dt.timedelta(minutes=minutes))
    assert take(hubs.hub, Claim(ClaimNumber(ISSUE), holder, until)).value == "written"
    hubs.hub.calls.clear()


def claim(checkout: Path, forge: Forge, hubs: Hubs, *words: str) -> int:
    """`shipmill claim <words>` in checkout, its live read through forge"""
    args = cli._parser().parse_args(["--repo", str(checkout), "claim", *words])
    live = functools.partial(cli._live_graph, reading(forge))
    return cli._claim(checkout, args, {}, NOW, hubs, live)


def warm(checkout: Path, forge: Forge) -> None:
    """`items show 4` as it is: the cache keeps the listing and the rows it read"""
    assert (
        item_commands.main(
            ["items", "show", str(ISSUE), "--repo", str(checkout), "--json"],
            item_reads=lambda top, bot_login: forge,
            item_rules=lambda settings, top, repo, cache, fresh: WIP,
            now=NOW,
        )
        == 0
    )


def kept(checkout: Path, forge: Forge) -> tuple[int, ...]:
    """The numbers of the listing the checkout's item cache keeps, read with no list read"""
    folder = item_cache.state_folder(checkout)
    assert folder is not None
    found = item_cache.Cache(folder, forge, Clock(), listed_mounts=LOCAL)
    try:
        lists = list(forge.list_reads)
        numbers = tuple(sorted(found.listing(REPO, AS_IS).items))
        assert forge.list_reads == lists
        return numbers
    finally:
        found.close()


# -- S-161-37: claim --build reads the start live and claims only on yes with build


# proves: S-161-37
def test_s161_37_a_hold_filed_by_hand_since_the_listing_was_kept_writes_no_claim(
    checkout: Path, lone: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    warm(checkout, lone)
    capsys.readouterr()
    lone.put(issue(77, labels=HOLD))  # filed by hand on GitHub: the kept listing lacks it
    lists, items = len(lone.list_reads), len(lone.item_reads)
    hubs = Hubs()
    assert claim(checkout, lone, hubs, str(ISSUE), "--build") == 1
    assert hubs.written == []
    assert len(lone.list_reads) == lists + 1 and ref(ISSUE) in lone.item_reads[items:]  # read live
    out = capsys.readouterr().out
    assert "take: no build" in out
    # who: the hold issue's own holder as the rules place it (WIP's default, agent)
    assert "  hold #77: the release hold #77 is open; clears #77 closing; who agent\n" in out
    assert 77 in kept(checkout, lone)  # the listing it read is written to the cache


# proves: S-161-37
def test_s161_37_a_start_the_live_read_finds_free_is_claimed_and_its_rows_written(
    checkout: Path, lone: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    assert claim(checkout, lone, hubs, str(ISSUE), "--build", "--holder", str(MINE)) == 0
    assert capsys.readouterr().out.strip() == f"claimed #4 until 2026-12-15T10:04Z as {MINE}"
    found = tip_claim(hubs, ISSUE)
    assert found is not None and found.holder == MINE
    assert kept(checkout, lone) == (ISSUE, PULL, BLOCKER)


# proves: S-161-37
def test_s161_37_json_prints_the_take_that_holds_it(
    checkout: Path, lone: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    lone.put(issue(77, labels=HOLD))
    hubs = Hubs()
    assert claim(checkout, lone, hubs, str(ISSUE), "--build", "--json") == 1
    printed = json.loads(capsys.readouterr().out)
    assert printed["item"] == f"{REPO}#{ISSUE}" and printed["claim"] is None
    take = printed["take"]
    assert (take["answer"], take["action"]) == ("no", "build")
    assert [(b["clause"], b["on"], b["who"], b["clears"]) for b in take["because"]] == [
        ("hold", f"{REPO}#77", "agent", "#77 closing")
    ]
    assert hubs.written == []


# -- S-161-38: an issue alone, flags checked first, the holder's own claim holds nothing


# proves: S-161-38
def test_s161_38_a_pull_request_exits_2_after_the_read_of_n_writing_no_claim(checkout: Path, lone: Forge) -> None:
    hubs = Hubs()
    with pytest.raises(ReleaseError, match=r"takes an issue, and acme/widget#9 is a pull; no claim was written"):
        claim(checkout, lone, hubs, str(PULL), "--build")
    assert ref(PULL) in lone.item_reads and hubs.written == []


# proves: S-161-38
@pytest.mark.parametrize(
    ("words", "said"),
    [
        (("4", "--build", "--release", "--holder", "h"), "claim --release takes no --build"),
        (("--list", "--build"), "claim --list takes no --build"),
    ],
    ids=["release", "list"],
)
def test_s161_38_release_or_list_with_build_exit_2_before_any_read(
    checkout: Path, lone: Forge, words: tuple[str, ...], said: str
) -> None:
    hubs = Hubs()
    with pytest.raises(ReleaseError, match=said):
        claim(checkout, lone, hubs, *words)
    assert hubs.asked == [] and lone.list_reads == [] and lone.item_reads == []


# proves: S-161-38
def test_s161_38_the_holders_own_claim_holds_nothing_and_anothers_holds_it(
    checkout: Path, lone: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    hold(hubs, MINE, 30)
    assert claim(checkout, lone, hubs, str(ISSUE), "--build", "--holder", str(MINE)) == 0
    assert CLAIMED.fullmatch(capsys.readouterr().out.strip())
    other = Hubs()
    hold(other, GATE, 30)
    assert claim(checkout, lone, other, str(ISSUE), "--build", "--holder", str(MINE)) == 1
    assert f"  claim: claimed by {GATE} until 2026-12-15T09:34Z; clears the claim's release or lapse" in (
        capsys.readouterr().out
    )
    assert other.written == []


# proves: S-161-38
def test_s161_38_json_with_build_prints_the_take_and_the_claim(
    checkout: Path, lone: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()
    assert claim(checkout, lone, hubs, str(ISSUE), "--build", "--json", "--holder", str(MINE)) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["take"]["answer"] == "yes" and printed["take"]["because"] == []
    assert printed["claim"] == f"claimed #4 until 2026-12-15T10:04Z as {MINE}"


# proves: S-161-38
def test_s161_38_claim_without_build_makes_no_start_read(
    checkout: Path, lone: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    hubs = Hubs()

    def no_read(top: Path, bot_login: object) -> Forge:
        raise AssertionError("claim without --build reads no start")

    assert (
        cli.main(["--repo", str(checkout), "claim", str(ISSUE)], claims=hubs, now=NOW, environ={}, item_reads=no_read)
        == 0
    )
    assert CLAIMED.fullmatch(capsys.readouterr().out.strip())
    with pytest.raises(ReleaseError, match="claim takes --json with --list or --build alone"):
        cli.main(["--repo", str(checkout), "claim", str(ISSUE), "--json"], claims=hubs, now=NOW, environ={})


# -- S-161-39: progress --holds appends the still-open list from a live read

SUBJECT, OLD, NEW = 5, 11, 12  # the item the status comment is on, a blocker that closes, one added since
DEMO_RULES = WIP.__class__(
    {
        SUBJECT: Triaged("BLOCKED", f"waits on {DEMO}#{OLD}:open", Holder.POSTPONED),
        OLD: Triaged("IN_PROGRESS", None, Holder.AGENT),
        NEW: Triaged("IN_PROGRESS", None, Holder.AGENT),
    }
)


def demo(number: int, at: dt.datetime = T0, **fields: object) -> ItemFacts:
    return issue(number, at, DEMO, **fields)


def progress(root: Path, host: Host, item: Item, forge: Forge, app: Path, *words: str) -> int:
    return cli.main(
        ["--repo", str(root), "progress", str(SUBJECT), *words],
        api=MintApi(),
        signer=FakeSigner(),
        environ={**host.env(), "SHIPMILL_APP_KEY": str(app)},
        home=host.home,
        gh_runner=lambda argv, env: item(argv, env)[0],
        gh_feed=lambda argv, env, fed: item(argv, env)[0],
        gh_capture=item,
        stdin=io.StringIO(""),
        chains=Chains(),
        item_reads=lambda top, bot_login: forge,
        item_rules=lambda settings, top, repo, cache, fresh: DEMO_RULES,
        item_graphql=no_graphql,
        now=NOW,
    )


@pytest.fixture
def demo_forge() -> Forge:
    found = Forge()
    found.put(demo(SUBJECT, waits_on=(ItemRef(DEMO, OLD),)))
    found.put(demo(OLD))
    return found


def still_open(body: str) -> list[str]:
    lines = body.splitlines()
    if STILL_OPEN not in lines:
        return []
    return [line for line in lines[lines.index(STILL_OPEN) + 1 :] if line.startswith("- ")]


# proves: S-161-39
def test_s161_39_the_list_is_read_live_not_from_the_cache(
    tmp_path: Path, host: Host, demo_forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = demo_checkout(tmp_path, WITH_APP), key_file(tmp_path)
    item = Item()
    assert progress(root, host, item, demo_forge, key, "--text", "Waits on its blocker", "--holds", "--dry-run") == 0
    [listed] = still_open(capsys.readouterr().out)
    assert re.fullmatch(rf"- #{OLD}: IN_PROGRESS, holder `[a-z]+`, needs .+", listed), listed
    # on GitHub since: #11 closed, which the cache still holds open, and #12 added, which it lacks
    later = T0 + dt.timedelta(minutes=1)
    demo_forge.put(demo(OLD, later, open=False, closed_at=iso(later)))
    demo_forge.put(demo(NEW, later))
    demo_forge.put(demo(SUBJECT, later, waits_on=(ItemRef(DEMO, OLD), ItemRef(DEMO, NEW))))
    assert progress(root, host, item, demo_forge, key, "--text", "Waits on its blocker", "--holds") == 0
    capsys.readouterr()
    [(_, author, body)] = item.comments
    assert author == BOT
    [listed] = still_open(body)
    assert listed.startswith(f"- #{NEW}: IN_PROGRESS, holder `")
    assert body.index("Waits on its blocker") < body.index(STILL_OPEN)


# proves: S-161-39
def test_s161_39_with_none_open_the_body_is_written_as_given(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = demo_checkout(tmp_path, WITH_APP), key_file(tmp_path)
    alone = Forge()
    alone.put(demo(SUBJECT))
    item = Item()
    assert progress(root, host, item, alone, key, "--text", "Building", "--holds") == 0
    capsys.readouterr()
    [(_, _, body)] = item.comments
    assert STILL_OPEN not in body and "Building" in body
    assert alone.list_reads == [DEMO]


# proves: S-161-39
def test_s161_39_without_holds_progress_reads_nothing(
    tmp_path: Path, host: Host, demo_forge: Forge, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = demo_checkout(tmp_path, WITH_APP), key_file(tmp_path)
    item = Item()
    assert progress(root, host, item, demo_forge, key, "--text", "Building") == 0
    capsys.readouterr()
    assert demo_forge.list_reads == [] and demo_forge.item_reads == []
    [(_, _, body)] = item.comments
    assert STILL_OPEN not in body


def test_s161_39_the_list_names_an_unread_node_and_escapes_its_text() -> None:
    """A node the read couldn't give is listed with why, on one line"""
    root, gone = ItemRef(REPO, 1), ItemRef(REPO, 2)
    why, needs = "HTTP 502\nx", "a read that succeeds"
    nodes = {
        root: model.Node(Kind.ISSUE, "t", (), True, "BLOCKED", Holder.POSTPONED, (), YES, False),
        gone: model.Node(None, None, (), None, None, None, (needs,), unread_take(why), False, why),
    }
    edges = (model.Edge(root, gone, model.EdgeType.WAITS_ON),)
    graph = model.ItemGraph(root, NOW, nodes, edges, model.Detail())
    assert holds_text(graph).splitlines() == [
        STILL_OPEN,
        "- #2: unread: HTTP 502\\nx, holder `none`, needs a read that succeeds",
    ]
