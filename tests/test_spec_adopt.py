"""#3441: `shipmill spec adopt` names the feature issue of a spec pull request the App opened
before the `item spec_for=` pair, so the fix pr_gate.py prints for it works. git runs on a local
bare origin, GitHub is a recording fake or `shipmill gh`'s own path with the App faked, and
nothing reaches the network"""

import datetime as dt
import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from shipmill import UVX, item_marks
from shipmill.agent_marker import marked
from shipmill.cli import main
from shipmill.domain.gate import merge_verdict
from shipmill.errors import ReleaseError
from shipmill.model import Kind
from shipmill.ops import gate_specs
from shipmill.ops.gate_reason import Reason
from shipmill.spec_adopt import Pull, Request, adopt
from shipmill.spec_open import Record

from .conftest import guarded_home
from .test_app import BOT as APP_BOT
from .test_app import REPO as APP_REPO
from .test_app import FakeSigner, key_file
from .test_app_gh import WITH_APP, Host
from .test_app_token import FAKE_GH, MintApi, executable
from .test_pr_gate import (
    AGENTS,
    BOT,
    DIRECTION,
    ISSUES,
    PLAN,
    SCOPE_ZONE,
    asked,
    at,
    checkout,
    classify_as,
    comment,
    run_gate,
    spec_pr,
    thread,
)
from .test_spec_open import SPEC, git, repo_files, spec_text

REPO = "o/r"
PULL = 41
ISSUE = 12
APP = "shipmill-demo[bot]"
REST = PLAN.replace("Fixes #7\n\n", "")
# as `spec open` wrote a body before spec 160: the line, no pair, the agent marker
OLD_BODY = marked(f"Spec for #{ISSUE}\n\n{REST}")


@dataclass
class FakeHub:
    """GitHub: the pull request #41, the issue #12, and every body written"""

    found: Pull | None
    records: dict[int, Record | None] = field(default_factory=lambda: {ISSUE: Record(kind=Kind.ISSUE, open=True)})
    writes: list[tuple[int, str]] = field(default_factory=list)

    def record(self, number: int) -> Record | None:
        return self.records.get(number)

    def pull(self, number: int) -> Pull | None:
        return self.found if number == PULL else None

    def edit_body(self, number: int, body: str) -> None:
        self.writes.append((number, body))


def available() -> None:
    """The App is available"""


def pushed(root: Path, spec: str | None) -> str:
    """The head of #41, one commit on main adding the spec, served at refs/pull/41/head alone"""
    git(root, "switch", "-q", "--detach", "main")
    if spec is None:
        (root / "notes.md").write_text("No spec\n", encoding="utf-8")
    else:
        (root / SPEC).parent.mkdir(exist_ok=True)  # git drops the folder with its last file
        (root / SPEC).write_text(spec, encoding="utf-8")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "Spec 001")
    head = git(root, "rev-parse", "HEAD").strip()
    git(root, "push", "-q", "origin", f"+{head}:refs/pull/{PULL}/head")
    git(root, "switch", "-q", "main")
    return head


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A checkout whose main holds the decisions log and the App's config; its origin is a local
    bare repo at a path that reads as a GitHub repo's, so the CLI takes it for one"""
    origin, root = tmp_path / "github.com" / f"{APP_REPO}.git", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    for key, value in (("user.name", "Dev"), ("user.email", "dev@example.com"), ("commit.gpgsign", "false")):
        git(root, "config", key, value)
    git(root, "remote", "add", "origin", str(origin))
    repo_files(root, None)
    (root / ".github").mkdir()
    (root / ".github" / "shipmill.toml").write_text(WITH_APP, encoding="utf-8")
    git(root, "add", "docs", ".github")
    git(root, "commit", "-q", "-m", "Start")
    git(root, "push", "-q", "origin", "main")
    return root


def hub_on(root: Path, body: str = OLD_BODY, spec: str | None = None, author: str = APP) -> FakeHub:
    return FakeHub(Pull(author, body, True, pushed(root, spec or spec_text()), "main"))


def adopted(root: Path, hub: FakeHub, dry_run: bool = False, bot: str | None = APP) -> str:
    warned: list[str] = []
    said = adopt(root, REPO, Request(PULL, dry_run), hub, available, lambda: bot, warned.append)
    return "\n".join([*warned, said])


def refused(root: Path, hub: FakeHub, bot: str | None = APP) -> str:
    """The refusal's message; nothing was written, and no worktree is left"""
    with pytest.raises(ReleaseError) as raised:
        adopted(root, hub, bot=bot)
    assert hub.writes == []
    assert len(git(root, "worktree", "list").splitlines()) == 1
    return str(raised.value)


def gate(tmp_path: Path, work: Path, body: str, *words: str) -> subprocess.CompletedProcess[str]:
    """pr_gate.py on the App's spec pull request #7 for #12, in a zone that asks, the maintainer's
    answer taking the recommendation at its head"""
    classify_as(tmp_path, {7: [SCOPE_ZONE]})
    answer = thread(asked(), comment("1", at(12)))
    return run_gate(
        tmp_path, work, {7: spec_pr(body=body)}, "--bot-login", BOT, *words, issues=ISSUES, threads={7: answer}
    )


# --- the issue's check: the fix SPEC_NO_ISSUE prints lands the approved pull request ---------------


def test_3441_the_fix_the_gate_prints_lands_the_approved_pull_request_on_the_same_answer(
    tmp_path: Path, clone: Path
) -> None:
    work = checkout(tmp_path, {"docs/product.md": DIRECTION, ".github/shipmill.toml": AGENTS})
    before = gate(tmp_path, work, OLD_BODY, "--json")
    assert before.returncode == merge_verdict.REFUSED, before.stdout + before.stderr
    found = json.loads(before.stdout)["prs"][0]["refusals"]
    [refusal] = [one for one in found if one["code"] == "SPEC_NO_ISSUE"]
    assert refusal["fix"] == f"{UVX} spec adopt 7"
    assert "readings record" not in refusal["message"]

    hub = hub_on(clone)
    head = hub.found.head if hub.found else ""
    assert adopted(clone, hub) == f"{REPO}#{PULL} names #{ISSUE} as its feature issue"
    [(number, body)] = hub.writes
    assert number == PULL and item_marks.spec_for(body) == (None, ISSUE)
    assert body.endswith(OLD_BODY)  # the rest byte for byte
    assert git(clone, "ls-remote", "origin", f"refs/pull/{PULL}/head").split()[0] == head  # nothing pushed

    # the same head and the same thread: the answer given before the edit still accepts it
    after = gate(tmp_path, work, body)
    assert after.returncode == merge_verdict.READY, after.stdout + after.stderr


@pytest.mark.parametrize(
    ("body", "author", "message", "fix"),
    [
        ("Spec for #12", APP, gate_specs.ADOPT, "spec adopt 7"),
        ("Adds the spec", APP, gate_specs.ADOPT, "spec adopt 7"),  # adopt says which line to add
        ("Spec for #12", "amy", gate_specs.NOT_THE_APPS, None),
        ("Spec for #12", "other-app[bot]", gate_specs.NOT_THE_APPS, None),
        (f"{item_marks.pair(REPO, spec_for='#13')}\nSpec for #13", APP, gate_specs.NOT_OPEN, None),
    ],
)
def test_3441_the_gate_prints_adopt_only_where_adopt_can_work(
    body: str, author: str, message: str, fix: str | None
) -> None:
    reason = gate_specs.own_refusal(marked(body), author, 7, APP, UVX)
    assert isinstance(reason, Reason)
    assert (str(reason), reason.fix) == (message, "" if fix is None else f"{UVX} {fix}")


def test_3441_a_refusal_no_command_clears_prints_no_fix(tmp_path: Path) -> None:
    closed = item_marks.with_spec_for(OLD_BODY, REPO, 13)
    assert closed is not None
    proc = run_gate(tmp_path, None, {7: spec_pr(body=closed)}, "--bot-login", BOT, "--json", issues=ISSUES)
    [refusal] = [r for r in json.loads(proc.stdout)["prs"][0]["refusals"] if r["code"] == "SPEC_NO_ISSUE"]
    assert (refusal["message"], refusal["fix"]) == (gate_specs.NOT_OPEN, None)


# --- whose body it writes into ----------------------------------------------------------------------


@pytest.mark.parametrize("author", ["amy", "other-app[bot]"])
def test_3441_a_pull_request_the_app_didnt_open_gains_no_pair(clone: Path, author: str) -> None:
    assert f"was opened by {author}, not by shipmill's App" in refused(clone, hub_on(clone, author=author))


def test_3441_without_an_app_login_no_author_is_the_apps(clone: Path) -> None:
    assert "not by shipmill's App" in refused(clone, hub_on(clone), bot=None)


def test_3441_a_body_without_the_agent_marker_is_a_persons(clone: Path) -> None:
    said = refused(clone, hub_on(clone, body=f"Spec for #{ISSUE}\n"))
    assert "carries no agent marker" in said and "readings record" in said


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ("Adds the spec for #12", "has no `Spec for #N` line"),
        ("```\nSpec for #12\n```", "has no `Spec for #N` line"),
        ("Spec for x/y#12", "name x/y#12, not one issue of o/r"),
        ("Spec for #12\nSpec for #13", "name o/r#12, o/r#13, not one issue of o/r"),
    ],
)
def test_3441_the_line_must_name_one_issue_of_the_repo_alone(clone: Path, body: str, said: str) -> None:
    assert said in refused(clone, hub_on(clone, body=marked(body)))


def test_3441_a_closed_or_missing_pull_request_is_refused(clone: Path) -> None:
    hub = hub_on(clone)
    assert hub.found is not None
    assert "is not open" in refused(clone, replace(hub, found=replace(hub.found, open=False)))
    assert "is no pull request" in refused(clone, replace(hub, found=None))


# --- the pair the body opens with -------------------------------------------------------------------


def test_3441_a_body_that_names_the_issue_already_is_left_alone(clone: Path) -> None:
    named = item_marks.with_spec_for(OLD_BODY, REPO, ISSUE)
    assert named is not None
    hub = hub_on(clone, body=named)
    assert (
        adopted(clone, hub) == f"{REPO}#{PULL} names #{ISSUE} by its `item spec_for=` pair already; nothing was written"
    )
    assert hub.writes == []


def test_3441_an_item_pair_keeps_its_other_keys_and_another_kind_is_refused(clone: Path) -> None:
    held = f"{item_marks.pair(REPO, depends=['#5'])}\n\n{OLD_BODY}"
    hub = hub_on(clone, body=held)
    adopted(clone, hub)
    [(_, body)] = hub.writes
    assert item_marks.spec_for(body) == (None, ISSUE)
    assert [ref.number for ref in item_marks.depends(body, REPO)] == [5]
    assert body.endswith(OLD_BODY) and body.count("shipmill:item") == 1
    other = f"Waits on #5.\n<!-- shipmill:waits-on item=#5 -->\n\n{OLD_BODY}"
    assert "opens with a marker pair" in refused(clone, hub_on(clone, body=other))


# --- spec open's checks, at the pull request's head -------------------------------------------------


@pytest.mark.parametrize(
    ("record", "said"),
    [
        (Record(kind=Kind.ISSUE, open=False), "#12 in o/r is closed"),
        (Record(kind=Kind.PULL, open=True), "#12 in o/r is a pull request"),
        (None, "#12 is no issue of o/r"),
    ],
)
def test_3441_the_issue_must_be_an_open_issue_of_the_repo(clone: Path, record: Record | None, said: str) -> None:
    assert said in refused(clone, replace(hub_on(clone), records={ISSUE: record}))


def test_3441_the_spec_at_the_head_must_pass_check_and_be_approved(clone: Path) -> None:
    assert "is draft" in refused(clone, hub_on(clone, spec=spec_text("draft")))
    broken = spec_text().replace("## Out of scope", "## Other")
    assert "don't pass specs.py check" in refused(clone, hub_on(clone, spec=broken))


def test_3441_a_pull_request_adding_no_spec_is_refused(clone: Path) -> None:
    hub = FakeHub(Pull(APP, OLD_BODY, True, pushed(clone, None), "main"))
    assert "is no spec pull request" in refused(clone, hub)


def test_3441_a_symlinked_spec_is_refused(clone: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text(spec_text(), encoding="utf-8")
    git(clone, "switch", "-q", "--detach", "main")
    (clone / SPEC).parent.mkdir(exist_ok=True)
    (clone / SPEC).symlink_to(outside)
    git(clone, "add", ".")
    git(clone, "commit", "-q", "-m", "Link the spec")
    head = git(clone, "rev-parse", "HEAD").strip()
    git(clone, "push", "-q", "origin", f"{head}:refs/pull/{PULL}/head")
    git(clone, "switch", "-q", "main")
    assert "is no regular file" in refused(clone, FakeHub(Pull(APP, OLD_BODY, True, head, "main")))


def test_3441_a_shallow_clone_is_told_what_to_run(clone: Path, tmp_path: Path) -> None:
    hub = hub_on(clone)
    (clone / "later.md").write_text("Later\n", encoding="utf-8")
    git(clone, "add", "later.md")
    git(clone, "commit", "-q", "-m", "Later")
    git(clone, "push", "-q", "origin", "main")
    origin = git(clone, "remote", "get-url", "origin").strip()
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{origin}", str(shallow)], check=True)
    # the head as a shallow fetch leaves it: its commit alone, without the parent it shares with main
    git(shallow, "fetch", "-q", "--depth", "1", "origin", f"refs/pull/{PULL}/head")
    assert "git fetch --unshallow" in refused(shallow, hub)


@dataclass
class EditedHub(FakeHub):
    """Someone edits the pull request's body while it is checked"""

    reads: int = 0

    def pull(self, number: int) -> Pull | None:
        self.reads += 1
        assert self.found is not None
        return self.found if self.reads == 1 else replace(self.found, body=f"{self.found.body}\n\nOne more line")


def test_3441_a_body_edited_while_it_is_checked_is_not_overwritten(clone: Path) -> None:
    assert "changed while it was checked" in refused(clone, EditedHub(hub_on(clone).found))


def test_3441_a_contradiction_is_said_and_stops_nothing(clone: Path) -> None:
    """clearing it would edit the spec the maintainer approved, and void the answer"""
    names = spec_text().replace("Adds the `--dry-run` flag.", "Adds the `--dry-run` flag to `src/missing.py`.")
    hub = hub_on(clone, spec=names)
    said = adopted(clone, hub)
    assert said.startswith(f"warning: {SPEC} names what origin/main") and "src/missing.py" in said
    assert len(hub.writes) == 1


def test_3441_a_dry_run_makes_the_checks_and_writes_nothing(clone: Path) -> None:
    hub = hub_on(clone)
    said = adopted(clone, hub, dry_run=True)
    assert "<!-- shipmill:item spec_for=#12 -->" in said and hub.writes == []
    assert "is draft" in refused(clone, hub_on(clone, spec=spec_text("draft")))


# --- through the CLI ---------------------------------------------------------------------------------


@dataclass
class FakeGh:
    """gh as `shipmill gh` runs it: #41's REST object at both paths, #12 open, every argv kept"""

    pull: dict[str, object]
    calls: list[list[str]] = field(default_factory=list)
    tokens: set[str] = field(default_factory=set)

    def __call__(self, argv: Sequence[str], env: Mapping[str, str]) -> tuple[int, str]:
        args = list(argv[1:])
        self.calls.append(args)
        self.tokens.add(env.get("GH_TOKEN", ""))
        if args[0] == "api":
            wanted = args[-1].rsplit("/", 1)[-1]
            return 0, json.dumps(self.pull if wanted == str(PULL) else {"number": ISSUE, "state": "open"})
        return 0, f"https://github.com/{APP_REPO}/pull/{PULL}\n"


def test_3441_the_cli_edits_the_body_as_the_app(
    tmp_path: Path, clone: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fakes, record = tmp_path / "fakes", tmp_path / "record"
    fakes.mkdir()
    record.mkdir()
    executable(fakes / "gh", FAKE_GH)
    host = Host(fakes, record, guarded_home(tmp_path / "home"))
    head = pushed(clone, spec_text())
    gh = FakeGh(
        {
            "number": PULL,
            "state": "open",
            "user": {"login": APP_BOT},
            "body": OLD_BODY,
            "head": {"sha": head},
            "base": {"ref": "main"},
        }
    )
    api = MintApi(expires_from=dt.datetime.now(dt.UTC))
    done = main(
        ["--repo", str(clone), "spec", "adopt", str(PULL)],
        api=api,
        signer=FakeSigner(),
        environ=host.env(SHIPMILL_APP_KEY=str(key_file(tmp_path))),
        home=host.home,
        gh_capture=gh,
    )
    assert (done, capsys.readouterr().out) == (0, f"{APP_REPO}#{PULL} names #{ISSUE} as its feature issue\n")
    [edit] = [args for args in gh.calls if args[0] == "pr"]
    assert edit[:5] == ["pr", "edit", str(PULL), "-R", APP_REPO]
    assert edit[edit.index("--body") + 1] == item_marks.with_spec_for(OLD_BODY, APP_REPO, ISSUE)
    assert all(token.startswith("token-") for token in gh.tokens)  # the App's, never the host's
