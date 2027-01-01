"""S-169-31: `status` runs from `commands/status.py`, imports nothing of the gate, and exits 1 exactly
when a row needs action. Its reads run in this process, each given here as a stand-in (D-208): the
watch, its host sections, triage, gh and the App. #3237: the settings are read at origin/HEAD"""

import datetime as dt
import io
import json
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from shipmill import cli_command, commands
from shipmill.commands import entry, status
from shipmill.commands.state_triage import Asked as TriageAsked
from shipmill.commands.state_triage import Triage
from shipmill.commands.state_watch import Asked as WatchAsked
from shipmill.commands.state_watch import Config as WatchConfig
from shipmill.commands.state_watch import Watched
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.domain.items.item import Rollup
from shipmill.domain.items.listing import Listing, RecordedWaits
from shipmill.domain.items.triage_shown import TriageRow
from shipmill.domain.items.verdict import BaseHead
from shipmill.forge.person_reads import PersonReads
from tests.status_said import valid

ROOT = Path(__file__).resolve().parents[1]
REPO = "acme/web"
URL = f"https://github.com/{REPO}"
NOW = dt.datetime(2026, 10, 7, 12, 0, tzinfo=dt.UTC)
VERSION = WatchRow(  # #3818: the watch's row, with what its detail says
    "SHIPMILL_VERSION",
    "shipmill",
    "latest v0.26.0; plugin: user 0.26.0",
    False,
    latest="v0.26.0",
    plugin="user 0.26.0",
    versions=("0.26.0",),
)
FAILED = {"state": "BOT_FAILED", "subject": REPO, "detail": "failed", "agent": True, "fix": "rerun it"}
NEEDED = 'name = "web"\nmode = "off"\n\n'
OPEN = WatchRow("PRS_OPEN", REPO, "#8", False, named=(8,))


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)
    return done.stdout


def commit(root: Path, config: str | None, message: str) -> None:
    path = root / ".github" / "shipmill.toml"
    if config is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(exist_ok=True)
        path.write_text(config, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", message)


def checkout(root: Path, config: str | None = None, origin: str | None = None, repo: str = REPO) -> Path:
    """A checkout of REPO with a release tag, its origin/HEAD at origin/main. With origin, origin/main is a
    commit ahead holding that config, the checkout one behind it, its working tree holding config"""
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "remote", "add", "origin", f"git@github.com:{repo}.git")
    commit(root, config, "one")
    git(root, "tag", "v1.0.0")
    if origin is not None:
        commit(root, origin, "two")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    if origin is not None:
        git(root, "reset", "-q", "--hard", "HEAD~1")
    return root.resolve()


@dataclass
class Reads:
    """The reads status makes, as stand-ins: the watch's report rows, each host section's, triage's rows,
    and gh's answers; each call is kept"""

    rows: Sequence[Mapping[str, object]] = (FAILED, VERSION)
    sections: Mapping[str, Sequence[Mapping[str, object]] | Exception] = field(default_factory=dict)
    issues: Sequence[TriageRow] = ()
    pulls: str = "[]"
    asked: list[WatchAsked] = field(default_factory=list)
    configs: list[WatchConfig | None] = field(default_factory=list)
    triaged: list[TriageAsked] = field(default_factory=list)
    roots: list[tuple[Path, Path]] = field(default_factory=list)  # each triage read's checkout and watch's
    gh: list[list[str]] = field(default_factory=list)

    def watch(self, asked: WatchAsked, top: Path, now: dt.datetime, config: WatchConfig | None) -> Watched:
        self.asked.append(asked)
        if asked.host is None:
            self.configs.append(config)
            found = tuple(self.rows)
        else:
            section = self.sections.get(asked.host, ())
            if isinstance(section, Exception):
                raise section
            found = tuple(section)
        # #3818: the watch hands its rows over as rows, a line given here read as one
        rows = tuple(r if isinstance(r, WatchRow) else WatchRow.of(r) for r in found)
        return Watched("state watch", REPO, any(r.action for r in rows), rows, ())

    def triage(self, asked: TriageAsked, top: Path, now: dt.datetime) -> Triage:
        self.triaged.append(asked)
        self.roots.append((top, top))
        return Triage("state triage", REPO, False, tuple(self.issues), None, ())

    def answer(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.gh.append(cmd)
        answers = {"pr": self.pulls, "repo": "main\n", "issue": "[]", "api": '{"data": {"search": {"nodes": []}}}'}
        return subprocess.CompletedProcess(cmd, 0, answers[cmd[1]], "")


def nothing_open(repo: str, top: Path, recorded: Mapping[int, RecordedWaits]) -> Listing:
    return Listing({}, BaseHead("main", "a" * 40, Rollup.SUCCESS))


def no_app(repo: str, state: Path | None, home: Path) -> tuple[Callable[[int, Path], Identity], status.LoginOf]:
    def check(app_id: int, key: Path) -> Identity:
        raise AssertionError("no App check without an app_id")

    def login(app_id: int, key: Path) -> str | None:
        raise AssertionError("no login read without an app_id")

    return check, login


def host(tmp_path: Path, reads: Reads, **changed: object) -> status.Host:
    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"no launchd off a Mac: {cmd}")

    made = status.Host(
        home=tmp_path / "home",
        platform="linux",
        uid=501,
        login=lambda: "octocat",
        maintainer="",
        settle=lambda top, repo: PersonReads(None, None),
        apps=no_app,
        watch=reads.watch,
        triage=reads.triage,
        listing=nothing_open,
        gate_cli=lambda repo, state, home: None,
        cli=lambda: "0.26.0",
        now=lambda: NOW,
        run=run,
        gh=reads.answer,
    )
    return replace(made, **changed)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Ran:
    code: int
    out: str
    err: str

    @property
    def answer(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads(self.out)
        return found


def shipmill(given: status.Host, *argv: str) -> Ran:
    """`shipmill <argv>` through the runner, status's run given the host"""
    found = commands.find(list(argv))
    assert found is not None and found.module == "status"

    def load(name: str) -> commands.Command:
        module = SimpleNamespace(HELP=status.HELP, run=lambda words: status.run(words, given))
        return cast(commands.Command, module)

    out, err = io.StringIO(), io.StringIO()
    code = entry.execute(found, out, err, load=load)
    ran = Ran(code, out.getvalue(), err.getvalue())
    if ran.out.startswith("{") and ran.answer.get("ok") is True and "--rows" not in argv and "--schema" not in argv:
        valid(ran.answer)  # S-009-40: every answer the suite builds through the command
    return ran


# -- S-169-31 -----------------------------------------------------------------------------------------


def test_s169_31_status_is_a_moved_command_that_loads_neither_the_gate_nor_the_cli() -> None:
    assert commands.MOVED[("status",)] == "status"
    loaded = "sorted(m for m in ('shipmill.commands.gate', 'shipmill.cli') if m in sys.modules)"
    code = f"import sys; from shipmill.commands import status; print({loaded})"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


@pytest.mark.parametrize(
    ("rows", "sections", "code"),
    [
        ((FAILED, VERSION), {}, 1),  # a problem
        ((OPEN, VERSION), {}, 0),  # nothing: the pull request it names is not open any more
        ((OPEN, VERSION), {"shipmill": [{**VERSION, "state": "SHIPMILL_OUTDATED", "fix": "upgrade"}]}, 0),  # a notice
        ((OPEN, VERSION), {"sessions": ShipmillError("claude agents failed")}, 1),  # a check's error: STUCK
    ],
)
def test_s169_31_status_exits_1_exactly_when_something_waits_to_be_done(
    tmp_path: Path, rows: tuple[dict[str, object], ...], sections: dict[str, object], code: int
) -> None:
    root = checkout(tmp_path / "repo")
    reads = Reads(rows, sections)  # type: ignore[arg-type]
    ran = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--json")
    assert ran.code == code
    assert ran.answer["ok"] is True and ran.answer["command"] == "status"
    assert ran.answer["action"] is (code == 1)


def test_s169_31_a_check_that_fails_to_run_makes_the_verdict_stuck_and_the_report_goes_on(tmp_path: Path) -> None:
    """D-55: the sessions section's read fails; the picture is STUCK on its check, and still printed"""
    root = checkout(tmp_path / "repo")
    reads = Reads((OPEN, VERSION), {"sessions": ShipmillError("claude agents failed")})
    answer = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--json").answer
    assert answer["verdict"] == "STUCK" and answer["machinery"]["ok"] is False
    failed: dict[str, object] = {
        "kind": "sessions",
        "what": "the factory check sessions failed to run: claude agents failed",
        "fix": f"{cli_command()} factory",
        "refs": [],
        "retry_at": None,
    }
    assert failed in answer["machinery"]["problems"]


def test_s169_31_json_is_one_object_with_the_verdict_and_each_part(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    answer = shipmill(host(tmp_path, Reads()), "--repo", str(root), "status", "--json").answer
    assert set(answer) == {
        "ok",
        "command",
        "repo",
        "verdict",
        "summary",
        "action",
        "running",
        "waits_on_you",
        "waits_on_others",
        "next",
        "goals",
        "last_landed",
        "default_branch",
        "releases",
        "machinery",
        "complete",
        "unread",
        "skipped",
        "folded",
        "unplaced",
        "oldest_fact_at",
    }
    assert answer["verdict"] == "STUCK"
    assert answer["machinery"]["problems"] == [
        {
            "kind": "release",
            "what": f"the release run failed: {REPO} failed",
            "fix": "rerun it",
            "refs": [],
            "retry_at": None,
        }
    ]


def test_s169_31_text_is_the_heading_and_the_summary(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    issue = TriageRow(4, "NEW", "t", "", 2, 1, "agent", "triage")
    ran = shipmill(host(tmp_path, Reads(issues=(issue,))), "--repo", str(root), "status", "--text")
    lines = ran.out.splitlines()
    assert lines[0] == f"{REPO} ({URL}): STUCK"
    assert lines[1] == f"  the release run failed: {REPO} failed"
    assert f"    triage: {URL}/issues/4 (no gate takes work here: .github/shipmill.toml has no [agents])" in lines
    assert f"    problem: the release run failed: {REPO} failed" in lines
    assert "      fix: rerun it" in lines
    assert lines[-1] == "  oldest fact: 2026-10-07 12:00Z"


def test_s169_31_the_reads_pass_the_roles_and_no_bot_login_without_an_app(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    reads = Reads()
    shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--json")
    report, *sections = reads.asked
    assert (report.no_host, report.bot_login, report.role) == (True, None, ("maintainer=octocat",))
    assert [s.host for s in sections] == ["sessions", "shipmill"]
    (triaged,) = reads.triaged
    assert triaged.setup.bot_login is None and triaged.roles == ("maintainer=octocat",)


def test_s169_31_rows_gives_the_watchs_rows_alone_reading_no_gate(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    reads = Reads()
    ran = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--rows", "--text")
    assert ran.code == 1
    assert ran.out.splitlines()[0].split() == ["BOT_FAILED", REPO, "failed"]
    assert [a.no_host for a in reads.asked] == [False] and reads.triaged == [] and reads.gh == []
    assert shipmill(host(tmp_path, Reads()), "--repo", str(root), "status", "--rows").answer["command"] == "status"


@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (("--item", "12"), f"status --item is dropped (spec 161): run `{cli_command()} items show 12`"),
        (("--summary",), "status --summary is dropped (spec 161)"),
        (("--rows", "--json"), "--rows goes without --json"),
    ],
)
def test_s169_31_a_dropped_flag_is_refused_with_exit_2_before_any_read(
    tmp_path: Path, argv: tuple[str, ...], said: str
) -> None:
    reads = Reads()
    ran = shipmill(host(tmp_path, reads), "status", *argv)
    assert ran.code == 2
    refusal = ran.answer["refusals"][0]
    assert said in refusal["message"]
    assert reads.asked == [] and reads.gh == []


def test_s169_31_a_retired_key_is_refused_with_exit_2_naming_it(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=f'{NEEDED}[agents]\nprompt = "/t"\nplugin_update = "auto"\n')
    reads = Reads()
    ran = shipmill(host(tmp_path, reads), "--repo", str(root), "status")
    assert ran.code == 2
    assert "plugin_update" in json.dumps(ran.answer)
    assert reads.asked == [] and reads.gh == []


def test_s052_11_status_json_lists_the_refused_keys_of_origins_config(tmp_path: Path) -> None:
    """S-052-11: the object carries the refused keys of the config at origin/HEAD, as autonomy's does; a
    malformed [agents] sandbox is refused and the rest loads (O-10)"""
    refusing = NEEDED + '[agents]\nprompt = "/t"\nsandbox = "open"\n'
    root = checkout(tmp_path / "repo", config=None, origin=refusing)
    ran = shipmill(host(tmp_path, Reads((OPEN, VERSION))), "--repo", str(root), "status", "--limit", "all", "--json")
    (refused,) = [n for n in ran.answer["machinery"]["notices"] if "sandbox" in n["what"]]
    assert refused["what"].startswith("the config's ") and refused["fix"]


@pytest.mark.parametrize(
    ("note", "kept"),
    [
        ("kept open until: v2 ships", "v2 ships"),
        ("#4:open; kept open until: v2; then", "v2; then"),
        ("kept open until:  late", None),  # the condition starts with a visible character
        ("a; kept open until:  x; kept open until: y", "y"),
        ("not kept open until: x", None),  # the note's start, or after `; `
        ("", None),
    ],
)
def test_2266_the_kept_condition_is_the_notes_last_part_read_without_re(note: str, kept: str | None) -> None:
    """S-166-9: `domain` reads the kept note without `re`, as the old pattern read it"""
    from shipmill.domain.gate.triage_line import kept_of

    old = re.search(r"(?:^|; )kept open until: (?P<condition>\S.*)\Z", note, re.DOTALL)
    assert kept_of("TRIAGED", "opportunity", True, note) == kept == (None if old is None else old["condition"])
    assert kept_of("TRIAGED", "plan", True, note) is None


def test_s169_31_a_checkout_without_origin_head_is_refused_naming_the_fix(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo")
    git(root, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
    ran = shipmill(host(tmp_path, Reads()), "--repo", str(root), "status")
    assert ran.code == 2
    assert "remote set-head origin --auto" in json.dumps(ran.answer)


# -- #3237 ----------------------------------------------------------------------------------------------

BEHIND = NEEDED + '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "observe"\n'
AHEAD = NEEDED + '[agents]\nprompt = "/t"\n\n[autonomy]\nland = "act"\n'
PULLS = json.dumps(  # `gh pr list`'s answer with the one pull request OPEN names
    [
        {
            "number": 8,
            "title": "t",
            "isDraft": False,
            "mergeStateStatus": "CLEAN",
            "baseRefName": "main",
            "labels": [],
            "headRefName": "fix/8",
            "isCrossRepository": False,
        }
    ]
)


def test_3237_a_checkout_behind_origin_is_read_by_origins_config(tmp_path: Path) -> None:
    """The working tree has no config, so no gate would land; origin/HEAD's, a commit ahead, says land act: the
    open pull request is the gate's work by origin's, and the watch is given it too"""
    root = checkout(tmp_path / "repo", config=None, origin=AHEAD)
    assert not (root / ".github" / "shipmill.toml").exists()
    reads = Reads((OPEN, VERSION), pulls=PULLS)
    answer = shipmill(host(tmp_path, reads), "--repo", str(root), "status", "--json").answer
    behind: dict[str, object] = {
        "kind": "checkout",
        "what": "the checkout's main is 1 behind",
        "fix": f"git -C {root} pull --ff-only",
        "refs": [],
        "retry_at": None,
    }
    assert behind in answer["machinery"]["notices"]
    assert [(w["ref"], w["kind"]) for w in answer["next"]["items"]] == [(f"{REPO}#8", "land")]
    (config,) = reads.configs
    assert config is not None and config.settings.agents is not None


def test_3237_the_working_trees_config_is_never_read(tmp_path: Path) -> None:
    root = checkout(tmp_path / "repo", config=BEHIND, origin=AHEAD)
    (root / ".github" / "shipmill.toml").write_text('[agents]\nprompt = "/t"\nretired_key = 1\n', encoding="utf-8")
    ran = shipmill(host(tmp_path, Reads((OPEN, VERSION), pulls=PULLS)), "--repo", str(root), "status", "--json")
    assert [(w["ref"], w["kind"]) for w in ran.answer["next"]["items"]] == [(f"{REPO}#8", "land")]
