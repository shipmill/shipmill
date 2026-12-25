"""Spec 147: a session's progress (`shipmill progress`) and its waits (`shipmill wait`) as
operations with coded refusals, `chains.py link --json`, and `shipmill gh` refusing a waits-on
marker written by hand. No test reaches the network: GitHub is MintApi, gh an Item that answers
the reads and records the writes, and chains.py a stand-in printing its --json object"""

import io
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from shipmill.cli import main
from shipmill.operations import Code, Refused

from . import threads
from . import writes as wt
from .conftest import guarded_home
from .test_app import BOT, REPO, FakeSigner, key_file
from .test_app_gh import WITH_APP, Host, checkout
from .test_app_token import FAKE_GH, MintApi, executable
from .test_shipmill_link import ROOT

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


def shipmill(root: Path, host: Host, item: Item, args: list[str], app: Path | None) -> int:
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
    )


@pytest.fixture
def as_app(tmp_path: Path) -> tuple[Path, Path]:
    return checkout(tmp_path, WITH_APP), key_file(tmp_path)


# -- S-147-1, S-147-2, S-147-3: shipmill progress -----------------------------------------------


# -- S-147-4 to S-147-8, S-147-13: shipmill wait -------------------------------------------------


# -- S-147-9: chains.py link --json, and shipmill link --json ----------------------------------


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
    assert all(code.rule is not None for code in added)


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
