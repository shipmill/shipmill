"""Spec 107: `shipmill decision answer`, `goal-plan answer`, `project`, and `opportunity accept`
write the maintainer's relayed answer in the form its reader counts"""

import datetime as dt
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import answer, item_rules, question_family
from shipmill.agent_marker import marked
from shipmill.answer import Comment, Item, Kind, Request
from shipmill.app_gh import LabelEdit
from shipmill.cli import main
from shipmill.decision_label import removing_refusal
from shipmill.domain.items import item_text
from shipmill.domain.measures import thread_answers
from shipmill.errors import ReleaseError
from shipmill.item_marks import HOME
from shipmill.model import Commented, CommentRef, Labelled, Labels
from shipmill.model import Kind as ItemKind

from . import questions, threads
from . import writes as wt
from .conftest import guarded_home
from .test_app import FakeSigner
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_plans import POSTED as PLAN

BOT = "shipmill-demo[bot]"
MAINTAINERS = frozenset({"amy"})
QUESTION = questions.question(
    "which way?", ("Take every recommendation: it lands", "Keep it open: nothing lands"), to="amy"
)


def at(minute: int) -> str:
    return f"2026-11-20T10:{minute:02d}:00Z"


def item(
    labels: Sequence[str] = (),
    comments: Sequence[Comment] = (),
    body: str = "",
    open_: bool = True,
    number: int = 7,
    author: str = BOT,
) -> Item:
    """An item the App opened (#3067: a plan's pair counts in its own body alone), or author's"""
    return Item(
        number,
        ItemKind.ISSUE,
        open_,
        Labels.of(labels),
        body,
        at(0),
        tuple(comments),
        author=author,
        association="NONE",
    )


def asked(body: str = QUESTION) -> Comment:
    return Comment(BOT, "NONE", marked(body), at(1))


def read_reply(reply: Comment, option: int) -> tuple[Comment, Comment]:
    """reply, with its databaseId, then the App's readings comment reading it as holding keys
    (spec 160 section 3) taking option: a typed reply answers through its reading alone"""
    body = threads.reading(int(reply.database_id), reply.created_at, repo=HOME, question=CommentRef(1), option=option)
    return reply, Comment(BOT, "NONE", body, at(59), "99")


def request(kind: Kind, answer_: str | None, **flags: str) -> Request:
    return Request(kind, 7, answer_, "amy", **flags)  # type: ignore[arg-type]


def decision(option: str | None, **flags: str) -> Request:
    return request(Kind.QUESTION, option, **flags)


def goal_plan(verb: str, **flags: str) -> Request:
    return request(Kind.PLAN, verb, **flags)


def project(verb: str, **flags: str) -> Request:
    return request(Kind.PROJECT, verb, **flags)


def opportunity(goal: str | None) -> Request:
    return request(Kind.OPPORTUNITY, "accept", **({} if goal is None else {"goal": goal}))


def compose(found: Item, req: Request, goals: frozenset[str] = frozenset({"G-1"})) -> answer.Composed:
    return answer.compose(found, req, BOT, MAINTAINERS, lambda: goals)


def posted(found: Item, body: str) -> Item:
    return Item(
        found.number,
        found.kind,
        found.open,
        found.labels,
        found.body,
        found.created_at,
        (*found.comments, Comment(BOT, "NONE", marked(body), at(30))),
    )


@dataclass
class FakeHub:
    found: Item
    login: str = BOT
    written: list[tuple[str, str]] = field(default_factory=list)
    repo: str = "o/r"

    def viewer(self) -> str:
        return self.login

    def item(self, number: int) -> Item:
        assert number == self.found.number
        return self.found

    def comment(self, found: Item, body: str) -> Commented:
        self.written.append(("comment", body))
        return wt.posted(f"https://github.com/o/r/issues/{found.number}#issuecomment-1", body)

    def unlabel(self, found: Item) -> Labelled:
        self.written.append(("unlabel", answer.DECISION_LABEL))
        return wt.labelled("o/r", found.number, remove=answer.DECISION_LABEL)


def line_of(body: str) -> str | None:
    """The answer line the relay marker that opens body gives (spec 160 section 2)"""
    found = question_family.relay(marked(body), question_family.REPO)
    assert found is not None
    return found.line


def run(hub: FakeHub, req: Request) -> list[str]:
    said: list[str] = []
    assert answer.run(req, hub, MAINTAINERS, lambda: frozenset({"G-1"}), said.append).dry_run is req.dry_run
    return said


# proves: S-107-1
def test_s107_1_an_option_posts_the_relay_takes_the_label_off_and_prints_the_url() -> None:
    hub = FakeHub(item(["needs-decision"], [asked()]))
    said = run(hub, decision("2"))
    [(_, body), unlabel] = hub.written
    assert body.splitlines() == [
        "Decision by `@amy`: option 2.",
        "<!-- shipmill:relay by=amy option=2 -->",
        "",
        "Relayed by Claude Code.",
        "Option 2. Keep it open",
    ]
    assert unlabel == ("unlabel", "needs-decision")
    assert said == ["https://github.com/o/r/issues/7#issuecomment-1"]


@pytest.mark.parametrize(
    ("given", "line"),
    [(decision("1"), "1"), (decision(None, own="only h2"), "own")],
)
@pytest.mark.parametrize("note", [None, "checked in the session"])
def test_s107_2_the_relay_is_counted_by_every_reader(given: Request, line: str, note: str | None) -> None:
    found = item(["needs-decision"], [asked()])
    req = Request(Kind.QUESTION, 7, given.answer, "amy", own=given.own, note=note)
    body = compose(found, req).body
    assert line_of(body) == line
    assert ("Their own answer: only h2" in body.splitlines()) is (given.own is not None)
    assert (f"Note: {note}" in body.splitlines()) is (note is not None)
    comments = posted(found, body).triage_comments(BOT)
    relay = item_rules.relayed(comments, BOT)
    assert relay is not None
    index, who = relay
    assert (index, who) == (1, "amy") and item_rules.relay_refused(comments, BOT, index) is None
    reply = thread_answers.relayed_answer({"author": {"login": BOT}, "body": marked(body)}, frozenset({BOT}), {"amy"})
    assert reply == ("" if given.own else line)  # pr_gate.py reads an option, and own=yes takes none
    # shipmill gh's label rule lets needs-decision come off after it (#1312)
    assert removing_refusal(comments, BOT, LabelEdit("gh issue edit", None, 7, False, True), "o/r") is None


@pytest.mark.parametrize(
    ("found", "req", "said"),
    [
        (item(["needs-decision"], [asked()]), decision("3"), "lists no option 3"),
        (item(["needs-decision"]), decision("1"), "no open needs-decision question"),
        (
            item(["needs-decision"], [asked(), *read_reply(Comment("amy", "OWNER", "2", at(2), "12"), option=2)]),
            decision("1"),
            "no open",
        ),
        (item(["needs-decision"], [asked()]), decision(None, own="  "), "--own is empty"),
        (item(["needs-decision"], [asked()]), decision(None, own="a\nb"), "several lines"),
        (item(["goal-plan"], body=PLAN), goal_plan("decline", reason="a\nb"), "several lines"),
        (item(["needs-decision"], [asked()]), Request(Kind.QUESTION, 7, "1", "amy", note="x\ny"), "several lines"),
    ],
)
def test_s107_3_an_answer_no_question_counts_is_refused(found: Item, req: Request, said: str) -> None:
    hub = FakeHub(found)
    with pytest.raises(ReleaseError, match=said):
        answer.run(req, hub, MAINTAINERS, lambda: frozenset(), print)
    assert hub.written == []


GOAL_PLAN_HINT = " goal-plan answer 7 accept|decline|hold|send-back --by amy`"


@pytest.mark.parametrize(
    ("found", "hint"),
    [
        (item(["goal-plan"], body=PLAN), True),  # #1850: the refusal names the command that answers a plan
        (item(["goal-plan", "needs-decision"], body=PLAN), True),
        (item(["needs-decision"]), False),
        (item(["project"]), False),
        (item(["opportunity", "planned"]), False),
    ],
)
def test_s107_3_decision_answer_with_no_question_names_goal_plan_answer_on_a_plan(found: Item, hint: bool) -> None:
    hub = FakeHub(found)
    with pytest.raises(ReleaseError) as refused:
        answer.run(decision(None, own="accept"), hub, MAINTAINERS, lambda: frozenset(), print)
    said = str(refused.value)
    assert said.startswith("#7 carries no open needs-decision question, so `decision answer` answers nothing")
    assert (GOAL_PLAN_HINT in said) is hint
    assert said.endswith(GOAL_PLAN_HINT if hint else "answers nothing")
    assert hub.written == []


# #3054: a question as 0.336.0, released before spec 160's writers, still posts it: bare marker
# lines and an agent marker with no visible line above it, a legacy text (D-199, D-204)
LEGACY_QUESTION = (
    "<!-- shipmill:needs-decision -->\n<!-- shipmill:zone rule-departure -->\n"
    "@amy Decision needed: which way?\nCI on 08c0e5c: 4 checks green\n"
    "<!-- shipmill:head 08c0e5c56a3f7d86b50b5ced41c26fc15593ad82 -->\n\n"
    "1. Take it (recommended)\n2. Leave it\n\n<!-- shipmill:agent -->"
)


def test_s107_3_a_legacy_question_is_named_and_asked_again_not_noted() -> None:
    found = item(["needs-decision"], [Comment(BOT, "NONE", LEGACY_QUESTION, at(1), "7808992364")])
    assert answer.open_question(found, BOT) is None  # D-199: read as nothing, never parsed
    assert [c.database_id for c in answer.legacy_texts(found, BOT)] == ["7808992364"]
    hub = FakeHub(found)
    with pytest.raises(ReleaseError) as refused:
        answer.run(decision(None, own="x"), hub, MAINTAINERS, lambda: frozenset(), print)
    said = str(refused.value)
    assert "comment 7808992364 of shipmill's own is a legacy text" in said
    assert "ask it again through this release" in said
    assert "decision note" not in said and refused.value.fix is not None
    assert " decision ask 7 --to amy " in refused.value.fix
    assert hub.written == []


def test_s107_3_a_persons_or_a_grammar_text_is_no_legacy_text() -> None:
    by_amy = Comment("amy", "OWNER", LEGACY_QUESTION, at(1), "5")
    assert answer.legacy_texts(item(["needs-decision"], [by_amy, asked()]), BOT) == []


def plan_read(body: str) -> tuple[object, ...]:
    """How intake_state.py reads the plan after the comment: its answer's kind and what it holds"""
    intake = answer._intake()
    node = posted(item(["goal-plan"], body=PLAN), body).node()
    found = intake.plan_answer(node, BOT, answer.MARKER, MAINTAINERS)
    first = item_text.first_line(found.body)
    if found.kind == "accept":
        return ("accept", intake.accept_of(found, ("W-1", "W-2", "W-3", "W-4")).kept)
    if found.kind == "hold":
        return ("hold", intake.read_hold(found).until)
    if found.kind == "decline":
        return ("decline", found.reason)
    return (found.kind, first)


@pytest.mark.parametrize(
    ("req", "line", "read"),
    [
        (goal_plan("accept"), "accept", ("accept", ("W-1", "W-2", "W-3", "W-4"))),
        (goal_plan("accept", only="W-1,W-3"), "accept W-1, W-3", ("accept", ("W-1", "W-3"))),
        (goal_plan("accept", excepted="W-2"), "accept except W-2", ("accept", ("W-1", "W-3", "W-4"))),
        (goal_plan("decline", reason="not this quarter"), "decline: not this quarter", ("decline", "not this quarter")),
        (goal_plan("hold", until="2026-12-15"), "hold until 2026-12-15", ("hold", "2026-12-15")),
        (goal_plan("hold", until="#12"), "hold until #12", ("hold", "#12")),
        (goal_plan("hold", until="release"), "hold until release", ("hold", "release")),
        (goal_plan("send-back", reason="split W-1 in two"), "split W-1 in two", ("edit", "split W-1 in two")),
        # F-2 (#2960): a send-back is answer=edit, whatever word its reason starts with
        (goal_plan("send-back", reason="accept it all"), "accept it all", ("edit", "accept it all")),
        (goal_plan("send-back", reason="Hold until May"), "Hold until May", ("edit", "Hold until May")),
        (goal_plan("send-back", reason="ACCEPT."), "ACCEPT.", ("edit", "ACCEPT.")),
    ],
)
def test_s107_4_a_plans_answers_read_as_intake_reads_them(req: Request, line: str, read: tuple[object, ...]) -> None:
    body = compose(item(["goal-plan"], body=PLAN), req).body
    assert line_of(body) == line
    assert plan_read(body) == read


def test_2960_a_decided_or_withdrawn_comment_by_the_host_is_no_plan_answer() -> None:
    # without the App, shipmill writes as the host's OWNER account; its decided comment and its
    # withdrawn question open with their visible lines (spec 160) and are still no answer
    from shipmill import asking
    from shipmill.decision_label import WITHDRAWN

    intake = answer._intake()
    until = dt.datetime(2026, 11, 21, tzinfo=dt.UTC)
    for body in (
        asking.decided_body("scope", until, None, "kept", "why", "other"),
        f"{WITHDRAWN}\nThe ask moved.",
    ):
        node = item(["goal-plan"], body=PLAN, comments=[Comment("amy", "OWNER", marked(body), at(2))]).node()
        assert intake.plan_answer(node, None, answer.MARKER, MAINTAINERS) is None


def test_s107_4_a_held_plan_reads_held_with_its_wake_condition_in_status_item() -> None:
    body = compose(item(["goal-plan"], body=PLAN), goal_plan("hold", until="2026-12-15")).body
    intake = answer._intake()
    node = posted(item(["goal-plan"], body=PLAN), body).node()
    found = intake.plan_answer(node, BOT, answer.MARKER, MAINTAINERS)
    hold = intake.read_hold(found)
    assert hold is not None and hold.date == dt.date(2026, 12, 15)
    # intake's PLAN_HELD row, the one `shipmill status --item` names (spec 098): held, until its condition
    state, note, held = intake.held_row(node, found, BOT, lambda _: intake.HoldMet(None))
    assert (state, note, held) == ("PLAN_HELD", "until 2026-12-15", ("2026-12-15", None))


@pytest.mark.parametrize(
    ("found", "req", "said"),
    [
        (item(["goal-plan"], body=PLAN), goal_plan("accept", only="W-9"), "W-9 is not in the plan"),
        (item(["goal-plan"], body=PLAN), goal_plan("accept", only="W-1,W-1"), "named twice"),
        (item(["goal-plan"], body=PLAN), goal_plan("accept", excepted="W-1,W-2,W-3,W-4"), "drops every item"),
        (item(["goal-plan"], body=PLAN), goal_plan("hold"), "needs --until"),
        (item(["goal-plan"], body=PLAN), goal_plan("hold", until="next week"), "not one wake condition"),
        (item(["goal-plan"], body=PLAN), goal_plan("decline"), "needs --reason"),
        (item(["goal-plan"], body=PLAN), goal_plan("send-back"), "needs --reason"),
        (item(["goal-plan"], body=PLAN, open_=False), goal_plan("accept"), "is closed"),
    ],
)
def test_s107_5_a_plan_answer_its_reader_wouldnt_count_is_refused(found: Item, req: Request, said: str) -> None:
    hub = FakeHub(found)
    with pytest.raises(ReleaseError, match=said):
        answer.run(req, hub, MAINTAINERS, lambda: frozenset(), print)
    assert hub.written == []


@pytest.mark.parametrize(
    ("req", "line"),
    [
        (project("continue"), "continue"),
        (project("hold"), "hold"),
        (project("stop", reason="merged elsewhere"), "stop: merged elsewhere"),
    ],
)
def test_s107_6_a_projects_answers_and_its_stop(req: Request, line: str) -> None:
    head = item(["project"])
    body = compose(head, req).body
    assert line_of(body) == line
    intake = answer._intake()
    reason = intake.stop_reason(posted(head, body).node(), BOT, answer.MARKER, MAINTAINERS)
    assert reason == ("merged elsewhere" if line.startswith("stop:") else None)


def test_s107_6_a_project_answer_on_its_idle_question_takes_the_label_off() -> None:
    idle = questions.question("idle", ("continue", "hold", "stop"), to="amy")
    head = item(["project", "needs-decision"], [asked(idle)])
    composed = compose(head, project("stop", reason="done"))
    assert composed.unlabel and line_of(composed.body) == "stop: done"


@pytest.mark.parametrize(
    ("found", "req", "said"),
    [
        (item(["project"]), project("stop"), "needs --reason"),
        (item(["project"], open_=False), project("continue"), "is closed"),
    ],
)
def test_s107_6_a_stop_without_a_reason_and_a_closed_head_are_refused(found: Item, req: Request, said: str) -> None:
    with pytest.raises(ReleaseError, match=said):
        compose(found, req)


@pytest.mark.parametrize(
    ("goal", "line", "read"),
    [("G-1", "accept G-1", "G-1"), ("g-1", "accept G-1", "G-1"), ("new", "accept new goal", "new goal")],
)
def test_s107_7_an_accepted_opportunitys_goal(goal: str, line: str, read: str) -> None:
    found = item(["opportunity", "planned"])
    body = compose(found, opportunity(goal)).body
    assert line_of(body) == line
    intake = answer._intake()
    assert intake.accept_goal(posted(found, body).node(), answer.MARKER, BOT, MAINTAINERS) == read


@pytest.mark.parametrize(
    ("found", "req", "said"),
    [
        (item(["opportunity"]), opportunity("G-1"), "the `planned` label is the maintainer's accept"),
        (item(["opportunity", "planned"]), opportunity("G-2"), "G-2 is no open goal"),
        (item(["opportunity", "planned"]), opportunity(None), "needs the goal it serves"),
    ],
)
def test_s107_7_an_opportunity_its_reader_wouldnt_count_is_refused(found: Item, req: Request, said: str) -> None:
    with pytest.raises(ReleaseError, match=said):
        compose(found, req)  # only G-1 is an open goal of kind goal


@pytest.mark.parametrize(
    ("found", "req", "said"),
    [
        (item(["goal-plan"], body=PLAN), Request(Kind.PLAN, 7, "accept", "bob"), "--by bob is not the maintainer"),
        (item(["goal-plan"], body=PLAN), goal_plan("stop", reason="x"), "`stop` doesn't answer a goal-plan"),
        (item(["project"]), goal_plan("accept"), "isn't labelled `goal-plan`"),
        (item(), project("stop", reason="x"), "isn't labelled `project`"),
        (item(["opportunity", "planned"]), decision(None, own="x"), "no open needs-decision question"),
        (item(["project"]), request(Kind.PROJECT, "continue", own="x"), "--own answers a needs-decision question"),
        (item(["goal-plan"], body=PLAN), goal_plan("accept", until="release"), "takes no --until"),
        (item(["needs-decision"], [asked()]), decision("1", reason="x"), "takes no --reason"),
    ],
)
def test_s107_8_a_wrong_maintainer_kind_or_flag_is_refused(found: Item, req: Request, said: str) -> None:
    hub = FakeHub(found)
    with pytest.raises(ReleaseError, match=said):
        answer.run(req, hub, MAINTAINERS, lambda: frozenset(), print)
    assert hub.written == []


@dataclass
class FakeGh:
    """gh as `shipmill gh` runs it, its output captured: the viewer, an open plan #7, its
    comments, then the comment's URL"""

    calls: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        if args[:2] == ["api", "graphql"]:
            return 0, f"{BOT}\n"
        if args[:2] == ["api", "--paginate"]:
            return 0, ""
        if wt.step(args) == wt.COMMENT:  # spec 158 section 11: the relay's create, answered as GitHub does
            return 0, wt.comment_answer("o/r", 7, wt.body_of(args), BOT)
        if args[0] == "api":
            issue = {
                "state": "open",
                "labels": [{"name": "goal-plan"}],
                "body": PLAN,
                "created_at": at(0),
                "user": {"login": BOT},
                "author_association": "NONE",
            }
            return 0, json.dumps(issue)
        return 0, "https://github.com/o/r/issues/7#issuecomment-1\n"


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


def cli(root: Path, host: Host, gh: FakeGh, *args: str) -> int:
    return main(
        ["--repo", str(root), "goal-plan", "answer", "7", "accept", "--by", "amy", *args],
        api=MintApi(expires_from=dt.datetime.now(dt.UTC)),
        signer=FakeSigner(),
        environ=host.env(),
        home=host.home,
        gh_capture=gh,
        login=lambda: "amy",
    )


def test_s107_9_without_the_apps_key_it_exits_2_and_writes_nothing(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, WITH_APP)
    gh = FakeGh()
    with pytest.raises(ReleaseError, match="no App private key at"):
        cli(root, host, gh)
    assert gh.calls == []


def test_s107_9_with_identity_none_it_exits_2_with_the_owners_choice(tmp_path: Path, host: Host) -> None:
    root = checkout(tmp_path, '[agents]\nprompt = "/t"\nidentity = "none"\n')
    gh = FakeGh()
    with pytest.raises(ReleaseError, match="owner chose that agents don.t write to GitHub here"):
        cli(root, host, gh)
    assert not any(call[0] in ("issue", "pr") for call in gh.calls)  # reads only, never a write


# proves: S-107-10
def test_s107_10_dry_run_prints_the_comment_and_the_label_step_and_writes_nothing() -> None:
    hub = FakeHub(item(["needs-decision"], [asked()]))
    said = run(hub, Request(Kind.QUESTION, 7, "1", "amy", note="seen", dry_run=True))
    assert said == [
        "Decision by `@amy`: option 1.\n<!-- shipmill:relay by=amy option=1 -->\n\n"
        "Relayed by Claude Code.\nOption 1. Take every recommendation\nNote: seen",
        "needs-decision: comes off",
    ]
    assert hub.written == []


# proves: S-107-11
@pytest.mark.parametrize(
    "doc",
    [
        "skills/github-issue-triage/references/needs-decision.md",
        "skills/product-intake/references/plan.md",
        "skills/product-intake/SKILL.md",
        "docs/flow.md",
    ],
)
def test_s107_11_the_protocols_name_the_command(doc: str) -> None:
    root = Path(__file__).resolve().parents[1]
    assert re.search(r"shipmill(?:==[0-9.]+)? (?:decision|goal-plan) answer", (root / doc).read_text(encoding="utf-8"))


def test_s107_6_a_stale_needs_decision_label_with_no_open_question_doesnt_block_the_answer() -> None:
    head = item(["project", "needs-decision"])
    hub = FakeHub(head)
    run(hub, project("hold"))
    assert [kind for kind, _ in hub.written] == ["comment"]  # the label stays: no question to answer
