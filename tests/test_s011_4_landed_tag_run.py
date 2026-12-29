"""#2393, S-011-4 as amended, on review of #3769: a version tag is the failed release run's own when land made
its release commit on the run's head commit (the tag's commit's first parent is the run's head SHA), never by
the order runs started in or their clocks; and the landed fix names the lane's environment deploys, in land's
order"""

import dataclasses
import datetime as dt
import json
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from shipmill.commands import state_watch
from shipmill.domain.gate import watch_tiers
from shipmill.domain.gate.watch_facts import Job, Run, Tag, WatchRefused
from shipmill.domain.gate.watch_row import WatchRow, made
from shipmill.domain.gate.watch_tiers import LandedReads, LandSteps
from shipmill.forge import watch_reads
from shipmill.policy.settings import load

NOW = dt.datetime(2026, 12, 28, 12, 0, tzinfo=dt.UTC)
GRACE = dt.timedelta(minutes=20)
REPO = "o/r"
HEAD_A = "a" * 40  # the head commit of run A, which tagged v0.259.0
HEAD_B = "b" * 40  # the head commit of run B, a newer run started by a merge to main
RELEASE_A = "c" * 40  # A's release commit, made on HEAD_A: land's push of it to main starts a run on it
LEAD = "v0.259.0 is on origin already, so land refuses a rerun of run 60; finish the release instead: "
TAIL = "gh run view 60 --log-failed -R o/r shows where land stopped"
AFTER = "once v0.259.0 is published, gh workflow run move-major-tag.yml --ref main -f tag=v0.259.0 -R o/r"
DEPLOY = "gh workflow run deploy.yml --ref v0.259.0 -f tag=v0.259.0 -f environment=github-pages -R o/r"
STEPS = LandSteps("main", ("app 0.259.0", False), ("publish.yml",), ("move-major-tag.yml",))
DEPLOYING = LandSteps(
    "main", ("app 0.259.0", False), ("publish.yml",), ("move-major-tag.yml",), (("github-pages", "deploy.yml"),)
)


def run(status: str, conclusion: str, minutes_ago: float) -> Run:
    return Run(
        status,
        conclusion,
        NOW - dt.timedelta(minutes=minutes_ago),
        f"https://github.com/o/r/actions/runs/{int(minutes_ago)}",
    )


def land_failed(head: str) -> list[Job]:
    """A release run's jobs, land failed, each carrying the run's head commit as GitHub's jobs read does"""
    return [
        Job("prepare / prepare", "completed", None, "success", head),
        Job("ci / test", "completed", None, "success", head),
        Job("land / land", "completed", None, "failure", head),
    ]


def ci_failed(head: str) -> list[Job]:
    """A release run whose CI failed: land ran (if: always()) and refused, and never tagged"""
    return [
        Job("prepare / prepare", "completed", None, "success", head),
        Job("ci / test", "completed", None, "failure", head),
        Job("land / land", "completed", None, "failure", head),
    ]


A_FAILED = run("completed", "failure", 60)
TAG_A = Tag("v0.259.0", NOW - dt.timedelta(minutes=30), HEAD_A)


def reads(
    tags: Sequence[Tag] = (TAG_A,),
    jobs: list[Job] | None = None,
    publish: Mapping[str, WatchRow] | None = None,
    released: bool = True,
    steps: LandSteps | None = STEPS,
    asked: list[str] | None = None,
) -> LandedReads:
    said = [] if asked is None else asked

    def noted[T](what: str, value: T) -> Callable[[object], T]:
        def read(arg: object) -> T:
            said.append(f"{what} {arg}")
            return value

        return read

    return LandedReads(
        tags,
        {} if publish is None else publish,
        noted("jobs", jobs),
        noted("released", released),
        noted("runs_on", []),
        noted("steps", steps),
    )


def fix(landed: LandedReads, runs: list[Run], failed: Run = A_FAILED) -> str | None:
    [row] = watch_tiers.bot_rows(runs, None, NOW, GRACE, "release.yml", REPO, landed)
    assert (row.state, row.detail) == ("BOT_FAILED", f"failure: {failed.url}")
    return row.fix


def test_s011_4_a_tag_is_the_runs_whose_head_its_release_commit_was_made_on() -> None:
    """Run A started, a merge to main started run B during A's CI, then A's land tagged and failed: the tag is
    A's by its release commit's parent, so A gets the landed fix, not the rerun land refuses"""
    b_running = run("in_progress", "", 45)  # started before A's tag, still running
    asked: list[str] = []
    got = fix(reads(jobs=land_failed(HEAD_A), asked=asked), [b_running, A_FAILED])
    assert got == LEAD + "; ".join(["gh workflow run publish.yml --ref main -f tag=v0.259.0 -R o/r", AFTER, TAIL])
    assert asked[0] == "jobs 60"


def test_s011_4_clock_skew_never_moves_a_tag_to_the_run_lands_push_started() -> None:
    """Land's push of the release commit starts a run about 2 s after the tag; a runner clock a few seconds
    ahead dates the tag after that run started. The tag still is A's: that run's head is the release commit,
    not the commit it was made on"""
    tagged = NOW - dt.timedelta(minutes=30)
    pushed = Run("in_progress", "", tagged - dt.timedelta(seconds=3), "https://github.com/o/r/actions/runs/29")
    got = fix(reads(tags=(Tag("v0.259.0", tagged, HEAD_A),), jobs=land_failed(HEAD_A)), [pushed, A_FAILED])
    assert got is not None and got.startswith(LEAD)
    # and a tag dated a few seconds before the run started, by a runner clock behind GitHub's, is still read
    early = Tag("v0.259.0", A_FAILED.created - dt.timedelta(seconds=5), HEAD_A)
    got = fix(reads(tags=(early,), jobs=land_failed(HEAD_A)), [A_FAILED])
    assert got is not None and got.startswith(LEAD)
    # the run land's push started, failed, never takes A's tag: its head is the release commit
    pushed_failed = Run(
        "completed", "failure", tagged + dt.timedelta(seconds=2), "https://github.com/o/r/actions/runs/7"
    )
    landed = reads(jobs=land_failed(RELEASE_A))
    assert fix(landed, [pushed_failed, A_FAILED], pushed_failed) == "gh run rerun 7 --failed -R o/r"


def test_s011_4_a_newer_run_that_failed_in_ci_keeps_its_own_rerun() -> None:
    """Run B started during A's CI and failed in its own CI without tagging; A tagged v0.259.0 after B started.
    B keeps its rerun: the tag is A's by its parent, never B's by start order, and nothing more is read"""
    b_failed = run("completed", "failure", 50)
    a_done = run("completed", "success", 70)
    tag = Tag("v0.259.0", NOW - dt.timedelta(minutes=30), HEAD_A)
    asked: list[str] = []
    got = fix(reads(tags=(tag,), jobs=ci_failed(HEAD_B), asked=asked), [b_failed, a_done], b_failed)
    assert got == "gh run rerun 50 --failed -R o/r"
    assert asked == ["jobs 50"]  # only the jobs, which carry B's head; no release or publish read


def test_s011_4_a_run_whose_land_never_ran_keeps_its_rerun_on_a_shared_head() -> None:
    """Two runs on one head commit, as a workflow_dispatch beside a push or a second dispatch makes: the older
    tagged v0.259.0 and passed, the newer failed before its land ran (prepare failed, or CI did and land's job
    was skipped). The newer one pushed no tag, so it keeps its rerun though its head is the tag's parent"""
    newer = run("completed", "failure", 50)
    a_done = run("completed", "success", 70)
    tag = Tag("v0.259.0", NOW - dt.timedelta(minutes=30), HEAD_A)
    prepare_failed = [
        Job("prepare / prepare", "completed", None, "failure", HEAD_A),
        Job("land", "completed", None, "skipped", HEAD_A),
    ]
    assert fix(reads(tags=(tag,), jobs=prepare_failed), [newer, a_done], newer) == "gh run rerun 50 --failed -R o/r"
    ci_red = [
        Job("prepare / prepare", "completed", None, "success", HEAD_A),
        Job("ci / test", "completed", None, "failure", HEAD_A),
        Job("land / land", "completed", None, "skipped", HEAD_A),
    ]
    assert fix(reads(tags=(tag,), jobs=ci_red), [newer, a_done], newer) == "gh run rerun 50 --failed -R o/r"


def test_s011_4_a_tag_older_than_the_run_reads_nothing() -> None:
    """G-15: a failed run with no tag created since it started keeps the rerun and reads no job"""
    old = Tag("v0.258.0", NOW - dt.timedelta(minutes=400), "d" * 40)
    asked: list[str] = []
    assert fix(reads(tags=(old,), asked=asked), [A_FAILED]) == "gh run rerun 60 --failed -R o/r"
    assert asked == []


def test_s011_4_unreadable_linkage_names_the_steps_as_unreadable_jobs_do() -> None:
    """Jobs GitHub hides carry no head commit, and a tag whose parent the checkout couldn't read can't be
    excluded: the landed fix, the choice #3769 made for jobs it can't read"""
    got = fix(reads(jobs=None), [A_FAILED])
    assert got is not None and got.startswith(LEAD)
    unread = Tag("v0.259.0", NOW - dt.timedelta(minutes=30))
    got = fix(reads(tags=(unread,), jobs=land_failed(HEAD_B)), [A_FAILED])
    assert got is not None and got.startswith(LEAD)


def test_s011_4_the_landed_fix_names_the_lanes_environment_deploys_in_lands_order() -> None:
    """After the tag land makes the GitHub release, starts the dispatch workflows, then each environment's
    deploy on the tag, then after_publish: the fix names the deploys there"""
    missing = made("NOT_PUBLISHED", "v0.259.0", "app 0.259.0 missing from PyPI", "find the publish run")
    no_release = fix(reads(jobs=land_failed(HEAD_A), released=False, steps=DEPLOYING), [A_FAILED])
    notes = "shipmill notes --version 0.259.0 > v0.259.0-notes.md, then gh release create v0.259.0 -R o/r"
    notes += " --verify-tag --title 'app 0.259.0' --notes-file v0.259.0-notes.md"
    publish = "gh workflow run publish.yml --ref main -f tag=v0.259.0 -R o/r"
    assert no_release == LEAD + "; ".join([notes, publish, DEPLOY, AFTER, TAIL])
    # with the release made, land got past it and may have started the deploy: named, unless it ran
    released = fix(reads(jobs=land_failed(HEAD_A), publish={"v0.259.0": missing}, steps=DEPLOYING), [A_FAILED])
    ran = "unless a deploy.yml run on v0.259.0 deployed github-pages already, " + DEPLOY
    assert released == LEAD + "; ".join([publish, ran, AFTER, TAIL])
    # a lane without environments names none
    plain = fix(reads(jobs=land_failed(HEAD_A), publish={"v0.259.0": missing}), [A_FAILED])
    assert plain is not None and "deploy" not in plain


POLICY = """name = "app"
mode = "release"
version_files = "none"

[changelog]
style = "keep-a-changelog"

[bump]
from = "headings"
major = ["Breaking"]
minor = ["Added"]
patch = ["Fixed"]

[lanes.stable]
quiet_minutes = 30
github_release = true
dispatch = ["publish.yml"]
after_publish = ["move-major-tag.yml"]

[lanes.rc]
schedule = ["Mon 07:00 UTC"]
dispatch = ["publish.yml"]

[environments.github-pages]
lane = "stable"
workflow = "deploy.yml"

[environments.preview]
lane = "rc"
workflow = "preview.yml"
"""


def test_s011_4_the_deploys_come_from_the_policys_environments_for_the_tags_lane() -> None:
    settings = load(POLICY, "x")
    stable = state_watch.land_steps(settings, "v1.2.0")
    assert stable is not None and stable.deploys == (("github-pages", "deploy.yml"),)
    rc = state_watch.land_steps(settings, "v1.3.0rc1")
    assert rc is not None and rc.deploys == (("preview", "preview.yml"),)


def test_s011_4_a_tag_naming_no_version_land_cuts_is_never_the_runs() -> None:
    """A v-tag the watch lists but no lane cuts, such as v2.0.0-beta.1, is never land's: the run keeps its rerun
    and reads nothing, where reading the tag's lanes would stop the watch"""
    settings = load(POLICY, "x")
    other = Tag("v2.0.0-beta.1", NOW - dt.timedelta(minutes=30), HEAD_A)
    asked: list[str] = []
    landed = reads(tags=(other,), jobs=land_failed(HEAD_A), asked=asked)
    landed = dataclasses.replace(landed, steps=lambda tag: state_watch.land_steps(settings, tag))
    assert fix(landed, [A_FAILED]) == "gh run rerun 60 --failed -R o/r"
    assert asked == []


def answered(code: int, out: str = "", err: str = "") -> Callable[[list[str]], subprocess.CompletedProcess[str]]:
    def answer(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, code, out, err)

    return answer


def checked(cmd: Sequence[str], proc: subprocess.CompletedProcess[str]) -> str:
    if proc.returncode != 0:
        raise WatchRefused(f"{' '.join(cmd)}: {proc.stderr}")
    return proc.stdout


def test_s011_4_the_linkage_reads_the_jobs_head_and_the_tags_parent() -> None:
    """The run's head commit comes with its jobs (GitHub's head_sha on each), so no read is added; a tag's
    release commit's parent comes from the checkout: an annotated tag's peeled commit's, a lightweight one's"""
    line = {"name": "land / land", "status": "completed", "conclusion": "failure", "head_sha": HEAD_A}
    assert watch_reads.fetch_jobs(answered(0, json.dumps(line)), checked, REPO, 60) == [
        Job("land / land", "completed", None, "failure", HEAD_A)
    ]

    def read(cmd: list[str], where: Path) -> str:
        assert "%(*parent)" in " ".join(cmd) and "%(parent)" in " ".join(cmd)
        return "\n".join(
            [
                f"v0.259.0\x002026-12-28T11:30:00+00:00\x00{HEAD_A}\x00",
                f"v0.258.0\x002026-12-27T11:30:00+00:00\x00\x00{HEAD_B} {RELEASE_A}",
                "v0\x002026-12-28T11:31:00+00:00\x00\x00" + HEAD_A,
            ]
        )

    assert watch_reads.version_tags(read, Path(".")) == [
        Tag("v0.259.0", dt.datetime(2026, 12, 28, 11, 30, tzinfo=dt.UTC), HEAD_A),
        Tag("v0.258.0", dt.datetime(2026, 12, 27, 11, 30, tzinfo=dt.UTC), HEAD_B),
    ]
