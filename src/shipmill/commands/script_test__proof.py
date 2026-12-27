"""`shipmill script test-proof` (spec 076): whether a change's tests prove it, read from its history. The change is
the first-parent commits from the merge base of --base and --head to --head.

A fix: its first commit changes test files alone, the command after `--` fails on that commit's tree and passes on
the head's, and no later commit takes a line out of those tests. A refactor: the command passes on the merge base,
and the change edits, deletes or renames no test of it. `{tests}` in the command stands for the first commit's test
files, and for nothing in a refactor's.

git and the command are all it runs, each run in a detached worktree under the system's temp folder, removed again
whatever the outcome"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate import proof
from shipmill.domain.gate.proof import Kind, ProofCheck, ProofVerdict
from shipmill.host.proof_runs import ProofRuns

NAME = "script test-proof"
HELP = "whether a change's tests prove it, read from its history; exits 1 when they don't"
TIMEOUT = 600  # seconds a run may take


@dataclass(frozen=True, slots=True)
class TestProof(ops.Result):
    """The verdict, a fix's first commit, the change's test files, and each check made"""

    __test__ = False  # no test class, whatever pytest reads in its name

    verdict: ProofVerdict
    kind: Kind
    first_commit: str | None
    test_files: tuple[str, ...]
    checks: tuple[ProofCheck, ...]


def exempted(root: Path, plan: Path | None) -> dict[str, str]:
    """The files the plan's `Tests changed:` line names, each with its reason; none without a plan"""
    if plan is None:
        return {}
    try:
        return proof.tests_changed((root / plan).read_text(encoding="utf-8"))
    except OSError as error:
        raise ShipmillError(f"--plan-file {plan} can't be read: {error}; write the body to a file") from None


def run(argv: Sequence[str]) -> TestProof:
    cut = list(argv).index("--") if "--" in argv else len(argv)
    parser = arguments(NAME, f"Say {HELP}. The test command comes after --.")
    parser.add_argument("kind", type=Kind, choices=tuple(Kind), metavar="{fix,refactor}")
    parser.add_argument("--base", required=True, help="the ref the change is read against, e.g. origin/main")
    parser.add_argument("--head", default="HEAD", help="the change's last commit (default HEAD)")
    parser.add_argument(
        "--plan-file", type=Path, help="a file holding the pull request's body, read for `Tests changed:`"
    )
    parser.add_argument("--test-path", action="append", default=[], help="a glob of test files; replaces the defaults")
    parser.add_argument("--timeout", type=int, default=TIMEOUT, help=f"seconds per run (default {TIMEOUT})")
    args, command = parser.parse_args(argv[:cut]), argv[cut + 1 :]
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    if not command:
        parser.error("no command after --; give the test command, e.g. -- uv run pytest {tests}")
    exempt = exempted(args.repo, args.plan_file)
    history = ProofRuns(args.repo, command, args.timeout)
    base, commits = history.commits(history.commit(args.base, "--base"), history.commit(args.head, "--head"))
    if not commits:
        raise ShipmillError(
            f"no commit between the merge base {base[:7]} and {args.head}; pass the change's head as --head"
        )
    tests = proof.Tests(args.test_path)
    if args.kind is Kind.FIX:
        found = proof.fix(commits, history, tests, exempt)
    else:
        found = proof.refactor(base, commits, history, tests, exempt)
    return TestProof(NAME, found.verdict, args.kind, found.first_commit, found.test_files, found.checks)
