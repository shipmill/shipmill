"""`shipmill prepare`: a planned release stamped into the checkout, and with `--push` its commit on the work
branch CI runs on. `prepare.yml` runs it, without `--push` on a dry run"""

import datetime as dt
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release.lane import Lane
from shipmill.domain.release.plan import pull_numbers
from shipmill.domain.release.version import Version
from shipmill.domain.release.workflow_run import ActionsRun
from shipmill.forge.land_gh import RunReads
from shipmill.forge.repo_gh import RepoGh
from shipmill.host import checkout, github_output
from shipmill.host.git import Git
from shipmill.host.release_files import ReleaseFiles
from shipmill.ops import release_prepare
from shipmill.ops.release_prepare import ActiveRuns, BranchNote

NAME = "prepare"
HELP = "stamp a planned release into the checkout"
ERRORS_AS_LINES = True  # the workflow's log


@dataclass(frozen=True, slots=True)
class ReleasePrepared(ops.Result):
    """`said`: a line for each file it stamped, and the annotation of a work branch it found on origin"""

    said: str


def annotation(note: BranchNote) -> str:
    """The note as a workflow command: GitHub reads %, CR, and LF as escapes"""
    text = note.text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{note.level} title={note.title}::{text}"


def run(
    argv: Sequence[str], environ: Mapping[str, str] = os.environ, runs: ActiveRuns | None = None
) -> ReleasePrepared:
    parser = arguments(NAME, "Stamp a planned release into the checkout, and optionally commit and push it.")
    add = parser.add_argument
    add("--lane", required=True, choices=[ln.value for ln in Lane])
    add("--version", required=True, type=Version.parse)
    add("--base", required=True, help="the commit to release, the plan's base")
    add("--merges", default="", help="hotfix: merge commits, space-separated")
    add("--prs", default="", help="hotfix: pull request numbers, for the commit message")
    add("--date", type=dt.date.fromisoformat, help="YYYY-MM-DD (default: today, UTC)")
    add("--commit", action="store_true", help="commit the stamp as the release commit")
    add("--push", action="store_true", help="also push the commit to its work branch")
    add("--github-output", type=Path, help="append sha, the pushed release commit or empty, to this file")
    add(
        "--workflow-ref",
        default=environ.get("GITHUB_WORKFLOW_REF", ""),
        help="the release workflow, whose other active runs may own a work branch (default: $GITHUB_WORKFLOW_REF)",
    )
    add(
        "--run-id",
        default=environ.get("GITHUB_RUN_ID", ""),
        help="this run, never an owner of a work branch (default: $GITHUB_RUN_ID)",
    )
    add(
        "--step-summary",
        type=Path,
        default=environ.get("GITHUB_STEP_SUMMARY") or None,
        help="also report a stop or a recovery here (default: $GITHUB_STEP_SUMMARY)",
    )
    args = parser.parse_args(argv)
    version: Version = args.version
    top = checkout.top(args.repo)
    policy = checkout.required(top)
    git = Git(top, policy.bot_name, policy.bot_email)
    this_run = ActionsRun.parse(args.workflow_ref, args.run_id) if args.push else None
    prepared = release_prepare.prepare(
        git,
        ReleaseFiles(git, policy),
        policy,
        Lane(args.lane),
        version,
        args.base,
        args.date or dt.datetime.now(dt.UTC).date(),
        tuple(args.merges.split()),
        pull_numbers(args.prs),
        commit=args.commit or args.push,
        push=args.push,
        runs=runs or RunReads(RepoGh(top, environ=environ).read),
        run=this_run,
    )
    lines = [f"stamped {path}" for path in prepared.changed]
    note = release_prepare.branch_note(prepared, version, this_run)
    if note is not None:
        lines.append(annotation(note))
        if args.step_summary is not None:
            with args.step_summary.open("a", encoding="utf-8") as out:
                out.write(f"{note.title}: {note.text}\n\n")
    sha = prepared.sha if prepared.pushed or not args.push else ""
    github_output.append(args.github_output, {"sha": sha})
    return ReleasePrepared(NAME, "\n".join(lines))
