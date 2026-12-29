"""`shipmill review record` (specs 055, 075, 083, 118 and 171): the App's record of a review, which the
merge gate reads, and the skills that record the reviewed head with it. GitHub is `write_world`'s"""

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from shipmill.commands import decide_classify
from shipmill.commands.decide_classify import Reads
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.pull_change import PullChange
from shipmill.domain.gate.review_facts import GivenReview
from shipmill.domain.marks import review_marks
from shipmill.domain.marks.agent_marker import PAIR
from shipmill.host.git import Git
from shipmill.ops.change_zones import Pulls
from shipmill.ops.gate_review import record_of
from shipmill.policy.private_file import PRIVATE_FILE

from . import reviews
from .conftest import POLICY
from .moved_commands import command
from .moved_commands import text as text_of
from .test_area_record import FakeReads
from .test_earned_landing import BOUNDS, FILES, LEVELS, Pull, Rules, one
from .test_leaks import CLEAN, GITHUB_TOKEN, LEAKED, TERM
from .write_world import BOT, REPO, Answered, World, app_env, landed

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
RECORDS = json.loads((ROOT / "tests" / "fixtures" / "review_records.json").read_text(encoding="utf-8"))
COUNTED = ("confirmed", "rejected", "minor")
HEAD = "abcdef0123456789abcdef0123456789abcdef01"
OTHER = "0123456789abcdef0123456789abcdef01234567"
PULL = 7
WRITER = "reviewer-2"  # the recording session, which pushed no commit to the pull request
PUSHER = "implementer-1"  # the session whose trailer the pull request's commit carries
APP = 4242
AGENTS = f'\n[agents]\nprompt = "/t"\napp_id = {APP}\n'
HOST = '\n[agents]\nprompt = "/t"\nidentity = "host"\n'
URL = f"https://github.com/{REPO}/pull/{PULL}#pullrequestreview-"
PULLS = f"repos/{REPO}/pulls/{PULL}"
COUNTS = "confirmed=2,rejected=1,minor=0"
REPORT = "Verdict: MERGE\n\nNo findings.\n"
LANDING = (
    "landing: act",
    "checks: holds: check",
    "size: holds: 40 of at most 200 lines",
    "record: holds: no raised area",
    "kind: holds: no ceiling path",
)
SECTION = "## Landing\n\n" + "\n".join(f"- {line}" for line in LANDING)
END = f"{SECTION}\n\n{PAIR}"


@dataclass
class AtHead(Pull):
    """The pull request as `decide classify --pr` reads it, at head; failure raised instead"""

    head: str = HEAD
    failure: ShipmillError | None = None

    def pull_change(self, number: int) -> PullChange:
        if self.failure is not None:
            raise self.failure
        return replace(super().pull_change(number), head=self.head)


def pushed(*messages: str) -> str:
    """The pull request's commits, as gh prints them: another session's, then one of each message"""
    every = (f"Fix the thing\n\nShipmill-Session: {PUSHER}\n", *messages)
    rows = ({"sha": f"{at:07x}{OTHER[7:]}", "message": text} for at, text in enumerate(every))
    return "".join(f"{json.dumps(row)}\n" for row in rows)


def reviewing(
    tmp_path: Path,
    *,
    head: str = HEAD,
    commits: str | None = None,
    config: str = POLICY + AGENTS + LEVELS + BOUNDS,
    pulls: Pulls | None = None,
) -> World:
    """A world whose pull request is at head, with these commits, and earns the `LANDING`"""
    world = World.at(tmp_path, pull=True, config=config)
    for name, text in FILES.items():
        (world.root / name).parent.mkdir(parents=True, exist_ok=True)
        (world.root / name).write_text(text, encoding="utf-8")
    landed(world.root, config)
    world.environ |= app_env(world.root, world.home, APP)
    jq = "'.[] | {sha: .sha, message: .commit.message}'"
    world.replay.state["reads"] = {
        f"api {PULLS}": json.dumps({"number": PULL, "head": {"sha": head}}),
        f"api --paginate '{PULLS}/commits?per_page=100' --jq {jq}": pushed() if commits is None else commits,
    }
    read = Reads(pulls or AtHead((one(),)), FakeReads(), Rules())
    world.given["review_record"] = {"reads": lambda root: read}
    return world


def record(
    world: World,
    verdict: str = "merge",
    findings: str | None = None,
    *,
    head: str = HEAD,
    writer: str = WRITER,
    report: str = REPORT,
    text: bool = False,
) -> Answered:
    """`review record` run on the world's pull request"""
    file = world.home / "report.md"
    file.write_text(report, encoding="utf-8")
    given = ["--head", head, "--verdict", verdict, f"--writer={writer}", "--body-file", str(file)]
    counted = [] if findings is None else ["--findings", findings]
    return world.run("review", "record", str(PULL), *given, *counted, *(["--text"] if text else []))


def posted(world: World) -> list[str]:
    """The text of each review on the pull request"""
    return [review["body"] for review in world.replay.state["reviews"].get(str(PULL), [])]


def body(
    verdict: str,
    counts: tuple[int, int, int] | None = None,
    writer: str = WRITER,
    report: str = REPORT.strip(),
) -> str:
    """The review of a record, from its opening pairs to the agent marker"""
    return "\n\n".join(part for part in (reviews.pairs(verdict, counts, writer), report, END) if part)


def asked(world: World) -> list[str]:
    """The routes read or written of the pull request, in order"""
    calls = [next((word for word in call if word.startswith(PULLS)), "") for call in world.replay.state["calls"]]
    return [call.removeprefix(PULLS).partition("?")[0] for call in calls if call]


def refused(done: Answered) -> list[tuple[str, str | None]]:
    """Each refusal's code and rule"""
    assert done.code == 2, done
    return [(found["code"], found["rule"]) for found in done.json["refusals"]]


def said(done: Answered) -> str:
    return "; ".join(found["message"] for found in done.json["refusals"])


# --- the record -------------------------------------------------------------------------------------


# proves: S-171-31, S-055-16, S-083-11, S-118-8
def test_s055_16_the_app_posts_a_comment_review_of_the_head(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    done = record(world, head=HEAD.upper())
    assert done.code == 0
    found = done.json
    url = found["review"]
    assert url.startswith(URL) and found == {
        "ok": True,
        "command": "review record",
        "item": f"{REPO}#{PULL}",
        "head": HEAD,
        "verdict": "merge",
        "review": url,
        "already": False,
    }
    [write] = world.replay.writes
    assert (write["method"], write["target"]) == ("POST", f"{PULLS}/reviews")
    assert write["body"] == {"event": "COMMENT", "commit_id": HEAD, "body": body("merge")}
    assert asked(world) == ["", "/commits", "/reviews", "/reviews"]
    assert record(reviewing(tmp_path / "text"), text=True).out == f"recorded merge for #{PULL} at {HEAD}\n"


# proves: S-075-4, S-075-6, S-118-8
def by_app(body: str) -> GivenReview:
    return GivenReview("COMMENTED", BOT, True, "NONE", body, None, None)


@pytest.mark.parametrize(
    ("verdict", "findings", "counts"),
    [
        ("merge", None, None),
        ("refuse", None, None),
        ("refuse", COUNTS, (2, 1, 0)),
        ("refuse", "minor=0,confirmed=2,rejected=1", (2, 1, 0)),  # the pair's keys keep one order
        ("merge", "confirmed=0,rejected=2,minor=1", (0, 2, 1)),  # a refusal the second look overturned
    ],
)
@pytest.mark.parametrize("report", [REPORT, "\n"])
def test_s075_4_the_counts_follow_the_verdict_and_the_merge_gate_reads_both(
    tmp_path: Path, verdict: str, findings: str | None, counts: tuple[int, int, int] | None, report: str
) -> None:
    world = reviewing(tmp_path)
    assert record(world, verdict, findings, report=report).code == 0
    [text] = posted(world)
    assert text == body(verdict, counts, report=report.strip())
    assert record_of(by_app(text), BOT) == verdict
    found = review_marks.read(text)
    assert found is not None and (found.findings and found.findings.confirmed) == (counts and counts[0])


def test_s118_6_a_session_id_of_64_characters_in_any_case_is_kept_in_lowercase(tmp_path: Path) -> None:
    world, writer = reviewing(tmp_path), "AB-" + "c" * 61
    assert record(world, writer=writer).code == 0
    assert posted(world) == [body("merge", writer=writer.lower())]


# proves: S-171-31
@pytest.mark.parametrize("kept", RECORDS, ids=lambda kept: kept["url"].rpartition("-")[2])
def test_s171_31_a_stored_record_reads_as_the_release_read_it(kept: dict[str, Any]) -> None:
    """Reviews on GitHub, `read` what 0.409.0's `review_marks` made of each: two posted since that
    release, a merge with no findings, a refusal, and one written before spec 160, which is no record"""
    found = review_marks.read(kept["body"])
    counts = None if found is None or found.findings is None else [getattr(found.findings, k) for k in COUNTED]
    assert (None if found is None else [found.verdict, counts, found.writer]) == kept["read"]
    assert record_of(by_app(kept["body"]), BOT) == (None if found is None else found.verdict)


# --- a rerun ----------------------------------------------------------------------------------------


# proves: S-171-31, S-171-3
def test_s171_31_a_rerun_after_a_lost_answer_finds_the_review(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    world.fail(0, "gh: Bad gateway (HTTP 502)", landed=True)
    lost = record(world)
    assert refused(lost) == [("FAILED", None)] and lost.json["written"] == []
    assert "may have gone through" in said(lost) and "run the same command again" in lost.json["refusals"][0]["fix"]
    again = record(world)
    assert (again.json["already"], again.json["review"][: len(URL)], len(posted(world))) == (True, URL, 1)
    assert record(world, text=True).out.startswith(f"already recorded merge for #{PULL} at {HEAD}: {URL}")


# proves: S-171-5
def test_s171_31_the_items_cached_row_stays_after_a_review(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    world.seed()
    before = world.row()
    assert record(world).code == 0
    assert before is not None and world.row() == before


def test_s171_31_only_the_apps_newest_record_of_the_head_is_the_same_review(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    record(world)
    held = world.replay.state["reviews"][str(PULL)]
    held.append({**held[0], "user": {"login": "someone"}, "body": "Looks fine."})  # a person's review is no record
    assert record(world).json["already"]
    assert not record(world, report="Another look.").json["already"]
    assert not record(world, writer="reviewer-3").json["already"]
    assert not record(world, "refuse").json["already"]
    assert not record(world).json["already"]  # the newest record is the refusal
    held[-1]["commit_id"] = OTHER
    assert not record(world).json["already"]


def test_s171_31_a_record_whose_landing_differs_is_no_rerun(tmp_path: Path) -> None:
    """The landing is the record's too (S-083-11): one an earlier run wrote by other levels is posted again"""
    world = reviewing(tmp_path)
    record(world)
    held = world.replay.state["reviews"][str(PULL)]
    held[0]["body"] = held[0]["body"].replace("- landing: act", "- landing: none, no zone detected")
    again = record(world)
    assert (again.json["already"], len(posted(world))) == (False, 2)
    assert posted(world)[-1].endswith(f"\n\n{END}")
    assert record(world).json["already"]


def test_s171_31_a_write_github_refused_is_no_partial_and_an_unreadable_answer_names_the_item(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    world.fail(0, "gh: Unprocessable (HTTP 422)")
    done = record(world)
    assert refused(done) == [("FAILED", None)] and "HTTP 422" in said(done) and "written" not in done.json


# --- refused before a write -------------------------------------------------------------------------

BAD_HEAD, BAD_FINDINGS = ("BAD_ARGUMENTS", "S-055-16"), ("BAD_ARGUMENTS", "S-075-5")


@pytest.mark.parametrize("head", ["abcdef0", HEAD[:39], HEAD + "0", "g" * 40, f" {HEAD}", ""])
def test_s055_16_a_head_that_isnt_40_hex_characters_is_refused_before_any_read(tmp_path: Path, head: str) -> None:
    world = reviewing(tmp_path)
    done = record(world, head=head)
    assert refused(done) == [BAD_HEAD] and "40 hex characters" in said(done)
    assert world.replay.state["calls"] == []


@pytest.mark.parametrize("writer", ["", "a" * 65, "has space", "under_score", "dot.ted", "ümlaut", " r-2", "r-2\n"])
def test_s118_6_a_writer_that_is_no_session_id_is_refused_before_any_read(tmp_path: Path, writer: str) -> None:
    world = reviewing(tmp_path)
    done = record(world, writer=writer)
    assert refused(done) == [("BAD_ARGUMENTS", "S-118-6")]
    assert "--writer is the recording session's id, letters, digits, and dashes of 1 to 64" in said(done)
    assert world.replay.state["calls"] == []


@pytest.mark.parametrize(
    ("findings", "says"),
    [
        ("confirmed=2,rejected=1", "lacks minor"),
        ("confirmed=2", "lacks rejected, minor"),
        ("", "'' in '' is not key=N"),
        (f"{COUNTS},confirmed=1", "confirmed is given twice"),
        (f"{COUNTS},major=1", "'major' .* is not one of confirmed, rejected, minor"),
        ("confirmed=2,rejected=1,Minor=0", "'Minor' .* is not one of"),
        ("confirmed=2,rejected=-1,minor=0", "rejected='-1' .* is not a whole number of 0 or more"),
        ("confirmed=2,rejected=one,minor=0", "rejected='one' .* is not a whole number"),
        ("confirmed=2,rejected=1.5,minor=0", "rejected='1.5' .* is not a whole number"),
        ("confirmed=2,rejected=,minor=0", "rejected='' .* is not a whole number"),
        ("confirmed=2,rejected=1,minor= 0", "minor=' 0' .* is not a whole number"),
        ("confirmed=2,rejected=1,minor=٣", "minor='٣' .* is not a whole number"),
        ("confirmed=2 rejected=1 minor=0", "confirmed='2 rejected=1 minor=0' .* is not a whole number"),
        (f"{COUNTS},", "'' in .* is not key=N"),
        ("confirmed:2,rejected=1,minor=0", "'confirmed:2' in .* is not key=N"),
        ("confirmed=0,rejected=2,minor=1", "confirmed no finding, so record --verdict merge"),
    ],
)
def test_s075_5_bad_findings_are_refused_before_any_read(tmp_path: Path, findings: str, says: str) -> None:
    world = reviewing(tmp_path)
    done = record(world, "refuse", findings)
    assert refused(done) == [BAD_FINDINGS] and re.search(says, said(done)), done
    assert world.replay.state["calls"] == []


def test_s171_2_every_broken_argument_is_in_one_refusal(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    pair = "\n\nWaits on #7.\n<!-- shipmill:waits-on item=#7 -->\n<!-- shipmill:review verdict=maybe -->\n"
    done = record(world, "merge", "confirmed=1,rejected=0,minor=0", head="abc", writer="a b", report=REPORT + pair)
    assert refused(done) == [
        BAD_HEAD,
        ("BAD_ARGUMENTS", "S-118-6"),
        BAD_FINDINGS,
        ("WRITER_BY_OPERATION", "S-160-3"),
        ("MARKER_MALFORMED", "S-160-7"),
    ]
    assert "a confirmed finding refuses, so record --verdict refuse" in said(done)
    assert "line 7, `waits-on`" in said(done) and "line 8, " in said(done)
    assert world.replay.state["calls"] == []


@pytest.mark.parametrize("missing", ["--head", "--verdict", "--writer", "--body-file"])
def test_s118_6_each_option_is_required_and_a_verdict_is_merge_or_refuse(tmp_path: Path, missing: str) -> None:
    world = reviewing(tmp_path)
    given = {"--head": HEAD, "--verdict": "merge", "--writer": WRITER, "--body-file": "none.md"}
    argv = [word for name, value in given.items() if name != missing for word in (name, value)]
    assert missing in said(world.run("review", "record", "7", *argv))
    whole = [word for item in given.items() for word in item]
    assert "--body-file none.md can't be read" in said(world.run("review", "record", "7", *whole))
    approve = ["approve" if word == "merge" else word for word in whole]
    assert "invalid choice: 'approve'" in said(world.run("review", "record", "7", *approve))
    assert world.replay.state["calls"] == []


@pytest.mark.parametrize("agents", ["", '\n[agents]\nprompt = "/t"\n', HOST])
def test_s055_16_without_app_id_it_is_refused_even_as_the_host(tmp_path: Path, agents: str) -> None:
    world = reviewing(tmp_path, config=POLICY + agents)
    done = record(world)
    assert refused(done) == [("APP_ALONE", "S-055-16")] and "[agents] app_id" in said(done)
    assert world.replay.state["calls"] == []


def test_s055_16_without_the_apps_key_nothing_is_read(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    Path(world.environ["SHIPMILL_APP_KEY"]).unlink()
    assert "no App private key at" in said(record(world))
    assert world.replay.state["calls"] == []


def test_s055_16_a_head_that_isnt_the_current_one_writes_nothing(tmp_path: Path) -> None:
    world = reviewing(tmp_path, head=OTHER)
    done = record(world)
    assert refused(done) == [("HEAD_MOVED", "S-055-16")]
    assert f"--head {HEAD} is not #{PULL}'s current head, {OTHER}" in said(done)
    assert (asked(world), world.steps) == ([""], [])


# proves: S-118-7
@pytest.mark.parametrize("verdict", ["merge", "refuse"])
@pytest.mark.parametrize(
    ("writer", "trailer"),
    [
        (WRITER, f"Shipmill-Session: {WRITER}"),
        (WRITER.upper(), f"Shipmill-Session: {WRITER}"),
        (WRITER, f"shipmill-session: {WRITER.upper()}"),
        (WRITER, f"  Shipmill-Session:{WRITER}  "),
    ],
)
def test_s118_7_a_writer_a_commit_names_writes_nothing(tmp_path: Path, verdict: str, writer: str, trailer: str) -> None:
    world = reviewing(tmp_path, commits=pushed(f"Fix the review\n\nShipmill-Session: {PUSHER}\n{trailer}\n"))
    done = record(world, verdict, writer=writer)
    assert refused(done) == [("REVIEWER_PUSHED", "S-118-7")]
    assert f"session {WRITER} pushed commit 0000001 to #{PULL}, so its review is another session's" in said(done)
    assert (asked(world), world.steps) == (["", "/commits"], [])


@pytest.mark.parametrize(
    "message",
    [
        f"Mention Shipmill-Session: {WRITER} inside a line",
        f"Shipmill-Session: {WRITER}2",
        f"Shipmill-Session: x{WRITER}",
        f"Shipmill-Session-Old: {WRITER}",
        f"Reviewed-by: {WRITER}",
    ],
)
def test_s118_7_only_a_whole_trailer_line_naming_the_writer_refuses(tmp_path: Path, message: str) -> None:
    world = reviewing(tmp_path, commits=pushed(f"Subject\n\n{message}\n"))
    assert (record(world).code, len(posted(world))) == (0, 1)


def test_s118_7_commits_that_may_be_cut_or_cant_be_read_write_nothing(tmp_path: Path) -> None:
    done = record(cut := reviewing(tmp_path / "cut", commits=pushed(*["Step"] * 249)))
    assert refused(done) == [("COMMITS_UNREAD", "S-118-13")]
    assert f"#{PULL} lists 250 commits, GitHub's cap, so the list may be cut" in said(done)
    whole = reviewing(tmp_path / "whole", commits=pushed(*["Step"] * 248))
    assert record(whole).code == 0
    broken = reviewing(tmp_path / "broken", commits='{"sha": null, "message": "x"}\n')
    assert "commits?per_page=100 answered something else than its sha, message" in said(record(broken))
    failing = reviewing(tmp_path / "failing")
    failing.replay.state["reads"].popitem()  # the commits, read last
    assert "exited 1" in said(record(failing))
    assert [*cut.steps, *broken.steps, *failing.steps] == []


# proves: S-081-12
def test_s081_12_a_leak_in_the_report_is_refused_before_the_pull_request_is_read(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    private = world.home / PRIVATE_FILE
    private.parent.mkdir(parents=True, exist_ok=True)
    private.write_text(f'terms = ["{TERM}"]\n', encoding="utf-8")
    for text in (LEAKED, GITHUB_TOKEN):
        done = record(world, report=f"Verdict: MERGE\n\n{text}\n")
        assert refused(done) == [("LEAK", "D-94")] and TERM not in done.out and GITHUB_TOKEN not in done.out
    assert (asked(world), world.steps) == ([], [])
    assert record(world, report=f"Verdict: MERGE\n\n{CLEAN}\n").code == 0


# --- S-083-11: the landing `decide classify --pr` gives at the head -----------------------------------


def test_s083_11_the_landing_is_the_lines_decide_classify_prints(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    assert record(world).code == 0
    given = world.given["review_record"]
    shown = command(decide_classify, "--repo", str(world.root), "--pr", str(PULL), "--text", **given)
    assert tuple(text_of(shown).splitlines()[-len(LANDING) :]) == LANDING
    assert posted(world)[0].endswith(f"\n\n{END}")


def test_s171_9_a_stray_key_on_the_default_branch_stops_no_review_record(tmp_path: Path) -> None:
    """Spec 171 section 5: the record reads the landing as `decide classify` does, so a key shipmill
    dropped leaves the review recorded"""
    stray = AGENTS.replace("[agents]\n", "[agents]\nstate_labels = true\n", 1)
    world = reviewing(tmp_path, config=POLICY + stray + LEVELS + BOUNDS)
    assert record(world).code == 0
    assert posted(world)[0].endswith(f"\n\n{END}")


@pytest.mark.parametrize(
    ("pulls", "code", "says"),
    [
        (AtHead(head=OTHER), ("HEAD_MOVED", "S-055-16"), f"--head {HEAD} is not #{PULL}'s current head, {OTHER}"),
        (AtHead(failure=ShipmillError("gh api failed: HTTP 502")), ("FAILED", None), "HTTP 502"),
    ],
)
def test_s083_11_a_landing_that_cant_be_read_at_the_head_writes_nothing(
    tmp_path: Path, pulls: AtHead, code: tuple[str, str | None], says: str
) -> None:
    world = reviewing(tmp_path, pulls=pulls)
    done = record(world)
    assert refused(done) == [code] and says in said(done)
    assert (asked(world), world.steps) == (["", "/commits"], [])


def test_s083_11_a_base_that_cant_be_read_writes_nothing(tmp_path: Path) -> None:
    world = reviewing(tmp_path)
    Git(world.root).run("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
    assert "origin/HEAD is not in" in said(record(world))
    assert world.steps == []


# --- S-055-18: the skills read the answer and record the reviewed head ------------------------------


def folded(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_s055_18_the_landing_skills_name_no_maintainer_accepted() -> None:
    for path in (
        SKILLS / "github-pr-triage" / "SKILL.md",
        SKILLS / "github-pr-triage" / "references" / "landing.md",
        SKILLS / "github-issue-triage" / "references" / "needs-decision.md",
    ):
        assert "--maintainer-accepted" not in path.read_text(encoding="utf-8"), path


def test_s055_18_the_reviewer_reports_its_head_and_landing_records_it() -> None:
    brief = folded(SKILLS / "github-pr-triage" / "references" / "reviewer-brief.md")
    assert "the HEAD SHA of review-{N}-{session8}, the head you reviewed" in brief
    assert "shipmill review record" in brief
    landing = folded(SKILLS / "github-pr-triage" / "references" / "landing.md")
    # S-118: the command names its writer
    assert (
        "review record <n> --head <reviewed head> --verdict merge|refuse --writer <session id> --body-file" in landing
    )
    assert "UNREVIEWED" in landing and "exit 9" in landing
    skill = folded(SKILLS / "github-pr-triage" / "SKILL.md")
    assert "Exit 9 (UNREVIEWED)" in skill and "the pinned CLI's `review record --writer <session id>`" in skill
    assert "Record the reviewed head." in skill and "(references/landing.md#recording-the-review)" in skill


def section(path: Path, heading: str) -> str:
    """The folded text under a heading line, up to the next heading of its level or above, fences skipped"""
    level = len(heading) - len(heading.lstrip("#"))
    lines = path.read_text(encoding="utf-8").splitlines()
    start = lines.index(heading)
    fenced = False
    end = len(lines)
    for at in range(start + 1, len(lines)):
        line = lines[at]
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(rf"#{{1,{level}}} ", line):
            end = at
            break
    return " ".join(" ".join(lines[start:end]).split())


BRIEF = SKILLS / "github-pr-triage" / "references" / "reviewer-brief.md"


# proves: S-083-13
def test_the_who_decides_docs_name_the_earned_level_and_landing_names_the_section() -> None:
    for path in (ROOT / "docs" / "flow.md", SKILLS / "github-issue-triage" / "references" / "needs-decision.md"):
        who = section(path, "## Who decides")
        assert "`area-record`" in who, path
        assert "`[decisions.earned]`" in who and "`protected` and `security`" in who, path
        for name in ("checks", "size", "record", "kind"):
            assert f"`{name}` (" in who, (path, name)
        assert "three ceiling kinds" in who, path
        for kind in ("controls", "infrastructure", "dependencies"):
            assert f"`{kind}` (" in who, (path, kind)
    landing = section(SKILLS / "github-pr-triage" / "references" / "landing.md", "## Recording the review")
    assert "a `## Landing` section: the landing level and one line per piece of evidence" in landing
    assert "`decide classify --pr <n>` gives at the recorded head" in landing
    assert "that classify fails" in landing


def test_s075_1_the_open_pr_report_lists_each_unfixed_finding_with_an_id() -> None:
    open_pr = section(BRIEF, "## Open PR")
    assert "each finding you did not fix as `F-1`, `F-2`, and so on" in open_pr
    assert "its file and line, the claim in one sentence, and `blocking` when the verdict stands on it or `nit`" in (
        open_pr
    )
    assert "A REFUSE names at least one blocking finding" in open_pr
    assert "a report whose REFUSE names none is sent back to you" in open_pr


def test_s075_2_the_verify_a_refusal_brief_marks_each_finding_by_the_code() -> None:
    verify = section(BRIEF, "## Verify a refusal")
    assert 'a fresh agent (`subagent_type: shipmill:worker`, `isolation: "worktree"`)' in verify
    assert "never the first reviewer and never the landing session itself" in verify
    assert "the PR, the reviewed head, and each blocking finding's id, file and line, and claim" in verify
    assert "never the first reviewer's verdict or the rest of its report" in verify
    assert "{reviewed_head}" in verify and "{findings:" in verify
    assert "Do NOT push, comment on GitHub, merge, or fix anything." in verify
    assert "`confirmed`, with the failure scenario" in verify
    assert "`rejected`, with the file and line of the code that already handles it" in verify
    assert "`minor`, with one line saying why it is real and doesn't block: a note" in verify
    assert "mark it `minor` with the note starting `unproven:`" in verify
    assert "Save a security finding" in verify and "mark it `confirmed`, with what you could not rule out" in verify
    # The brief the agent receives names no verdict
    fence = verify[verify.index("```text") :]
    assert "REFUSE" not in fence and "verdict" not in fence


def test_s075_3_the_landing_session_verifies_a_refusal_before_recording_it() -> None:
    step = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 3. Verify each reviewer's report")
    assert "A reviewer's REFUSE is verified before it is recorded or handed back" in step
    assert "(references/reviewer-brief.md#verify-a-refusal)" in step
    assert "a fresh agent, neither the first reviewer nor this landing session" in step
    assert "in the foreground in a headless session" in step
    assert "the verdict is REFUSE only when at least one finding is `confirmed`" in step
    assert 'followed by a "Second look" part, one line per `F-n`' in step
    assert "The handback names only confirmed findings, each with its failure scenario" in step


def test_3654_a_headless_session_lands_while_its_reviewers_run_and_keeps_its_turn() -> None:
    step = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 2. Review")
    assert "`run_in_background: false`" not in step
    rule = step[step.index("- **Headless, keep landing while the reviewers run.**") :]
    rule = rule[: rule.index(" - **Launch from the repo's root.**")]
    assert "`run_in_background: true`" in rule
    assert "Never end the turn while a reviewer runs" in rule and "(#246)" in rule
    assert "Record each review when its notice arrives" in rule
    assert "never rebase or push to a pull request whose reviewer still runs" in rule
    # Each wait ends inside Bash's 10-minute limit, so the session reads its notices and still holds its turn
    found = re.findall(r"(?:--wait --timeout |time\.sleep\()(\d+)", rule)
    assert len(found) == 2 and all(int(seconds) < 600 for seconds in found)
    assert "`timeout: 600000`" in rule
    # What stalled or ended a literal reader's pass: a review's branch still held, a check that never runs
    assert "`review-<N>-<session8>-2` as the branch in its brief" in rule
    assert "a `no checks: none ran` line never clears by waiting" in rule
    assert "skipping one under review" in rule and "start another wait when one did" in rule


def test_s075_9_landing_records_the_counts_and_the_retro_reads_them() -> None:
    landing = section(SKILLS / "github-pr-triage" / "references" / "landing.md", "## Recording the review")
    assert "--findings confirmed=N,rejected=N,minor=N --body-file <report>" in landing
    assert "A refusal is recorded only after the second look" in landing
    watch = folded(SKILLS / "github-ship-watch" / "SKILL.md")
    gather = watch[watch.index("1. Gather: `shipmill script retro gather") : watch.index(" 2. Recurring findings")]
    assert "also pass `--reviews`" in gather


def test_the_pr_triage_skill_leaves_no_detached_worktree_for_the_prune() -> None:
    """The prune keeps a detached worktree forever (S-002-4) and finds a landed pull request by a
    branch named for it (D-91), so a worktree the skill may leave behind holds such a branch (#1513)"""
    verify = section(BRIEF, "## Verify a refusal")
    assert "--detach" not in verify
    assert (
        "`git fetch origin pull/{N}/head`, then `git checkout -B review-{N}-{session8}-verify {reviewed_head}`"
        in verify
    )
    assert "`git branch --set-upstream-to=origin/{head_branch} review-{N}-{session8}-verify`" in verify
    landing = folded(SKILLS / "github-pr-triage" / "references" / "landing.md")
    assert "--detach" not in landing
    assert "`git checkout -B land-<child>-<session8> origin/<default>`" in landing
    assert "`git worktree add -B land-<N>-<session8> tmp/wt-land-<N>-<session8> <ref>`" in landing
    step = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 7. Clean up")
    assert "holds a branch named for its pull request" in step and "never a detached HEAD" in step
    three = section(SKILLS / "github-pr-triage" / "SKILL.md", "### 3. Verify each reviewer's report")
    assert "`{head_branch}`" in three


def test_2875_each_session_fetches_into_its_own_branch() -> None:
    """A later session on the same pull request failed to fetch into `review-{N}`, which an earlier
    session's worktree still held, so the branches carry the session's first 8 id characters"""
    brief = BRIEF.read_text(encoding="utf-8")
    assert "`git fetch origin pull/{N}/head:review-{N}-{session8}`" in brief
    assert "`{session8}`: the first 8 characters of the session's id" in brief
    for path in (
        BRIEF,
        SKILLS / "github-pr-triage" / "SKILL.md",
        SKILLS / "github-pr-triage" / "references" / "landing.md",
    ):
        text = path.read_text(encoding="utf-8")
        assert re.search(r"review-(\{N\}|<N>|<n>)(?!-(\{session8\}|<session8>))", text) is None, path
        assert re.search(r"land-(<N>|<child>)(?!-<session8>)", text) is None, path


def test_s055_18_the_implementer_opens_the_pr_with_its_plan_in_the_body() -> None:
    brief = folded(SKILLS / "github-issue-triage" / "references" / "implementer-brief.md")
    assert "the body the PR is opened with" in brief
