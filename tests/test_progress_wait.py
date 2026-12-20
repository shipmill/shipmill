"""Spec 147: a session's progress (`shipmill progress`) and its waits (`shipmill wait`) as
operations with coded refusals, `chains.py link --json`, and `shipmill gh` refusing a waits-on
marker written by hand. No test reaches the network: GitHub is MintApi, gh an Item that answers
the reads and records the writes, and chains.py a stand-in printing its --json object"""

import io
import json
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

from shipmill import command_marks, operations
from shipmill.agent_marker import BODY_LIMIT, MARKER, PAIR
from shipmill.app_gh import STATUS_MARKER
from shipmill.cli import main
from shipmill.leaks import PRIVATE_FILE
from shipmill.model import ItemRef
from shipmill.operations import Code, Refused

from . import threads
from . import writes as wt
from .conftest import guarded_home
from .test_app import BOT, REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_chains import Forge, link
from .test_chains import ch as ch  # noqa: F401  (the fixture)
from .test_shipmill_link import ROOT
from .test_shipmill_link import checkout as link_checkout

HOST_CONFIG = '[agents]\nprompt = "/t"\nidentity = "host"\n'
UPDATED = re.compile(r"Updated \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC")
COMMENTS = f"repos/{REPO}/issues/5/comments"


@pytest.fixture
def host(tmp_path: Path) -> Host:
    fakes = tmp_path / "fakes"
    fakes.mkdir()
    executable(fakes / "gh", FAKE_GH)
    record = tmp_path / "record"
    record.mkdir()
    return Host(fakes, record, guarded_home(tmp_path / "home"))


@dataclass
class Item:
    """Stands in for gh: item 5's comments (id, author, body), the items it can read (repo
    lowercased and number: open, pull request), each repo's name as GitHub spells it, and the
    writes, applied so the next call reads them. code fails every read; garbled, when set, is
    what a write prints in place of GitHub's JSON answer"""

    comments: list[tuple[int, str, str]] = field(default_factory=list)
    items: dict[tuple[str, int], tuple[bool, bool]] = field(default_factory=dict)
    spelled: dict[str, str] = field(default_factory=lambda: {REPO: REPO})
    code: int = 0
    viewer: str = BOT
    reads: list[list[str]] = field(default_factory=list)
    writes: list[list[str]] = field(default_factory=list)
    garbled: str | None = None

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        if args[0] in ("issue", "pr") or (args[0] == "api" and args[1] != "graphql" and ("-f" in args or "-X" in args)):
            return self._write(args)
        self.reads.append(args)
        if self.code != 0:
            return self.code, ""
        if args[:2] == ["api", "--paginate"] and args[2] == COMMENTS:
            return 0, "".join(json.dumps(list(c)) + "\n" for c in self.comments)
        if args[-2:] == ["--jq", ".visibility"]:
            return 0, "public\n"
        if args[:2] == ["api", "graphql"] and "viewer" in args[3]:
            return 0, f"{self.viewer}\n"
        edited = re.fullmatch(rf"repos/{REPO}/issues/comments/([0-9]+)", args[1]) if len(args) == 2 else None
        if edited is not None:  # an edit's current body (spec 050)
            return 0, json.dumps({"body": next(b for i, _, b in self.comments if i == int(edited.group(1)))})
        found = re.fullmatch(r"repos/([^/]+/[^/]+)/issues/([0-9]+)", args[1]) if len(args) == 2 else None
        if found is not None:
            key = (found.group(1).lower(), int(found.group(2)))
            if key not in self.items:
                return 1, ""
            open_, pull = self.items[key]
            return 0, json.dumps({"state": "open" if open_ else "closed", **({"pull_request": {}} if pull else {})})
        found = re.fullmatch(r"repos/([^/]+/[^/]+)", args[1]) if len(args) == 2 else None
        if found is not None:
            return 0, json.dumps({"full_name": self.spelled[found.group(1).lower()]})
        raise AssertionError(f"unexpected gh read: {args}")

    def _write(self, args: list[str]) -> tuple[int, str]:
        self.writes.append(args)
        if args[0] != "api":
            return 0, f"https://github.com/{REPO}/issues/5#issuecomment-{900 + len(self.writes)}\n"
        body = next(a.partition("=")[2] for a in args if a.startswith("body="))
        if self.garbled is not None:
            return 0, self.garbled
        if args[:2] == ["api", COMMENTS]:
            new = 1000 + len(self.comments)
            self.comments.append((new, BOT, body))
            return 0, wt.comment_answer(REPO, 5, body, BOT, new)
        edited = int(args[3].rpartition("/")[2])
        self.comments = [(i, a, body if i == edited else b) for i, a, b in self.comments]
        return 0, wt.edited_answer(REPO, 5, body, edited)

    def bodies(self) -> list[str]:
        """The body of each comment written with gh issue|pr comment or created through gh api
        (spec 158 section 11)"""
        return [
            w[w.index("--body") + 1] if w[0] in ("issue", "pr") else wt.body_of(w)
            for w in self.writes
            if w[0] in ("issue", "pr") or w[:2] == ["api", COMMENTS]
        ]


class Chains:
    """chains.py's stand-in: each call's argv, and the --json objects it prints, in turn"""

    def __init__(self, *said: Mapping[str, object]) -> None:
        self.said = list(said)
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        self.calls.append(cmd[2:])
        found = self.said.pop(0)
        return subprocess.CompletedProcess(cmd, 0 if found["ok"] else 2, json.dumps(found) + "\n", "")


def shipmill(
    root: Path, host: Host, item: Item, args: list[str], app: Path | None, chains: Chains | None = None
) -> int:
    lead = ["--app-key", str(app)] if app is not None and args[0] == "gh" else []
    return main(
        ["--repo", str(root), args[0], *lead, *args[1:]],
        api=MintApi(),
        signer=FakeSigner(),
        environ={**host.env(), **({"SHIPMILL_APP_KEY": str(app)} if app is not None else {})},
        home=host.home,
        gh_runner=lambda argv, env: item(argv, env)[0],
        gh_feed=lambda argv, env, fed: item(argv, env)[0],
        gh_capture=item,
        stdin=io.StringIO(""),
        chains=chains or Chains(),
    )


@pytest.fixture
def as_app(tmp_path: Path) -> tuple[Path, Path]:
    return checkout(tmp_path, WITH_APP), key_file(tmp_path)


def said(capsys: pytest.CaptureFixture[str]) -> dict[str, object]:
    out = capsys.readouterr()
    assert out.err == ""
    found: dict[str, object] = json.loads(out.out)
    return found


# -- S-147-1, S-147-2, S-147-3: shipmill progress -----------------------------------------------


@pytest.mark.parametrize("pull", [False, True], ids=["issue", "pull-request"])
def test_s147_1_three_progress_calls_run_one_create_then_two_edits(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str], pull: bool
) -> None:
    root, key = as_app
    item = Item(items={(REPO, 5): (True, pull)})
    created = []
    for step in ("Rebased", "CI pending", "Green"):
        assert shipmill(root, host, item, ["progress", "5", "--text", step, "--json"], key) == 0
        found = said(capsys)
        assert (found["ok"], found["operation"], found["item"]) == (True, "progress", f"{REPO}#5")
        result = found["result"]
        assert isinstance(result, dict)
        assert set(result) == {"comment", "dry_run", "label_removed", "created"}
        assert (result["dry_run"], result["label_removed"]) == (False, False)
        assert result["comment"] == f"https://github.com/{REPO}/issues/5#issuecomment-1000"
        created.append(result["created"])
    assert created == [True, False, False]
    assert [w[:3] for w in item.writes] == [["api", COMMENTS, "-f"], ["api", "-X", "PATCH"], ["api", "-X", "PATCH"]]
    [(_, author, body)] = item.comments
    lines = body.splitlines()
    assert author == BOT and lines[:2] == ["Status.", STATUS_MARKER] and UPDATED.fullmatch(lines[2])
    assert lines[3:] == ["", "Green", "", *PAIR.splitlines()]


def test_s147_1_a_dry_run_reads_the_comments_and_writes_nothing(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item = Item(comments=[(7, BOT, threads.status("Old", "2026-12-01 10:00"))])
    assert shipmill(root, host, item, ["progress", "5", "--text", "New", "--dry-run", "--json"], key) == 0
    result = said(capsys)["result"]
    assert isinstance(result, dict)
    assert (result["comment"], result["dry_run"], result["created"]) == (None, True, False)
    assert item.writes == []


def test_s147_2_mention_and_marker_refuse_together_with_nothing_written(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item = Item()
    text = f"thanks @amy\n{STATUS_MARKER}\nrebased"
    assert shipmill(root, host, item, ["progress", "5", "--text", text, "--json"], key) == 2
    found = said(capsys)  # stderr stays empty
    assert found["ok"] is False
    refusals = found["refusals"]
    assert isinstance(refusals, list)
    assert [r["code"] for r in refusals] == ["MARKER_IN_TEXT", "MENTION"]
    assert item.writes == [] and item.reads == []


@pytest.mark.parametrize(
    ("args", "code"),
    [
        (["--text", "x" * BODY_LIMIT], "TOO_LONG"),
        ([], "BAD_ARGUMENTS"),
        (["--text", "a", "--body-file", "f.md"], "BAD_ARGUMENTS"),
        (["--text", "  "], "BAD_ARGUMENTS"),
        (["--text", "a", "--product"], "BAD_ARGUMENTS"),
    ],
    ids=["too-long", "no-text", "both", "empty", "product"],
)
def test_s147_2_each_text_rule_refuses_before_any_write(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str], args: list[str], code: str
) -> None:
    root, key = as_app
    item = Item()
    assert shipmill(root, host, item, ["progress", "5", *args, "--json"], key) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == [code]
    assert item.writes == []


def test_s147_2_a_leak_refuses_naming_its_kind_and_never_the_term(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    private = host.home / PRIVATE_FILE
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    item = Item()
    assert shipmill(root, host, item, ["progress", "5", "--text", "acme rocket is pending", "--json"], key) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and len(refusals) == 1
    refusal: dict[str, str] = refusals[0]
    assert refusal["code"] == "LEAK" and refusal["rule"] == "D-94"
    assert "term" in refusal["message"] and "acme" not in refusal["message"].lower()
    assert item.writes == []


def test_s147_2_a_dry_run_runs_the_leak_check_too(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    private = host.home / PRIVATE_FILE
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    item = Item()
    args = ["progress", "5", "--text", "acme rocket is pending", "--dry-run", "--json"]
    assert shipmill(root, host, item, args, key) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["LEAK"]
    assert item.writes == []


def test_s147_1_a_dry_run_finds_the_status_comment_by_the_rest_login(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """GraphQL's viewer drops the `[bot]` REST's comment author carries: the comment is still found"""
    root, key = as_app
    bare = BOT.removesuffix("[bot]")
    for author, created in ((BOT, False), ("someone", True)):
        old = threads.status("Old", "2026-12-01 10:00")
        item = Item(comments=[(7, author, old)], viewer=bare)
        assert shipmill(root, host, item, ["progress", "5", "--text", "New", "--dry-run", "--json"], key) == 0
        result = said(capsys)["result"]
        assert isinstance(result, dict) and result["created"] is created, author


def test_s147_2_comments_that_cant_be_read_refuse_as_failed(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item = Item(code=1)
    assert shipmill(root, host, item, ["progress", "5", "--text", "Rebased", "--json"], key) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["FAILED"]
    assert item.writes == []


def test_s147_3_the_status_flag_writes_through_the_same_operation_and_refuses_with_codes(
    tmp_path: Path, host: Host, as_app: tuple[Path, Path]
) -> None:
    root, key = as_app
    item = Item()
    note = tmp_path / "note.md"
    note.write_text("Rebased", encoding="utf-8")
    assert shipmill(root, host, item, ["gh", "issue", "comment", "5", "--status", "--body-file", str(note)], key) == 0
    assert shipmill(root, host, item, ["gh", "pr", "comment", "5", "--status", "--body", "Green"], key) == 0
    assert [w[:3] for w in item.writes] == [["api", COMMENTS, "-f"], ["api", "-X", "PATCH"]]
    with pytest.raises(Refused) as refused:
        shipmill(root, host, item, ["gh", "issue", "comment", "5", "--status", "--body", "cc @amy"], key)
    assert refused.value.lines()[0].startswith("MENTION: ")  # printed as `shipmill: MENTION: ...`
    assert len(item.writes) == 2


# -- S-147-4 to S-147-8, S-147-13: shipmill wait -------------------------------------------------


def wait_item(**items: tuple[bool, bool]) -> Item:
    """Item 5 and the items named as `n<N>=(open, pull)` in romamo/demo"""
    return Item(items={(REPO, int(k[1:])): v for k, v in items.items()})


def test_s147_4_an_issue_waits_on_an_issue_link_then_hold(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item, chains = wait_item(n5=(True, False), n7=(True, False)), Chains({"ok": True, "link": "linked"})
    args = ["wait", "5", "--on", f"{REPO}#7", "--why", "the parser lands first", "--json"]
    assert shipmill(root, host, item, args, key, chains) == 0
    script = str(ROOT / "skills" / "github-issue-triage" / "scripts" / "chains.py")
    # --by-wait: the hold comment wait posts is the record where the forge refuses the relation;
    # --bot-login: the App's own records alone count (D-62, #3110)
    linked = [script, "link", f"{REPO}#5", "--blocked-by", f"{REPO}#7", "--by-wait", "--bot-login", "demo-agent[bot]"]
    assert chains.calls == [[*linked, "--json"][1:]]
    found = said(capsys)
    assert (found["ok"], found["operation"], found["item"]) == (True, "wait", f"{REPO}#5")
    assert isinstance(found["result"], dict) and found["result"]["link"] == "linked"
    [body] = item.bodies()
    lines = body.splitlines()
    assert lines[:3] == ["Waits on #7.", "<!-- shipmill:waits-on item=#7 -->", "Waits for: the parser lands first."]
    assert lines[-1] == MARKER
    assert command_marks.waits_on(body, REPO) == command_marks.WaitMark(ItemRef(REPO, 7))


def test_3037_wait_linked_posts_the_hold_alone_for_chains_link(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    """chains.py link's own call (--linked): its link ran or was refused already, so wait writes no
    second relation or text-wait, only the hold comment that records the wait"""
    root, key = as_app
    item, chains = wait_item(n5=(True, False), n7=(True, False)), Chains({"ok": True, "link": "linked"})
    args = ["wait", "5", "--on", f"{REPO}#7", "--why", "the forge refused it", "--linked", "--json"]
    assert shipmill(root, host, item, args, key, chains) == 0
    assert chains.calls == []
    found = said(capsys)
    assert isinstance(found["result"], dict) and found["result"]["link"] == "none"
    [body] = item.bodies()
    assert command_marks.waits_on(body, REPO) == command_marks.WaitMark(ItemRef(REPO, 7))


def test_s147_5_a_pull_request_links_by_its_line_and_an_issue_on_a_pull_request_by_none(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    # narrowed by S-160-23: a pull request takes no link, the hold comment's waits-on pair its dependency
    item, chains = wait_item(n5=(True, True), n7=(True, False)), Chains({"ok": True, "link": "linked"})
    assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", "--why", "x", "--json"], key, chains) == 0
    assert chains.calls == [] and item.writes[0][:2] == ["api", COMMENTS]  # a pull request's too (spec 158 section 11)
    result = said(capsys)["result"]
    assert isinstance(result, dict) and result["link"] == "none"

    item, chains = wait_item(n5=(True, False), n7=(True, True)), Chains()
    assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", "--why", "x", "--json"], key, chains) == 0
    assert chains.calls == [] and item.writes[0][:2] == ["api", COMMENTS]
    result = said(capsys)["result"]
    assert isinstance(result, dict) and result["link"] == "none"


def test_s147_6_the_marker_names_the_item_as_github_spells_it(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item, chains = wait_item(n5=(True, False), n7=(True, False)), Chains({"ok": True, "link": "linked"})
    assert shipmill(root, host, item, ["wait", "5", "--on", "ROMAMO/Demo#7", "--why", "x"], key, chains) == 0
    # an item of the subject's repo, in any case, is its #N there (spec 160)
    assert item.bodies()[0].splitlines()[:2] == ["Waits on #7.", "<!-- shipmill:waits-on item=#7 -->"]


@pytest.mark.parametrize(
    ("args", "items", "codes"),
    [
        (["--on", f"{REPO}#5", "--why", "x"], {"n5": (True, False)}, ["WAITS_ON_ITSELF"]),
        (["--on", f"{REPO}#7", "--why", "x"], {"n5": (True, False), "n7": (False, False)}, ["WAITED_CLOSED"]),
        (["--on", f"{REPO}#7", "--why", "x"], {"n5": (False, False), "n7": (True, False)}, ["ITEM_CLOSED"]),
        (["--on", "#7", "--why", "x"], {"n5": (True, False)}, ["BAD_ARGUMENTS"]),
        (["--on", f"{REPO}#7", "--why", " "], {"n5": (True, False), "n7": (True, False)}, ["BAD_ARGUMENTS"]),
        (
            ["--on", f"{REPO}#7", "--why", "@amy said so"],
            {"n5": (False, False), "n7": (False, False)},
            ["MENTION", "ITEM_CLOSED", "WAITED_CLOSED"],
        ),
    ],
    ids=["itself", "waited-closed", "item-closed", "bad-on", "empty-why", "every-one-at-once"],
)
def test_s147_7_each_rule_refuses_before_any_write(
    host: Host,
    as_app: tuple[Path, Path],
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    items: dict[str, tuple[bool, bool]],
    codes: list[str],
) -> None:
    root, key = as_app
    item, chains = wait_item(**items), Chains()
    assert shipmill(root, host, item, ["wait", "5", *args, "--json"], key, chains) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == codes
    assert chains.calls == [] and item.writes == []


def test_s147_7_a_cycle_chains_py_finds_refuses_before_the_hold(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    refusal = {"ok": False, "code": "CYCLE", "message": "linking o to p closes a cycle: o -> p -> o"}
    item, chains = wait_item(n5=(True, False), n7=(True, False)), Chains(refusal)
    assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", "--why", "x", "--json"], key, chains) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [(r["code"], r["rule"]) for r in refusals] == [("CYCLE", "S-041-11")]
    assert item.writes == []


def test_s147_7_another_repos_item_in_a_component_refuses_cross_repo(
    tmp_path: Path, host: Host, capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = checkout(tmp_path, WITH_APP + '\n[product]\nhome = "romamo/home"\n'), key_file(tmp_path)
    item, chains = wait_item(n5=(True, False)), Chains()
    assert shipmill(root, host, item, ["wait", "5", "--on", "other/repo#3", "--why", "x", "--json"], key, chains) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and len(refusals) == 1
    refusal: dict[str, str] = refusals[0]
    assert refusal["code"] == "CROSS_REPO" and "upstream" in refusal["message"]
    assert refusal["fix"].startswith("shipmill wait 5 --on romamo/demo#<report>") or "wait 5" in refusal["fix"]
    assert chains.calls == [] and item.writes == []


def test_s147_7_a_leak_in_why_refuses_before_the_link_and_the_hold(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    private = host.home / PRIVATE_FILE
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text('terms = ["Acme Rocket"]\n', encoding="utf-8")
    item, chains = wait_item(n5=(True, False), n7=(True, False)), Chains({"ok": True, "link": "linked"})
    args = ["wait", "5", "--on", f"{REPO}#7", "--why", "acme rocket ships first", "--json"]
    assert shipmill(root, host, item, args, key, chains) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["LEAK"]
    assert "acme" not in refusals[0]["message"].lower()
    assert chains.calls == [] and item.writes == []


def test_s147_7_a_subject_that_cant_be_read_still_reports_the_arguments_refusals(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item, chains = Item(code=1), Chains()
    args = ["wait", "5", "--on", f"{REPO}#7", "--why", "cc @amy", "--json"]
    assert shipmill(root, host, item, args, key, chains) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["MENTION"]
    assert chains.calls == [] and item.writes == []


def test_s147_8_run_twice_it_reads_already_linked_and_posts_a_second_hold(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item = wait_item(n5=(True, False), n7=(True, False))
    chains = Chains({"ok": True, "link": "linked"}, {"ok": True, "link": "already linked"})
    links = []
    for _ in range(2):
        assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", "--why", "x", "--json"], key, chains) == 0
        result = said(capsys)["result"]
        assert isinstance(result, dict)
        links.append(result["link"])
    assert links == ["linked", "already linked"] and len(item.bodies()) == 2


def test_s147_13_a_pull_request_waiting_its_turn_writes_no_link(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root, key = as_app
    item, chains = wait_item(n5=(True, True), n7=(True, True)), Chains()
    assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", "--turn", "--json"], key, chains) == 0
    result = said(capsys)["result"]
    assert isinstance(result, dict) and result["link"] == "none" and chains.calls == []
    lines = item.bodies()[0].splitlines()
    assert lines[:2] == ["Waits its turn on #7.", "<!-- shipmill:waits-on item=#7 turn=yes -->"]  # D9


@pytest.mark.parametrize(
    ("args", "subject_pull"),
    [(["--turn"], False), (["--turn", "--why", "x"], True), ([], True)],
    ids=["turn-on-an-issue", "turn-with-why", "neither"],
)
def test_s147_13_turn_misused_refuses_bad_arguments_before_any_write(
    host: Host, as_app: tuple[Path, Path], capsys: pytest.CaptureFixture[str], args: list[str], subject_pull: bool
) -> None:
    root, key = as_app
    item, chains = wait_item(n5=(True, subject_pull), n7=(True, True)), Chains()
    assert shipmill(root, host, item, ["wait", "5", "--on", f"{REPO}#7", *args, "--json"], key, chains) == 2
    refusals = said(capsys)["refusals"]
    assert isinstance(refusals, list) and [r["code"] for r in refusals] == ["BAD_ARGUMENTS"]
    assert item.writes == []


# -- S-147-9: chains.py link --json, and shipmill link --json ----------------------------------


def test_s147_9_chains_link_json_prints_the_state_and_codes(ch: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    forge = Forge(ch)
    forge.add("o/r#5", "Build the page.\n")
    forge.add("o/r#4")
    forge.add("o/r#25", kind="PullRequest")
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4", "--json") == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "link": "linked"}
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4", "--json") == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "link": "already linked"}
    for argv, code in (
        (["o/r#5", "--blocked-by", "o/r#25"], "ISSUE_ON_PULL_REQUEST"),
        (["o/r#4", "--blocked-by", "o/r#5"], "CYCLE"),
        (["o/r", "--blocked-by", "o/r#4"], "BAD_ARGUMENTS"),
    ):
        with pytest.raises(SystemExit) as exit_:
            link(ch, forge, *argv, "--json")
        assert exit_.value.code == 2
        out = capsys.readouterr()
        found = json.loads(out.out)
        assert (found["ok"], found["code"]) == (False, code) and found["message"] and out.err == ""
    with pytest.raises(SystemExit):
        link(ch, forge, "o/r#5", "--blocked-by", "o/r#25")
    assert capsys.readouterr().err.startswith("error: ISSUE_ON_PULL_REQUEST: o/r#25 is a pull request")


def test_s147_9_chains_link_json_names_the_forges_refusal_beside_text_only(
    ch: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    forge.add("o/r#5", "Build the page.\n")
    forge.add("o/r#4")
    forge.relation_error = ("write", {"type": "UNPROCESSABLE", "message": "Issue dependencies are not enabled"})
    assert link(ch, forge, "o/r#5", "--blocked-by", "o/r#4", "--json") == 0
    found = json.loads(capsys.readouterr().out)
    assert found["ok"] is True and found["link"] == "text only" and found["error"]


def test_s147_9_a_component_link_to_another_repo_is_cross_repo(
    ch: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    forge = Forge(ch)
    root = link_checkout(tmp_path)
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text('[product]\nhome = "o/home"\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        ch.main(
            ["link", "o/r#5", "--blocked-by", "x/y#4", "--json"],
            run=forge,
            write=forge,
            edit=forge.edit,
            label=forge.write_label,
            checkout=root,
        )
    assert json.loads(capsys.readouterr().out)["code"] == "CROSS_REPO"


def test_s147_9_shipmill_link_json_prints_spec_143s_object_from_chains_object(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = link_checkout(tmp_path)
    chains = Chains({"ok": True, "link": "linked"}, {"ok": False, "code": "CYCLE", "message": "a loop"})
    assert main(["--repo", str(root), "link", "#5", "--blocked-by", "#4", "--json"], chains=chains) == 0
    found = json.loads(capsys.readouterr().out)
    assert found == {
        "ok": True,
        "operation": "link",
        "item": "o/r#5",
        "result": {"comment": None, "dry_run": False, "label_removed": False, "link": "linked"},
    }
    assert main(["--repo", str(root), "link", "#5", "--blocked-by", "#4", "--json"], chains=chains) == 2
    found = json.loads(capsys.readouterr().out)
    assert found["ok"] is False and [r["code"] for r in found["refusals"]] == ["CYCLE"]
    assert all(call[-1] == "--json" for call in chains.calls)


# -- S-147-10: shipmill gh refuses a waits-on marker by hand ------------------------------------

HOLD = threads.waits_on(f"{REPO}#7", "the parser", signed=False)


@pytest.mark.parametrize("form", ["body-file", "field-file"])
def test_s147_10_a_marker_read_from_a_file_is_refused_too(tmp_path: Path, host: Host, form: str) -> None:
    root, key = checkout(tmp_path, WITH_APP), key_file(tmp_path)
    hold = tmp_path / "hold.md"
    hold.write_text(HOLD, encoding="utf-8")
    args = (
        ["issue", "comment", "5", "--body-file", str(hold)]
        if form == "body-file"
        else ["api", COMMENTS, "-F", f"body=@{hold}"]
    )
    item = Item()
    with pytest.raises(Refused) as refused:
        shipmill(root, host, item, ["gh", *args], key)
    assert [r.code for r in refused.value.refusals] == [Code.WAIT_BY_OPERATION]
    assert item.writes == []


@pytest.mark.parametrize(
    "args",
    [
        ["issue", "comment", "5", "--body", HOLD],
        ["pr", "comment", "5", "--body", HOLD],
        ["issue", "close", "5", "--comment", HOLD],
        ["pr", "close", "5", "--comment", HOLD],
        ["api", COMMENTS, "-f", f"body={HOLD}"],
        ["api", "-X", "PATCH", f"repos/{REPO}/issues/comments/9", "-f", f"body={HOLD}"],
    ],
    ids=["issue", "pr", "issue-close", "pr-close", "api", "edit"],
)
@pytest.mark.parametrize("as_the_app", [True, False], ids=["app", "host"])
def test_s147_10_a_hand_written_waits_on_marker_is_refused_before_any_read(
    tmp_path: Path, host: Host, args: list[str], as_the_app: bool
) -> None:
    root = checkout(tmp_path, WITH_APP if as_the_app else HOST_CONFIG)
    key = key_file(tmp_path) if as_the_app else None
    item = Item()
    with pytest.raises(Refused) as refused:
        shipmill(root, host, item, ["gh", *args], key)
    [refusal] = refused.value.refusals
    assert (refusal.code, refusal.source) == (Code.WAIT_BY_OPERATION, "S-147-10")
    assert " wait " in refusal.message and refusal.fix is not None and " --on <owner/repo#M>" in refusal.fix
    assert item.writes == [] and item.reads == []


# -- S-147-11 -----------------------------------------------------------------------------------


def test_s147_11_every_code_this_spec_adds_has_a_rule_source() -> None:
    added = [
        Code.WAIT_BY_OPERATION,
        Code.MENTION,
        Code.MARKER_IN_TEXT,
        Code.TOO_LONG,
        Code.LEAK,
        Code.CYCLE,
        Code.CROSS_REPO,
        Code.ISSUE_ON_PULL_REQUEST,
        Code.WAITS_ON_ITSELF,
        Code.WAITED_CLOSED,
    ]
    assert all(operations.RULES[code] is not None for code in added)


# -- S-147-12: the skills and the state model ---------------------------------------------------


def test_s147_12_the_skills_name_shipmill_wait_and_shipmill_progress() -> None:
    skills = ROOT / "skills"
    comments = (skills / "github-issue-triage" / "references" / "comments.md").read_text(encoding="utf-8")
    needs = (skills / "github-issue-triage" / "references" / "needs-decision.md").read_text(encoding="utf-8")
    pr_skill = (skills / "github-pr-triage" / "SKILL.md").read_text(encoding="utf-8")
    landing = (skills / "github-pr-triage" / "references" / "landing.md").read_text(encoding="utf-8")
    for text in (comments, needs, pr_skill, landing):
        assert "shipmill wait" in text
    assert "shipmill wait <pr> --on <owner/repo#M> --turn" in landing  # S-147-13
    for path in skills.rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            hand = re.search(r"(post|starts? with)[^.]*waits-on[^.]*marker", line, re.IGNORECASE)
            assert hand is None or "shipmill wait" in line, (path, line[:200])
            assert not re.search(r"gh (issue|pr) comment[^`]*waits-on", line), (path, line[:200])
    assert "shipmill progress <n> --body-file" in comments
    for skill in ("github-issue-resolve", "github-issue-triage", "github-pr-triage", "github-ship-watch"):
        rule = next(
            line
            for line in (skills / skill / "SKILL.md").read_text(encoding="utf-8").splitlines()
            if "Progress goes in the status comment" in line
        )
        assert "shipmill progress" in rule, skill
    model = (ROOT / "docs" / "state-model.md").read_text(encoding="utf-8")
    w13 = next(line for line in model.splitlines() if line.startswith("| W13 |"))
    assert "`shipmill wait`" in w13 and "code writes" in w13
