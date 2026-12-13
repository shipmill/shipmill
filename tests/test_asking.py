"""Spec 150: `shipmill decision ask` posts one needs-decision question and adds the label, in
spec 143's shape, composing the question so every reader of the open question reads it as
before; and the free-text checks the spec's operations share. No test reaches the network: the
operation runs on FakeHub, and the CLI on a gh stand-in (Gh) that answers the reads and records
the writes, applied so the next read sees them"""

import io
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill import asking, operations
from shipmill.agent_marker import BODY_LIMIT, MARKER
from shipmill.answer import Comment, Item, open_asked, option_line
from shipmill.asking import AskRequest, CheckRun, Head
from shipmill.cli import main
from shipmill.decision_label import _triage
from shipmill.errors import ReleaseError
from shipmill.leaks import PRIVATE_FILE
from shipmill.operations import Code, Refusal, Refused, Written
from shipmill.pr_plan import _gate

from .conftest import guarded_home
from .test_app import BOT, REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable

SHA = "0123456789abcdef0123456789abcdef01234567"
OTHER_SHA = "fedcba9876543210fedcba9876543210fedcba98"
URL = f"https://github.com/{REPO}/issues/7#issuecomment-901"


def at(minute: int) -> str:
    return f"2026-12-01T10:{minute:02d}:00Z"


def issue(comments: Sequence[Comment] = (), pull: bool = False, labels: Sequence[str] = ()) -> Item:
    return Item(7, pull, True, frozenset(labels), "", at(0), tuple(comments))


def green(*names: str) -> tuple[CheckRun, ...]:
    return tuple(CheckRun(name, True, True) for name in names)


@dataclass
class FakeHub:
    found: Item | None = None
    pulled: Head | None = None
    with_agents: bool = True
    login: str = BOT
    leaks: list[Refusal] = field(default_factory=list)
    label_fails: bool = False
    written: list[tuple[str, str]] = field(default_factory=list)

    @property
    def repo(self) -> str:
        return REPO

    def agents(self) -> bool:
        return self.with_agents

    def viewer(self) -> str:
        return self.login

    def item(self, number: int) -> Item:
        assert self.found is not None and number == self.found.number
        return self.found

    def head(self, number: int) -> Head:
        assert self.pulled is not None
        return self.pulled

    def vet(self, number: int | None, pull: bool, body: str, title: str | None) -> list[Refusal]:
        return list(self.leaks)

    def comment(self, item: Item, body: str) -> str:
        self.written.append(("comment", body))
        return URL

    def label(self, item: Item) -> None:
        if self.label_fails:
            raise ReleaseError("gh issue edit exited 1")
        self.written.append(("label", "needs-decision"))

    def create(self, title: str, body: str) -> str:
        self.written.append(("create", body))
        return f"https://github.com/{REPO}/issues/51"


def ask(**given: object) -> AskRequest:
    fields: dict[str, object] = {
        "number": 7,
        "to": "amy",
        "question": "Which way should the release go?",
        "options": ("Ship it: it lands", "Hold it: nothing lands"),
        "zone": "scope",
    }
    fields.update(given)
    return AskRequest(**fields)  # type: ignore[arg-type]


def run(hub: FakeHub, request: AskRequest) -> tuple[operations.Done, list[str]]:
    out: list[str] = []
    return asking.run(request, hub, out.append), out


def codes(exc: pytest.ExceptionInfo[Refused]) -> list[str]:
    return [r.code.value for r in exc.value.refusals]


# -- S-150-1: a question on an issue --------------------------------------------------------------


def test_s150_1_on_an_issue_it_posts_the_question_then_adds_the_label() -> None:
    hub = FakeHub(issue())
    done, out = run(hub, ask())
    assert [kind for kind, _ in hub.written] == ["comment", "label"]
    body = hub.written[0][1]
    assert body.splitlines() == [
        "<!-- shipmill:needs-decision -->",
        "<!-- shipmill:zone scope -->",
        "@amy Decision needed: Which way should the release go?",
        "",
        "1. Ship it (recommended): it lands",
        "2. Hold it: nothing lands",
        "",
        asking.REPLY,
        "",
        MARKER,
    ]
    assert out == [URL]
    assert done.as_dict() == {
        "comment": URL,
        "dry_run": False,
        "label_removed": False,
        "label_added": True,
        "head": None,
    }


def test_s150_1_every_reader_reads_the_composed_question_as_the_open_question() -> None:
    hub = FakeHub(issue())
    run(hub, ask())
    body = hub.written[0][1]
    ts = _triage()
    rt = ts.retro_module()
    assert rt.zone_of(body) == "scope"
    posted = Comment(BOT, "NONE", body, at(5), "901")
    found = issue([posted])
    assert ts.question(found.triage_comments(), BOT) == 0  # triage_state.py's question reader
    assert open_asked(found, BOT) == posted  # decision answer's open question
    assert option_line(body, "1") == "1. Ship it" and option_line(body, "2") == "2. Hold it"
    assert rt.takes_recommended(body, "1") and not rt.takes_recommended(body, "2")


def test_s150_1_the_recommended_option_is_listed_first_and_without_agents_no_zone_line() -> None:
    hub = FakeHub(issue(), with_agents=False)
    run(hub, ask(zone=None, recommended=2, options=("A", "B", "C")))
    lines = hub.written[0][1].splitlines()
    assert lines[:2] == ["<!-- shipmill:needs-decision -->", "@amy Decision needed: Which way should the release go?"]
    assert lines[3:6] == ["1. B (recommended)", "2. A", "3. C"]


def test_s150_1_asked_for_lines_and_details_go_where_needs_decision_md_puts_them() -> None:
    hub = FakeHub(issue())
    run(hub, ask(asked_for=("needs-decision: scope: the new flag",), details="Why: S-150-1 reads it."))
    lines = hub.written[0][1].splitlines()
    assert lines[3] == "Asked for: needs-decision: scope: the new flag"
    assert lines[4:10] == [
        "",
        "1. Ship it (recommended): it lands",
        "2. Hold it: nothing lands",
        "",
        "Why: S-150-1 reads it.",
        "",
    ]
    assert _triage().retro_module().asked_for(hub.written[0][1]) == {"needs-decision: scope: the new flag"}


def test_s150_1_a_dry_run_prints_the_question_and_writes_nothing() -> None:
    hub = FakeHub(issue())
    done, out = run(hub, ask(dry_run=True))
    assert hub.written == []
    assert out[1] == "needs-decision: goes on" and out[0].startswith("<!-- shipmill:needs-decision -->")
    assert (done.comment, done.dry_run, dict(done.extra)["label_added"]) == (None, True, False)


# -- S-150-2: a question on a pull request -------------------------------------------------------


def test_s150_2_on_a_pull_request_it_writes_the_ci_and_head_lines_it_read() -> None:
    hub = FakeHub(issue(pull=True), Head(SHA, green("lint", "test", "build")))
    done, _ = run(hub, ask())
    body = hub.written[0][1]
    lines = body.splitlines()
    assert lines[3:5] == [f"CI on {SHA[:7]}: 3 checks green", f"<!-- shipmill:head {SHA} -->"]
    assert _gate().asked_at(body) == SHA  # pr_gate.py's head reader
    assert _triage().retro_module().head_of(body) == SHA
    assert dict(done.extra)["head"] == SHA


@pytest.mark.parametrize(
    ("checks", "code", "fix"),
    [
        ((CheckRun("lint", True, True), CheckRun("test", False, False)), "CHECKS_PENDING", "pr_gate.py 7 --wait"),
        ((CheckRun("lint", True, True), CheckRun("test", True, False)), "CHECKS_FAILED", "ci-failures.md"),
    ],
    ids=["pending", "failed"],
)
def test_s150_2_an_unfinished_or_failed_check_refuses_before_any_write(
    checks: tuple[CheckRun, ...], code: str, fix: str
) -> None:
    hub = FakeHub(issue(pull=True), Head(SHA, checks))
    with pytest.raises(Refused) as exc:
        run(hub, ask())
    assert codes(exc) == [code]
    assert fix in (exc.value.refusals[0].fix or "") and "test" in exc.value.refusals[0].message
    assert hub.written == []


def test_s150_2_check_runs_reads_the_rollup_as_pr_gate_does() -> None:
    rollup = [
        {"name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS"},
        {"name": "skip", "status": "COMPLETED", "conclusion": "SKIPPED"},
        {"name": "test", "status": "IN_PROGRESS", "conclusion": ""},
        {"name": "e2e", "status": "COMPLETED", "conclusion": "FAILURE"},
        {"context": "ci/legacy", "state": "PENDING"},
        {"context": "ci/ok", "state": "SUCCESS"},
    ]
    assert asking.check_runs(rollup) == (
        CheckRun("lint", True, True),
        CheckRun("skip", True, True),
        CheckRun("test", False, False),
        CheckRun("e2e", True, False),
        CheckRun("ci/legacy", False, False),
        CheckRun("ci/ok", True, True),
    )


# -- S-150-3: the argument rules, the zone, and a repeat ---------------------------------------------


@pytest.mark.parametrize(
    ("given", "with_agents", "code"),
    [
        ({"zone": None}, True, "UNKNOWN_ZONE"),
        ({"zone": "nowhere"}, True, "UNKNOWN_ZONE"),
        ({"options": ("only one",)}, True, "BAD_ARGUMENTS"),
        ({"zone": "scope"}, False, "BAD_ARGUMENTS"),
        ({"recommended": 3}, True, "BAD_ARGUMENTS"),
        ({"details": "Options:\n1. another option"}, True, "BAD_ARGUMENTS"),
        ({"asked_for": ("2. a numbered ask",)}, True, "BAD_ARGUMENTS"),
        ({"question": "two\nlines"}, True, "BAD_ARGUMENTS"),
        ({"options": ("a\nb", "c")}, True, "BAD_ARGUMENTS"),
        ({"question": "  "}, True, "BAD_ARGUMENTS"),
        ({"new": "A title"}, True, "BAD_ARGUMENTS"),
        ({"to": "not a login"}, True, "BAD_ARGUMENTS"),
    ],
    ids=[
        "no-zone",
        "unknown-zone",
        "one-option",
        "zone-without-agents",
        "recommended-past-last",
        "numbered-details",
        "numbered-asked-for",
        "multi-line-question",
        "multi-line-option",
        "empty-question",
        "number-and-new",
        "bad-login",
    ],
)
def test_s150_3_each_rule_refuses_before_any_write(given: dict[str, object], with_agents: bool, code: str) -> None:
    hub = FakeHub(issue(), with_agents=with_agents)
    with pytest.raises(Refused) as exc:
        run(hub, ask(**given))
    assert codes(exc) == [code]
    assert hub.written == []


def test_s150_3_unknown_is_a_zone_and_passes() -> None:
    hub = FakeHub(issue())
    run(hub, ask(zone="unknown"))
    assert hub.written[0][1].splitlines()[1] == "<!-- shipmill:zone unknown -->"


def answered(question: str, reply: str, minute: int = 2) -> list[Comment]:
    return [Comment(BOT, "NONE", question, at(minute), "555"), Comment("amy", "OWNER", reply, at(minute + 1), "556")]


def earlier_question(head: str | None = None) -> str:
    hub = FakeHub(issue(pull=head is not None), Head(head, green("ci")) if head is not None else None)
    run(hub, ask(asked_for=("needs-decision: scope: the flag",)))
    return hub.written[0][1]


def test_s150_3_a_repeat_of_an_answer_that_took_the_recommended_option_refuses_asked_before() -> None:
    question = earlier_question(SHA)
    hub = FakeHub(issue(answered(question, "1"), pull=True), Head(SHA, green("ci")))
    with pytest.raises(Refused) as exc:
        run(hub, ask(asked_for=("needs-decision: scope: the flag",)))
    assert codes(exc) == ["ASKED_BEFORE"]
    refusal = exc.value.refusals[0]
    assert f"https://github.com/{REPO}/pull/7#issuecomment-555" in refusal.message
    assert refusal.fix == "pr_gate.py 7" and refusal.source == "D-182"
    assert hub.written == []


@pytest.mark.parametrize(
    ("reply", "head", "asks"),
    [
        ("2", SHA, ("needs-decision: scope: the flag",)),  # the answer took another option
        ("1", OTHER_SHA, ()),  # at another head, naming no ask
        ("1", SHA, ("needs-decision: scope: another ask",)),  # another ask
    ],
    ids=["other-option", "other-head", "other-ask"],
)
def test_s150_3_a_question_the_earlier_answer_doesnt_cover_posts(reply: str, head: str, asks: tuple[str, ...]) -> None:
    question = earlier_question(SHA)
    hub = FakeHub(issue(answered(question, reply), pull=True), Head(head, green("ci")))
    run(hub, ask(asked_for=asks))
    assert [kind for kind, _ in hub.written] == ["comment", "label"]


def test_s150_3_every_independent_rule_is_reported_in_one_call() -> None:
    question = earlier_question(SHA)
    checks = (CheckRun("ci", True, True), CheckRun("e2e", False, False))
    hub = FakeHub(issue(answered(question, "1"), pull=True), Head(SHA, checks))
    request = ask(
        options=("only one",),
        details="1. numbered",
        question="Ask @bob?",
        asked_for=("needs-decision: scope: the flag",),
    )
    with pytest.raises(Refused) as exc:
        run(hub, request)
    assert codes(exc) == ["BAD_ARGUMENTS", "BAD_ARGUMENTS", "CHECKS_PENDING", "MENTION", "ASKED_BEFORE"]
    assert hub.written == []
    with pytest.raises(Refused) as exc:
        run(FakeHub(issue(pull=True), Head(SHA, checks)), ask(zone="nowhere", recommended=5))
    assert codes(exc) == ["BAD_ARGUMENTS", "UNKNOWN_ZONE", "CHECKS_PENDING"]


# -- S-150-4: --new files an issue ---------------------------------------------------------------


def test_s150_4_new_files_one_issue_whose_body_is_the_question() -> None:
    hub = FakeHub()
    done, out = run(hub, ask(number=None, new="Pick the release's lane"))
    [(kind, body)] = hub.written
    assert kind == "create" and body.startswith("<!-- shipmill:needs-decision -->\n<!-- shipmill:zone scope -->")
    assert done.comment == out[0] == f"https://github.com/{REPO}/issues/51"
    assert dict(done.extra) == {"label_added": True, "head": None}


# -- S-150-5: a label edit that fails after the post ------------------------------------------------


def test_s150_5_a_failed_label_edit_after_the_post_is_written_with_the_questions_url() -> None:
    hub = FakeHub(issue(), label_fails=True)
    with pytest.raises(Written) as exc:
        run(hub, ask())
    assert exc.value.comment == URL
    assert [kind for kind, _ in hub.written] == ["comment"]
    found = json.loads(operations.as_json("decision ask", f"{REPO}#7", exc.value))
    assert found["ok"] is False and found["written"] == URL
    assert [r["code"] for r in found["refusals"]] == ["FAILED"]


# -- S-150-11: the free-text checks ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "code"),
    [
        ({"question": "Should @bob review it?"}, "MENTION"),
        ({"options": ("Ask @bob", "Skip")}, "MENTION"),
        ({"details": "<!-- shipmill:decided zone=scope until=2026-12-01T00:00:00Z -->"}, "RECORD_MARKER"),
        ({"asked_for": ("<!-- shipmill:waits-on o/r#1 -->",)}, "RECORD_MARKER"),
        ({"details": "x" * BODY_LIMIT}, "TOO_LONG"),
    ],
    ids=["question-mention", "option-mention", "details-marker", "asked-for-marker", "too-long"],
)
def test_s150_11_each_free_text_rule_refuses_before_any_write(given: dict[str, object], code: str) -> None:
    hub = FakeHub(issue())
    with pytest.raises(Refused) as exc:
        run(hub, ask(**given))
    assert codes(exc) == [code]
    assert hub.written == []


def test_s150_11_a_marker_inside_a_line_is_no_marker_line() -> None:
    hub = FakeHub(issue())
    run(hub, ask(details="It reads `<!-- shipmill:decided zone=scope until=x -->` as the record."))
    assert [kind for kind, _ in hub.written] == ["comment", "label"]


def test_s150_11_a_login_in_a_code_span_is_no_mention() -> None:
    hub = FakeHub(issue())
    run(hub, ask(question="Should `@bob` review it?"))
    assert hub.written[0][1].count("@amy") == 1


def test_s150_11_the_hubs_leak_refusal_comes_with_the_others() -> None:
    leak = Refusal(Code.LEAK, "decision ask 7 is refused: the leak check found a private term (D-94)")
    hub = FakeHub(issue(), leaks=[leak])
    with pytest.raises(Refused) as exc:
        run(hub, ask(question="Ask @bob?"))
    assert codes(exc) == ["MENTION", "LEAK"]
    assert hub.written == []


def test_s150_11_text_refusals_name_each_text_once_per_rule() -> None:
    found = asking.text_refusals("x", [("--question", "hi @bob"), ("--option 1", "@eve")], "body")
    assert [r.code for r in found] == [Code.MENTION]
    assert "--question mentions @bob" in found[0].message and "--option 1 mentions @eve" in found[0].message


# -- through the CLI ----------------------------------------------------------------------------------


COMMENTS = f"repos/{REPO}/issues/7/comments"


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


@dataclass
class Gh:
    """Stands in for gh: item 7 (an issue or a pull request at SHA, its checks green), its
    comments (login, association, body, id), and the writes, applied so the next read sees them"""

    pull: bool = False
    comments: list[tuple[str, str, str, int]] = field(default_factory=list)
    label_code: int = 0
    writes: list[list[str]] = field(default_factory=list)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[:2] in (["issue", "comment"], ["pr", "comment"]):
            self.writes.append(args)
            body = args[args.index("--body") + 1]  # shipmill gh passes the file's text, marked
            new = 901 + len(self.comments)
            self.comments.append((BOT, "NONE", body, new))
            return 0, f"https://github.com/{REPO}/issues/7#issuecomment-{new}\n"
        if args[:2] in (["issue", "edit"], ["pr", "edit"]):
            self.writes.append(args)
            return self.label_code, ""
        if args[:2] == ["issue", "create"]:
            self.writes.append(args)
            return 0, f"https://github.com/{REPO}/issues/51\n"
        if args[:2] == ["pr", "view"]:
            rollup = [{"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}]
            return 0, json.dumps({"headRefOid": SHA, "statusCheckRollup": rollup})
        if args[-2:] == ["--jq", ".visibility"]:
            return 0, "public\n"
        if args[:2] == ["api", "graphql"]:
            query = " ".join(args)
            if "viewer" in query:
                return 0, f"{BOT}\n"
            return 0, json.dumps(["PullRequest", SHA] if self.pull else ["Issue", ""])
        if args[:2] == ["api", "--paginate"] and args[2] == COMMENTS:
            jq = args[args.index("--jq") + 1]
            rows = []
            for login, association, body, ident in self.comments:
                if "created_at" in jq:
                    rows.append([login, association, body, at(5), str(ident)])
                elif "html_url" in jq:
                    rows.append([login, association, body, f"https://github.com/{REPO}/issues/7#issuecomment-{ident}"])
                else:
                    rows.append([login, association, body])
            return 0, "".join(json.dumps(r) + "\n" for r in rows)
        if args == ["api", f"repos/{REPO}/issues/7"]:
            data = {"state": "open", "title": "t", "labels": [], "body": "", "created_at": at(0)}
            return 0, json.dumps({**data, **({"pull_request": {}} if self.pull else {})})
        raise AssertionError(f"unexpected gh call: {args}")


def shipmill(root: Path, host: Host, gh: Gh, app: Path, *args: str) -> int:
    return main(
        ["--repo", str(root), "decision", "ask", *args],
        api=MintApi(),
        signer=FakeSigner(),
        environ={**host.env(), "SHIPMILL_APP_KEY": str(app)},
        home=host.home,
        gh_runner=lambda argv, env: gh(argv, env)[0],
        gh_feed=lambda argv, env, fed: gh(argv, env)[0],
        gh_capture=gh,
        stdin=io.StringIO(""),
    )


@pytest.fixture
def as_app(tmp_path: Path) -> tuple[Path, Path]:
    return checkout(tmp_path, WITH_APP), key_file(tmp_path)


ARGS = ("--to", "amy", "--question", "Which way?", "--option", "Ship it", "--option", "Hold it", "--zone", "scope")


def said(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    out = capsys.readouterr()
    assert out.err == ""
    found: dict[str, object] = json.loads(out.out)
    return found


@pytest.mark.parametrize("pull", [False, True], ids=["issue", "pull-request"])
def test_s150_1_through_the_cli_json_prints_one_object_and_the_label_goes_on(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str], pull: bool
) -> None:
    root, key = as_app
    gh = Gh(pull=pull)
    assert shipmill(root, host, gh, key, "7", *ARGS, "--json") == 0
    found = said(capsys)
    assert (found["ok"], found["operation"], found["item"]) == (True, "decision ask", f"{REPO}#7")
    assert found["result"] == {
        "comment": f"https://github.com/{REPO}/issues/7#issuecomment-901",
        "dry_run": False,
        "label_removed": False,
        "label_added": True,
        "head": SHA if pull else None,
    }
    group = "pr" if pull else "issue"
    assert [w[:2] for w in gh.writes] == [[group, "comment"], [group, "edit"]]
    assert gh.writes[1][-2:] == ["--add-label", "needs-decision"]
    body = gh.comments[0][2]
    assert body.startswith("<!-- shipmill:needs-decision -->\n<!-- shipmill:zone scope -->\n@amy Decision needed:")
    assert (f"<!-- shipmill:head {SHA} -->" in body) is pull


def test_s150_4_through_the_cli_new_files_a_labelled_issue(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    gh = Gh()
    assert shipmill(root, host, gh, key, "--new", "Pick a lane", *ARGS, "--json") == 0
    result = said(capsys)["result"]
    assert isinstance(result, dict) and result["comment"] == f"https://github.com/{REPO}/issues/51"
    [create] = gh.writes
    assert create[:2] == ["issue", "create"] and create[create.index("--label") + 1] == "needs-decision"
    body = create[create.index("--body") + 1]
    assert body.startswith("<!-- shipmill:needs-decision -->\n<!-- shipmill:zone scope -->\n@amy Decision needed:")
    assert body.count(MARKER) == 1


def test_s150_5_through_the_cli_a_failed_label_edit_exits_2_naming_the_written_question(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    gh = Gh(label_code=1)
    assert shipmill(root, host, gh, key, "7", *ARGS, "--json") == 2
    found = said(capsys)
    assert found["ok"] is False and found["written"] == f"https://github.com/{REPO}/issues/7#issuecomment-901"
    refusals = found["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["FAILED"]
    assert len([w for w in gh.writes if w[1] == "comment"]) == 1


def test_s150_11_through_the_cli_a_refusal_prints_one_object_nothing_on_stderr_and_exits_2(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    gh = Gh()
    args = ("--to", "amy", "--question", "Ask @bob?", "--option", "a", "--option", "b", "--zone", "nowhere")
    assert shipmill(root, host, gh, key, "7", *args, "--json") == 2
    found = said(capsys)  # stderr stays empty
    refusals = found["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["UNKNOWN_ZONE", "MENTION"]
    assert [r["rule"] for r in refusals] == ["D-130", "D-61"]
    assert gh.writes == []


def test_s150_11_through_the_cli_a_leak_refuses_naming_its_kind_and_never_the_term(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    private = host.home / PRIVATE_FILE
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    gh = Gh()
    args = ("--to", "amy", "--question", "Ship acme rocket now?", "--option", "a", "--option", "b", "--zone", "scope")
    assert shipmill(root, host, gh, key, "7", *args, "--json") == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and len(refusals) == 1
    refusal: dict[str, str] = refusals[0]
    assert refusal["code"] == "LEAK" and refusal["rule"] == "D-94"
    assert "term" in refusal["message"] and not re.search("acme|rocket", refusal["message"], re.IGNORECASE)
    assert gh.writes == []


def test_s150_11_without_json_each_refusal_line_starts_with_its_code(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    gh = Gh()
    with pytest.raises(Refused) as exc:
        shipmill(root, host, gh, key, "7", "--to", "amy", "--question", "q", "--option", "a", "--zone", "scope")
    assert exc.value.lines()[0].startswith("BAD_ARGUMENTS: ")
    assert gh.writes == []


def test_the_new_codes_have_their_rule_sources() -> None:
    assert {code: operations.RULES[code] for code in (Code.UNKNOWN_ZONE, Code.ASKED_BEFORE, Code.RECORD_MARKER)} == {
        Code.UNKNOWN_ZONE: "D-130",
        Code.ASKED_BEFORE: "D-182",
        Code.RECORD_MARKER: "S-150-11",
    }
    assert operations.RULES[Code.CHECKS_PENDING] == operations.RULES[Code.CHECKS_FAILED] == "S-150-2"
