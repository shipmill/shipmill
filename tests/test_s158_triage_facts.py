"""#2915, spec 158: the triage read's gate (UNTRUSTED, UPSTREAM, NEEDS_DECISION, DECIDED, VETOED)
reads an issue's facts, `model.ItemFacts`, never its text, and gives the readings the node's text
gives, before and after a round trip through the item cache's row"""

import datetime as dt
import json
import os
import subprocess
import sys
from collections.abc import Container, Sequence
from pathlib import Path
from typing import Any

import pytest

from shipmill import item_facts
from shipmill.domain import author as domain_author
from shipmill.domain import reference
from shipmill.domain.errors import ShipmillError
from shipmill.domain.items import item, item_rules, item_text, readings, state, triage_text
from shipmill.domain.marks import codec, question_family
from shipmill.domain.marks.agent_marker import carries, marked
from shipmill.forge import triage_facts
from shipmill.host.origin_head import state_folder
from shipmill.ops.label_move import WITHDRAWN
from shipmill.ops.relay import relay_body
from shipmill.store.cache import Cache, NoReads
from shipmill.store.codec import encode

from . import configs, questions, threads
from .conftest import inited_checkout
from .in_process import keep_facts
from .test_triage_state import comment, first_page, forward, open_issue
from .test_triage_upstream import FAKE_GH, FAKE_UVX, TRIAGE
from .triage_out import as_lines

REPO = ("o", "r")
BOT = "shipmill-app[bot]"
T0 = dt.datetime(2026, 12, 15, 9, 0, tzinfo=dt.UTC)
LOCAL = "/dev/disk3s5 on / (apfs, local, journaled)\n"
QUESTION = questions.question("which flag?", ("--x", "--y"), to="amy")
DECIDED = questions.decided("build", T0 + dt.timedelta(days=1), "--x", to="amy")
HANDLED = threads.veto_handled(text="Taken back")
AGENT = "<!-- shipmill:agent -->"
TAKEN_BACK = marked(f"{WITHDRAWN}\nAnother item decided it")
ANSWER_RELAY = marked(question_family.relay_pair("o/r", by="amy", option=1))
UPGRADE = configs.upgrade("lanes-v2", "0.40.0", "Move the lanes")
MAINTAINERS = frozenset({"amy"})
GATE_STATES = {"UNTRUSTED", "UPSTREAM", "NEEDS_DECISION", "DECIDED", "VETOED"}


def author(login: str, bot: bool = False) -> dict[str, str]:
    """GraphQL's author: a Bot's login comes without "[bot]" """
    return {"__typename": "Bot" if bot else "User", "login": login.removesuffix("[bot]") if bot else login}


def vetoed(by: str, prose: Sequence[str] = (), **keys: object) -> str:
    """A relayed veto as `shipmill decision veto` writes it: own=yes veto=yes (spec 160 section 2)"""
    marks: dict[str, object] = {"by": by, "own": True, "veto": True, **keys}
    return marked(relay_body(question_family.REPO, marks, list(prose), "Claude Code"))


def said(body: str, who: str | None = None, association: str | None = None, minute: int = 0) -> dict[str, Any]:
    """A comment: shipmill's own (the agent marker on a line of its own) by the App unless who
    says otherwise, as D-62 reads it where the App is set; a person's by amy, an OWNER"""
    signed = any(line.strip() == AGENT for line in body.splitlines())
    who = who if who is not None else BOT if signed else "amy"
    association = association if association is not None else "NONE" if who == BOT else "OWNER"
    bot = who.endswith("[bot]")
    at = (T0 + dt.timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {**comment(body, at), "author": author(who, bot), "authorAssociation": association}


def asked(minute: int = 0) -> dict[str, Any]:
    return said(QUESTION, BOT, "NONE", minute)


OPENED = "2026-12-15T07:00:00Z"  # when issue() opens an issue


def body_read(
    number: int, created: str, comments: Sequence[dict[str, Any]], thread: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """S-160-22: the App's readings comment that reads the issue's body as holding nothing, so a
    trusted person's body owes no reading and the issue reads as its markers say; and each of
    comments carrying no agent marker as a session reads its text (threads.typed: a veto, a done
    report, else a direct answer to the newest question before it), by its databaseId (spec 160
    section 3)"""
    marks = [
        codec.Marker.of(codec.READ_KIND, "o/r", of=codec.CommentRef(None), edited=stamp(created), v=codec.READ_VERSION)
    ]
    for c in comments:
        if "databaseId" in c and not carries(str(c["body"])):
            at = stamp(str(c.get("lastEditedAt") or c["createdAt"]))
            before = thread[: thread.index(c)]
            asked_ = [int(q["databaseId"]) for q in before if question_family.is_question(str(q["body"]))]
            keys = threads.typed(str(c["body"]), asked_[-1] if asked_ else None)
            marks.append(
                codec.Marker.of(
                    codec.READ_KIND,
                    "o/r",
                    of=codec.CommentRef(c["databaseId"]),
                    edited=at,
                    v=codec.READ_VERSION,
                    **keys,
                )
            )
    read = said(readings.bodies(marks, "o/r")[0], BOT, "NONE", 59)
    return {**read, "databaseId": 9000 + number}


def stamp(text: str) -> dt.datetime:
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)


def issue(
    *comments: dict[str, Any],
    labels: tuple[str, ...] = (),
    by: dict[str, str] | None = None,
    association: str = "OWNER",
    body: str = "",
    number: int = 7,
    created: str = OPENED,
) -> dict[str, Any]:
    """An open issue as the triage read's query returns it, with its native relations, comments
    oldest first"""
    # a comment naming no databaseId is read as a session reads its text; one naming it, as it is
    fresh = [i for i, c in enumerate(comments) if "databaseId" not in c]
    numbered = [{"databaseId": 100 * number + i, **c} for i, c in enumerate(comments, 1)]
    node = open_issue(number, [*numbered, body_read(number, created, [numbered[i] for i in fresh], numbered)], labels)
    node.update(
        body=body,
        author=by or author("amy"),
        authorAssociation=association,
        createdAt=created,  # the read asks it, so the body's marks are read (spec 160)
        updatedAt="2026-12-15T08:00:00Z",
        blockedBy=forward([]),
        subIssues=forward([]),
        parent=None,
    )
    return node


APP_BODY: dict[str, Any] = {
    "labels": ("needs-decision",),
    "by": author(BOT, bot=True),
    "association": "NONE",
    "body": QUESTION,
}

# Every path of the gate, each as the node's text reads it
NODES: dict[str, dict[str, Any]] = {
    "plain": issue(said("Looks right")),
    "outsider": issue(by=author("eve"), association="NONE"),
    "first-timer": issue(by=author("eve"), association="FIRST_TIME_CONTRIBUTOR"),
    "the bot's own": issue(by=author(BOT, bot=True), association="NONE"),
    "a deleted author's": issue(by=None, association="NONE") | {"author": None},
    "the workflow's upgrade": issue(
        by=author("github-actions[bot]", bot=True), association="NONE", labels=("shipmill-upgrade",), body=UPGRADE
    ),
    "a User named like the workflow's Bot": issue(
        by=author("github-actions[bot]"), association="NONE", labels=("shipmill-upgrade",), body=UPGRADE
    ),
    "an upgrade without its marker": issue(
        by=author("github-actions[bot]", bot=True), association="NONE", labels=("shipmill-upgrade",)
    ),
    "upstream": issue(labels=("upstream",)),
    "upstream asking": issue(asked(), labels=("upstream", "needs-decision")),
    "upstream answered": issue(asked(), said("acme/api owns it", minute=1), labels=("upstream", "needs-decision")),
    "labelled, no question": issue(labels=("needs-decision",)),
    "asked": issue(asked(), labels=("needs-decision",)),
    "answered": issue(asked(), said("--x", "bob", "MEMBER", 1), labels=("Needs-Decision",)),
    # #3386, D-182: a withdrawn question is gone, the question before it is the open one
    "answered, a second question withdrawn": issue(
        asked(), said("1", "bob", "MEMBER", 1), asked(2), said(TAKEN_BACK, minute=3), labels=("needs-decision",)
    ),
    "answered by a relay, a second question withdrawn": issue(
        asked(), said(ANSWER_RELAY, minute=1), asked(2), said(TAKEN_BACK, minute=3), labels=("needs-decision",)
    ),
    "asked, a second question answered and withdrawn": issue(
        asked(), asked(1), said("1", "bob", "MEMBER", 2), said(TAKEN_BACK, minute=3), labels=("needs-decision",)
    ),
    "the only question withdrawn": issue(asked(), said(TAKEN_BACK, minute=1), labels=("needs-decision",)),
    "answered by an outsider": issue(asked(), said("--y!", "eve", "NONE", 1), labels=("needs-decision",)),
    "answered by an agent": issue(asked(), said(f"--x\n\n{AGENT}", minute=1), labels=("needs-decision",)),
    "answered with the marker quoted inline": issue(
        asked(), said(f"--x, not `{AGENT}` here", minute=1), labels=("needs-decision",)
    ),
    "answered by a deleted account": issue(
        asked(), {**said("--x", minute=1), "author": None}, labels=("needs-decision",)
    ),
    "a person asked after the bot": issue(asked(), said(QUESTION, minute=1), labels=("needs-decision",)),
    "the person's question answered": issue(
        said(QUESTION, minute=0), said("--x", "bob", "MEMBER", 1), labels=("needs-decision",)
    ),
    "an outsider's question": issue(said(QUESTION, "eve", "NONE"), labels=("needs-decision",)),
    # #3612, S-150-4: `decision ask --new` files the question as the issue's body
    "the App's body asks": issue(**APP_BODY),
    "the App's body answered": issue(said("--x", "bob", "MEMBER", 1), **APP_BODY),
    "the App's body answered by a relay": issue(said(ANSWER_RELAY, minute=1), **APP_BODY),
    "the App's body, then a comment question": issue(said("--x", "bob", "MEMBER", 1), asked(2), **APP_BODY),
    "an outsider's body asks": issue(
        said("--x", "bob", "MEMBER", 1), labels=("needs-decision",), by=author("eve"), association="NONE", body=QUESTION
    ),
    "decided, no veto": issue(said(DECIDED, BOT, "NONE"), labels=("decided",)),
    "vetoed": issue(said(DECIDED, BOT, "NONE"), said("Veto: keep --y", "bob", "MEMBER", 1), labels=("decided",)),
    "vetoed by an outsider": issue(said(DECIDED, BOT, "NONE"), said("veto", "eve", "NONE", 1), labels=("decided",)),
    "vetoed by an agent": issue(said(DECIDED, BOT, "NONE"), said(f"veto\n{AGENT}", minute=1), labels=("decided",)),
    "vetoed before the decision": issue(said("veto", minute=0), said(DECIDED, BOT, "NONE", 1), labels=("decided",)),
    "a veto handled": issue(
        said(DECIDED, BOT, "NONE"), said("veto", minute=1), said(HANDLED, BOT, "NONE", 2), labels=("decided",)
    ),
    "a veto after its handling": issue(
        said(DECIDED, BOT, "NONE"),
        said("veto", minute=1),
        said(HANDLED, BOT, "NONE", 2),
        said("VETO again", "bob", "MEMBER", 3),
        labels=("decided",),
    ),
    "an outsider's decided marker": issue(said(DECIDED, "eve", "NONE"), said("veto", minute=1), labels=("decided",)),
    "a relayed veto": issue(
        said(DECIDED, BOT, "NONE"),
        said(vetoed("amy", ["Their own answer: keep it open"], basis="item"), BOT, "NONE", 1),
        labels=("decided",),
    ),
    "a relayed veto of someone else": issue(
        said(DECIDED, BOT, "NONE"), said(vetoed("zed"), BOT, "NONE", 1), labels=("decided",)
    ),
    "a relay refused": issue(
        said(DECIDED, BOT, "NONE"),
        said(vetoed("amy", ["A paragraph more"], refused="format"), BOT, "NONE", 1),
        labels=("decided",),
    ),
    "a legacy relay": issue(  # prose no reader reads (spec 160 section 6)
        said(DECIDED, BOT, "NONE"),
        said("Decision by @amy\n\nown: veto\n\nA paragraph more", BOT, "NONE", 1),
        labels=("decided",),
    ),
    "a relayed answer that is no veto": issue(
        said(DECIDED, BOT, "NONE"),
        said(questions.relay(1, by="amy", asked_body=QUESTION), BOT, "NONE", 1),
        labels=("decided",),
    ),
    "a relay by someone not the bot": issue(
        said(DECIDED, BOT, "NONE"), said(vetoed("amy"), "bob", "MEMBER", 1), labels=("decided",)
    ),
}
FLAGS = [(bot, only) for bot in (None, BOT) for only in (False, True)]


def round_trip(folder: Path, facts: item.ItemFacts) -> item.ItemFacts:
    """The facts written to the item cache's row and read back by its codec"""
    cache = Cache(folder, NoReads(), lambda: T0, listed_mounts=LOCAL)
    try:
        assert cache.write(facts, T0)
        known = cache.known(facts.ref)
    finally:
        cache.close()
    assert known is not None
    return known.facts


def gate(
    facts: item.ItemFacts, bot: str | None, only: bool, maintainers: Container[str] = MAINTAINERS
) -> tuple[str, str] | None:
    return item_rules.gate_rule(facts, bot, only, None, maintainers)


@pytest.mark.parametrize("name", sorted(NODES))
def test_the_gate_reads_the_facts_as_the_text_reads_the_node(tmp_path: Path, name: str) -> None:
    node = NODES[name]
    facts = item_facts.issue_facts(node, REPO)
    kept = round_trip(tmp_path / "shipmill", facts)
    assert kept == facts
    for bot, only in FLAGS:
        for maintainers in (MAINTAINERS, frozenset()):
            said = triage_text.gated(node, bot, only, None, maintainers)
            assert gate(facts, bot, only, maintainers) == said, (bot, only, maintainers)
            assert gate(kept, bot, only, maintainers) == said, (bot, only, maintainers)


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("answered, a second question withdrawn", ("DECIDED", "answered by @bob")),
        ("answered by a relay, a second question withdrawn", ("DECIDED", "answered by @amy")),
        ("asked, a second question answered and withdrawn", ("NEEDS_DECISION", "waits on a reply")),
        ("the only question withdrawn", ("NEEDS_DECISION", "labelled, no question")),
    ],
)
def test_3386_a_withdrawn_question_is_gone_for_the_gate(name: str, found: tuple[str, str]) -> None:
    assert gate(item_facts.issue_facts(NODES[name], REPO), BOT, False) == found
    assert triage_text.gated(NODES[name], BOT, False, None, MAINTAINERS) == found


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("the App's body asks", ("NEEDS_DECISION", "waits on a reply")),
        ("the App's body answered", ("DECIDED", "answered by @bob")),
        ("the App's body answered by a relay", ("DECIDED", "answered by @amy")),
        ("the App's body, then a comment question", ("NEEDS_DECISION", "waits on a reply")),
        ("an outsider's body asks", ("NEEDS_DECISION", "labelled, no question")),
    ],
)
def test_3612_a_body_question_reads_alike_by_facts_and_by_text(name: str, found: tuple[str, str]) -> None:
    assert gate(item_facts.issue_facts(NODES[name], REPO, BOT), BOT, False) == found
    assert triage_text.gated(NODES[name], BOT, False, None, MAINTAINERS) == found


def test_the_fixtures_reach_every_state_of_the_gate() -> None:
    found = {
        (triage_text.gated(node, bot, only, None, MAINTAINERS) or ("none", ""))[0]
        for node in NODES.values()
        for bot, only in FLAGS
    }
    assert found == GATE_STATES | {"none"}


def test_the_gate_reads_what_only_the_text_said_before() -> None:
    """The facts carry each marker the gate reads: a veto, a veto handled, a relay's login and
    veto, the agent marker on a line of its own, a Bot author, and an upgrade's id"""
    facts = item_facts.issue_facts(NODES["a relayed veto"], REPO)
    relay = facts.comments[1]
    said = relay_of(relay)
    assert said is not None and (said.by, said.veto, said.refused) == ("amy", True, None)
    assert relay.agent and relay.author == domain_author.Author(BOT, domain_author.Association.NONE, True)
    refused = relay_of(item_facts.issue_facts(NODES["a relay refused"], REPO).comments[1])
    assert refused is not None and refused.by == "amy" and refused.refused is not None
    assert relay_of(item_facts.issue_facts(NODES["a legacy relay"], REPO).comments[1]) is None
    vetoes = item_facts.issue_facts(NODES["a veto after its handling"], REPO).comments[:-1]  # less body_read
    # a typed veto is no marker of its comment: its reading, veto=yes, carries it (spec 160 section 3)
    assert [item_text.opening_kind(r) for r in vetoes] == ["decided", None, "veto-handled", None]
    inline = item_facts.issue_facts(NODES["answered with the marker quoted inline"], REPO).comments[1]
    assert not inline.agent  # a quote of the marker mid-line is no agent's comment (by_agent)
    upgrade = item_facts.issue_facts(NODES["the workflow's upgrade"], REPO)
    assert upgrade.body is not None
    assert [(m.kind, m.spot is not None and m.spot.head) for m in upgrade.body.marks][0] == ("upgrade", True)
    assert item_rules.upgrade_issue(upgrade) and upgrade.author == domain_author.Author(
        "github-actions[bot]", domain_author.Association.NONE, True
    )
    assert item_facts.issue_facts(NODES["a User named like the workflow's Bot"], REPO).author == domain_author.Author(
        "github-actions[bot]", domain_author.Association.NONE, False
    )


def test_the_facts_hold_no_text_of_a_relay_or_a_veto(tmp_path: Path) -> None:
    facts = item_facts.issue_facts(NODES["a relayed veto"], REPO)
    row = encode(facts, T0).row
    stored = json.dumps(row)
    for text in ("keep it open", "Basis", "Decided at notify", "Decision by"):
        assert text not in stored


def relay_of(remark: item.Remark) -> question_family.Relay | None:
    """What a comment's opening relay marker says (S-160-18: a relay is its marker's keys)"""
    found = remark.opening
    return None if found is None or found.kind != question_family.RELAY_KIND else question_family.of_relay(found)


def test_model_a_relay_marker_refuses_what_is_no_login() -> None:
    with pytest.raises(ShipmillError):
        codec.Marker.of("relay", "o/r", by="no such login!", option=1)
    relay = codec.Marker.of("relay", "o/r", by="amy", option=1)
    with pytest.raises(ShipmillError, match="holds no marker"):
        item.Remark(domain_author.Author("amy", domain_author.Association.OWNER), T0, marks=(relay,))


def checkout(path: Path) -> Path:
    inited_checkout(path)
    return path


def run_in_checkout(top: Path, nodes: list[dict[str, Any]], *args: str) -> subprocess.CompletedProcess[str]:
    """triage_state.py in a checkout, over test_triage_upstream's fake gh and uvx, with the
    host's `mount` on PATH, which the item cache reads its folder's file system with"""
    fakes = top / "fakes"
    fakes.mkdir(exist_ok=True)
    for tool, text in (("gh", FAKE_GH), ("uvx", FAKE_UVX)):
        fake = fakes / tool
        fake.write_text(text.format(python=sys.executable), encoding="utf-8")
        fake.chmod(0o700)
    data = top / "gh.json"
    data.write_text(json.dumps({"data": {"repository": first_page(nodes)}}), encoding="utf-8")
    path = os.pathsep.join([str(fakes), "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    env = {"PATH": path, "FAKE_GH_DATA": str(data)}
    cmd = [sys.executable, str(TRIAGE), "o/r", "--json", *args]
    return as_lines(subprocess.run(cmd, capture_output=True, text=True, check=False, env=env, cwd=top))


def test_the_triage_read_prints_the_gate_its_rows_facts_give(tmp_path: Path) -> None:
    """The triage read's gating, as it prints it, is the gate rule over the facts its run wrote to
    the item cache: a row read back gives every printed gate state"""
    chosen = ("asked", "answered", "labelled, no question", "vetoed", "a relayed veto", "outsider", "plain")
    nodes = [{**NODES[name], "number": n} for n, name in enumerate(chosen, start=1)]
    top = checkout(tmp_path / "clone")
    proc = run_in_checkout(top, nodes, "--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy")
    assert proc.returncode in (0, 1), proc.stderr
    printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
    assert len(printed) == len(nodes), (proc.stdout, proc.stderr)
    folder = state_folder(top)
    assert folder is not None
    cache = Cache(folder, NoReads(), lambda: T0, listed_mounts=LOCAL)
    try:
        rows = {n: cache.known(reference.ItemRef("o/r", n)) for n in printed}
    finally:
        cache.close()
    gated = {}
    for n, known in rows.items():
        assert known is not None, n
        gated[n] = item_rules.gate_rule(known.facts, BOT, True, None, MAINTAINERS)
    assert {n: g for n, g in gated.items() if g is not None} == {
        n: s for n, s in printed.items() if s[0] in GATE_STATES
    }
    assert {s[0] for s in printed.values()} >= {"NEEDS_DECISION", "DECIDED", "VETOED", "UNTRUSTED"}


# A login model.LOGIN refuses (no login holds a "/"), so the issue's facts are refused
REFUSED_LOGIN = "eve/acme"
REFUSED = issue(by=author(REFUSED_LOGIN), association="NONE", number=1)


def test_an_issue_whose_facts_are_refused_is_gated_by_its_text() -> None:
    with pytest.raises(ShipmillError):
        item_facts.issue_facts(REFUSED, REPO)
    assert triage_facts.readable_facts(REFUSED, REPO) is None
    assert triage_text.gated(REFUSED, BOT, True) == ("UNTRUSTED", f"opened by @{REFUSED_LOGIN} (none)")


def test_a_refused_issue_leaves_no_row_an_earlier_read_wrote(tmp_path: Path) -> None:
    """An issue whose facts a read refuses drops the row an earlier read of it wrote, so no
    reader of the cache is served its stale facts"""
    top = checkout(tmp_path / "clone")
    earlier = issue(said("Looks right"), number=1)
    keep_facts([earlier], REPO, T0, top)
    folder = state_folder(top)
    assert folder is not None
    cache = Cache(folder, NoReads(), lambda: T0, listed_mounts=LOCAL)
    try:
        assert cache.known(reference.ItemRef("o/r", 1)) is not None
    finally:
        cache.close()
    refused = {**earlier, "updatedAt": "2026-12-15T10:00:00Z"}
    refused["comments"] = {"nodes": [*earlier["comments"]["nodes"], said("+1", REFUSED_LOGIN, "NONE", 5)]}
    assert triage_facts.readable_facts(refused, REPO) is None
    keep_facts([refused], REPO, T0 + dt.timedelta(hours=1), top)
    cache = Cache(folder, NoReads(), lambda: T0 + dt.timedelta(hours=1), listed_mounts=LOCAL)
    try:
        assert cache.known(reference.ItemRef("o/r", 1)) is None
    finally:
        cache.close()


@pytest.mark.parametrize("no_cache", [False, True])
def test_the_triage_read_goes_on_past_an_issue_whose_facts_are_refused(tmp_path: Path, no_cache: bool) -> None:
    """The refused issue reads its gate by its text and gets no cache row; the other issue reads
    its facts as before, and the read exits as it would without the refused one"""
    nodes = [REFUSED, {**NODES["asked"], "number": 2}]
    top = checkout(tmp_path / "clone")
    flags = ("--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy")
    proc = run_in_checkout(top, nodes, *flags, *(("--no-cache",) if no_cache else ()))
    assert proc.returncode in (0, 1), proc.stderr
    assert "Traceback" not in proc.stderr
    printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
    assert printed == {
        1: ("UNTRUSTED", f"opened by @{REFUSED_LOGIN} (none)"),
        2: ("NEEDS_DECISION", "waits on a reply"),
    }, proc.stderr
    folder = state_folder(top)
    assert folder is not None
    cache = Cache(folder, NoReads(), lambda: T0, listed_mounts=LOCAL)
    try:
        rows = {n: cache.known(reference.ItemRef("o/r", n)) for n in printed}
    finally:
        cache.close()
    assert rows[1] is None
    assert (rows[2] is None) is no_cache


def test_an_issue_whose_facts_are_refused_is_held_unread(tmp_path: Path) -> None:
    """#3045: an answered issue whose facts the model refuses, its author's login being none
    model.LOGIN takes, fails closed: its texts can't be read, so it reads UNREAD, naming the
    refusal, not DECIDED, the gate its text gives, which the agent would act on"""
    node = {**NODES["answered"], "number": 3, "author": author(REFUSED_LOGIN), "authorAssociation": "MEMBER"}
    assert triage_text.gated(node, BOT, True) == ("DECIDED", "answered by @bob")
    assert triage_facts.readable_facts(node, REPO) is None
    top = checkout(tmp_path / "clone")
    proc = run_in_checkout(top, [node], "--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy")
    assert proc.returncode in (0, 1), proc.stderr
    printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
    assert printed == {3: (state.UNREAD, item_rules.REFUSED_UNREAD)}, proc.stderr


@pytest.mark.parametrize(
    "refused",
    [
        said("+1", REFUSED_LOGIN, "MEMBER", 1),  # a login model.LOGIN refuses
        said("+1", "eve", "SOMETHING_NEW", 1),  # an association GitHub doesn't give
        said(f"waits-on #2\n\n{AGENT}", "bob", "NO_SUCH", 1),  # a hold by an author the model refuses
    ],
)
def test_a_comment_whose_author_is_refused_holds_its_issue_unread(tmp_path: Path, refused: dict[str, Any]) -> None:
    """#3092: a comment whose author the model refuses fails closed for its issue alone: the
    triage read goes on, that issue reads UNREAD naming the refusal, and the other issue reads as
    it would without it"""
    bad = issue(said("Looks right"), refused, number=1)
    with pytest.raises(ShipmillError):
        item_text.author_of(refused)
    assert triage_facts.readable_facts(bad, REPO) is None
    nodes = [bad, {**NODES["asked"], "number": 2}]
    top = checkout(tmp_path / "clone")
    for cache in ((), ("--no-cache",)):
        proc = run_in_checkout(top, nodes, "--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy", *cache)
        assert proc.returncode in (0, 1), proc.stderr
        assert "Traceback" not in proc.stderr, proc.stderr
        lines = map(json.loads, proc.stdout.splitlines())
        printed = {line["number"]: (line["state"], line["note"]) for line in lines}
        assert printed == {
            1: (state.UNREAD, item_rules.REFUSED_UNREAD),
            2: ("NEEDS_DECISION", "waits on a reply"),
        }, proc.stderr


@pytest.mark.parametrize("association", ["MEMBER", "OWNER", "COLLABORATOR"])
@pytest.mark.parametrize("body", ["", f"Plan\n\n{AGENT}"])
def test_an_issue_whose_author_is_refused_past_the_gate_holds_it_unread(
    tmp_path: Path, association: str, body: str
) -> None:
    """#3092: an issue whose own author's login the model refuses, by a trusted association, so
    the gate lets it past, fails closed for that issue alone: its body's readers (has_check
    through own_body, node_reading) read on, it reads UNREAD naming the refusal, and the other
    issue reads as it would without it"""
    bad = issue(said("Looks right"), by=author(REFUSED_LOGIN), association=association, body=body, number=1)
    with pytest.raises(ShipmillError):
        item_text.author_of(bad)
    assert triage_facts.readable_facts(bad, REPO) is None
    nodes = [bad, {**NODES["asked"], "number": 2}]
    top = checkout(tmp_path / "clone")
    for cache in ((), ("--no-cache",)):
        proc = run_in_checkout(top, nodes, "--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy", *cache)
        assert proc.returncode in (0, 1), proc.stderr
        assert "Traceback" not in proc.stderr, proc.stderr
        printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
        assert printed == {
            1: (state.UNREAD, item_rules.REFUSED_UNREAD),
            2: ("NEEDS_DECISION", "waits on a reply"),
        }, proc.stderr


@pytest.mark.parametrize("body", ["", f"Plan\n\n{AGENT}"])
def test_an_issue_whose_association_is_refused_without_trusted_only_holds_it_unread(tmp_path: Path, body: str) -> None:
    """#3092: an issue whose own author association GitHub doesn't give, read without
    --trusted-only, so no gate stops it, fails closed for that issue alone as a refused login
    does: it reads UNREAD naming the refusal, and the other issue reads as before"""
    bad = issue(said("Looks right"), by=author("bob"), association="WEIRD", body=body, number=1)
    with pytest.raises(ShipmillError):
        item_text.author_of(bad)
    nodes = [bad, {**NODES["asked"], "number": 2}]
    top = checkout(tmp_path / "clone")
    for cache in ((), ("--no-cache",)):
        proc = run_in_checkout(top, nodes, "--bot-login", BOT, "--role", "maintainer=amy", *cache)
        assert proc.returncode in (0, 1), proc.stderr
        assert "Traceback" not in proc.stderr, proc.stderr
        printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
        assert printed == {
            1: (state.UNREAD, item_rules.REFUSED_UNREAD),
            2: ("NEEDS_DECISION", "waits on a reply"),
        }, proc.stderr


def test_a_refused_comment_answers_no_question(tmp_path: Path) -> None:
    """#3092: a reply whose author the model refuses is no answer: the question stays the
    maintainer's to answer (NEEDS_DECISION, a person's hold, which prose_held keeps), never
    DECIDED, which the agent would act on"""
    node = issue(asked(), said("--x", "bob", "NO_SUCH", 1), labels=("needs-decision",), number=1)
    assert triage_facts.readable_facts(node, REPO) is None
    top = checkout(tmp_path / "clone")
    proc = run_in_checkout(top, [node], "--bot-login", BOT, "--trusted-only", "--role", "maintainer=amy")
    assert proc.returncode in (0, 1), proc.stderr
    assert "Traceback" not in proc.stderr, proc.stderr
    printed = {line["number"]: (line["state"], line["note"]) for line in map(json.loads, proc.stdout.splitlines())}
    assert printed == {1: ("NEEDS_DECISION", "waits on a reply")}, proc.stderr


@pytest.mark.parametrize(
    ("found", "window", "held"),
    [
        (("NEW", "untriaged"), None, (state.UNREAD, item_rules.REFUSED_UNREAD)),
        (("TRIAGED", "implement"), None, (state.UNREAD, item_rules.REFUSED_UNREAD)),
        (("NEEDS_DECISION", "waits on a reply"), None, ("NEEDS_DECISION", "waits on a reply")),
        (("BLOCKED", "veto window until 12:00"), "veto window", ("BLOCKED", "veto window until 12:00")),
    ],
)
def test_prose_held_holds_an_issue_whose_facts_are_refused(
    found: tuple[str, str], window: str | None, held: tuple[str, str]
) -> None:
    """#3045: with its facts refused, the agent's or nobody's state reads UNREAD; a person's hold
    and a build issue's veto window stay, as they rank above it"""
    assert item_rules.prose_held(found, None, BOT, window) == held
