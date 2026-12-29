"""What the old CLI still runs, `deprecations` and `script gh-call`, handed here by `commands.entry` until 4.6
(spec 176) moves them"""

import argparse
import datetime as dt
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from shipmill import deprecations, deprecations_report, script_commands
from shipmill.commands import entry
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.item_rules import RulesFailed
from shipmill.domain.leaks import LeakRefused
from shipmill.forge import gh_call
from shipmill.forge.gh_call import Execute
from shipmill.ops import refusal
from shipmill.store.launchd_jobs import gate_repos


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="shipmill")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="the repository checkout (default: .)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser(
        "deprecations",
        help="print which connected repos still rely on each deprecated key, with its upgrade's state (spec 047)",
    )
    p.add_argument("id", nargs="?", help="one deprecation's id, such as agents-prs (default: every one)")
    p.add_argument(
        "--repo",
        dest="repos",
        action="append",
        default=[],
        metavar="owner/name",
        help="a repo to read, repeatable; with --fleet, instead of this host's gate jobs' repos",
    )
    p.add_argument("--fleet", type=Path, metavar="FILE", help="github-ship-watch's fleet file: the repos to read")
    p.add_argument("--host", action="store_true", help="read this host's gate jobs' repos too, with --repo or --fleet")
    p.add_argument("--json", action="store_true", help="print the report as one JSON object")

    for group in script_commands.COMMANDS:  # spec 148: main hands both to script_commands before parsing
        p = sub.add_parser(group, add_help=False, help=script_commands.HELP[group])
        p.add_argument("words", nargs=argparse.REMAINDER)
    return parser


def main(
    argv: list[str],
    state: Execute | None = None,
    home: Path | None = None,
    deprecation_reads: deprecations_report.Reads | None = None,
    today: dt.date | None = None,
) -> int:
    """state runs the gh reads of a report, home is the user's home, deprecation_reads what `deprecations` reads
    of each repo and today the date its report names (spec 047), as tests pass fakes (D-208)"""
    direct = script_commands.split(argv)
    if direct is not None:  # spec 148: every word after `state` or `script` is the script's, unparsed
        return script_commands.run(*direct)
    args = _parser().parse_args(argv)
    if args.command in script_commands.COMMANDS:  # after an option, such as `--repo PATH state ...`
        raise ShipmillError(f"{args.command} comes first, as in `shipmill {args.command} <name> <its arguments>`")
    user_home = home if home is not None else Path.home()
    if args.command == "deprecations":  # reads GitHub only, never the checkout's config (spec 047)
        reads = deprecation_reads or deprecations_report.GhReads(state or _run_gh)
        return _deprecations(args, reads, user_home, today or dt.datetime.now(dt.UTC).date())
    raise ShipmillError(f"no command {args.command!r}")  # the parser lets no other through


def _run_gh(cmd: list[str], env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """A report's own gh reads, run once more on a transient error (#2117)"""
    return gh_call.run(cmd, env=env)


def _deprecations(args: argparse.Namespace, reads: deprecations_report.Reads, home: Path, today: dt.date) -> int:
    """Spec 047: which repos rely on each deprecation, or on <id>'s alone. The repos are --repo's
    and --fleet's, with this host's gate jobs' under --host, else the gate jobs' alone. Exit 0
    when none relies, 1 when one does; a repo that can't be read, or none to read, raises (exit 2)"""
    asked = deprecations_report.asked_about(
        None if args.id is None else deprecations.find(deprecations.DeprecationId(args.id))
    )
    named = [RepoName(r) for r in args.repos]
    if args.fleet is not None:
        named += deprecations_report.fleet_repos(args.fleet)
    if args.host or not named:
        named += [RepoName(r) for r in gate_repos(home)]
    found = deprecations_report.report(named, asked, reads)
    sys.stdout.write(found.json() if args.json else found.text(today))
    return found.code


def run(argv: Sequence[str] | None = None) -> None:
    """argv, else the process's arguments: a command of `entry.LEFT` run by `main`, its refusals printed as
    lines, and any other answered by `commands.entry`"""
    try:
        code = entry.answered(sys.argv[1:] if argv is None else argv, main)
    except LeakRefused as exc:  # spec 081: the refusal block names its own command
        print(exc, file=sys.stderr)
        code = 2
    except refusal.Refused as exc:  # spec 143: each refusal's line starts with its code
        for line in exc.lines():
            print(f"shipmill: {line}", file=sys.stderr)
        code = 2
    except RulesFailed as exc:  # #3114: as the triage read's fail wrote it when the rules lived there
        print(f"error: {exc}", file=sys.stderr)
        code = 2
    except ShipmillError as exc:
        print(f"shipmill: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
