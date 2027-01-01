"""`shipmill pr open`: open an agent's pull request with its plan"""

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from shipmill import ops
from shipmill.commands import arguments
from shipmill.commands.frame import At, body_of, desk, item_number
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY, default_key
from shipmill.domain.gate.red_base import OpenItem
from shipmill.forge import merge_reads
from shipmill.forge.branch_gh import paged
from shipmill.forge.pull_hub import PullHub
from shipmill.forge.writer import AS_HOST, OneCall, Writer
from shipmill.host.checkout import gh_identity
from shipmill.host.git import REMOTE, Git
from shipmill.host.pull_branch import PullBranch
from shipmill.ops.pr_open import NAME, BranchCommit, Carried, PlanKind, PrOpen, PullOpened, pr_open

HELP = "open an agent's pull request, its body composed from its text, its plan and its origin"

type ReadCommits = Callable[[Path, str, str], Carried]
"""The commits of a head over a base in the checkout at a path, and the pushed head's commit"""


class _Reads:
    """`forge.branch_gh.BranchReads` as the identity that writes"""

    def __init__(self, writer: Writer) -> None:
        self._writer = writer
        self.owner, _, self.name = writer.repo.partition("/")

    def _text(self, args: list[str]) -> str:
        return self._writer.read("api", *(arg.replace("{owner}/{repo}", self._writer.repo) for arg in args))

    def json(self, args: list[str]) -> object:
        try:
            found: object = json.loads(self._text(args))
        except json.JSONDecodeError as error:
            raise ShipmillError(f"gh api {' '.join(args)[:200]} printed no JSON: {error}") from None
        return found

    def lines(self, path: str, jq: str) -> list[dict[str, Any]]:
        try:
            return [json.loads(line) for line in self._text(paged(path, jq)).splitlines() if line.strip()]
        except json.JSONDecodeError as error:
            raise ShipmillError(f"gh api {path} printed no JSON: {error}") from None


def open_repairs(writer: Writer) -> list[OpenItem]:
    """The repo's open issues and pull requests with the runs their `item repairs=` pairs name (#3961)"""
    return merge_reads.open_items(_Reads(writer))


def session_rule(top: Path, environ: Mapping[str, str], home: Path) -> bool:
    """D-132's session-trailer rule, on where the delivery hook holds it, as its app-writes rule: [agents]
    app_id set and the App available to the session, by a non-empty SHIPMILL_APP_KEY or its key at the default
    path (S-033-12). The key is only looked for, never read"""
    app_id = gh_identity(top).app_id
    return app_id is not None and (bool(environ.get(APP_KEY)) or default_key(app_id, home).is_file())


def branch_commits(top: Path, head: str, base: str) -> Carried:
    """The commits head carries over origin's base, here and as pushed, since the pull request lists the pushed
    ones and the next push the local ones, and the pushed head's commit. None are named for a head or a base
    this checkout has neither here nor from its origin, such as a fork's: the merge gate reads those"""
    git = Git(top)

    def commit(ref: str) -> bool:
        return git.ok("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")

    onto, pushed = f"{REMOTE}/{base}", f"{REMOTE}/{head}"
    at = git.sha(pushed) if commit(pushed) else None
    tips = [ref for ref in (f"refs/heads/{head}", pushed) if commit(ref)]
    if not tips or not commit(onto):
        return Carried((), at)
    listed = git.run("log", "--format=%H%x1f%P%x1f%B%x1e", *tips, f"^{onto}")
    records = [record.strip("\n").split("\x1f", 2) for record in listed.split("\x1e") if record.strip()]
    return Carried(tuple(BranchCommit(sha, len(parents.split()), message) for sha, parents, message in records), at)


def run(
    argv: Sequence[str],
    at: At[object] = desk,
    open_items: Callable[[Writer], Sequence[OpenItem]] = open_repairs,
    commits: ReadCommits = branch_commits,
    home: Callable[[], Path] = Path.home,
) -> ops.Effect[PullOpened]:
    parser = arguments(NAME, f"{HELP[0].upper()}{HELP[1:]}.")
    add = parser.add_argument
    add("--title", required=True, help="the pull request's title, on one line")
    add("--body-file", required=True, type=Path, metavar="FILE", help="the summary, `Fixes #N`, and test notes")
    add("--part-of", type=item_number, metavar="N", help="the issue it builds part of, as the pair opening the body")
    add("--repairs", metavar="URL", help="the failed run on the default branch it repairs, in the same pair")
    add("--serves", metavar="IDS", help="the plan's `Serves:` line: goal ids, or `quality bar`")
    add("--files", nargs="+", action="extend", default=[], metavar="PATH", help="the plan's `Files:` paths")
    add("--order", help="the plan's `Order:` line, on one line")
    add("--proof", help="the plan's `Proof:` line, on one line")
    add("--kind", choices=tuple(PlanKind), type=PlanKind, help="the plan's `Kind:` line (spec 076)")
    add("--tests-changed", help="the plan's `Tests changed:` line (spec 076), on one line")
    add("--head", help="the branch to merge (default: the checkout's current branch)")
    add("--base", help="the branch to merge into (default: the default branch)")
    add("--label", action="append", default=[], help="a label for the pull request (repeatable)")
    add("--draft", action="store_true", help="open it as a draft")
    add(
        "--session",
        metavar="UUID|none",
        help="outside a gate session, the pull request's origin (spec 119): your Claude Code session's id writes "
        "Shipmill-Origin: steered, none writes hand; required there, refused in a gate session",
    )
    add("--as-host", action="store_true", help="with no [agents] app_id, write this one as the host's login (spec 037)")
    add("--dry-run", action="store_true", help="print the body it would send; write nothing")
    args = parser.parse_args(argv)
    given = PrOpen(
        title=args.title,
        body=body_of(args.body_file, "S-107-8"),
        serves=args.serves,
        files=tuple(args.files),
        order=args.order,
        proof=args.proof,
        kind=args.kind,
        tests_changed=args.tests_changed,
        part_of=args.part_of,
        repairs=args.repairs,
        head=args.head,
        base=args.base,
        labels=tuple(args.label),
        draft=args.draft,
        session=args.session,
        as_host=args.as_host,
        dry_run=args.dry_run,
    )
    once = OneCall(NAME, tuple(word for word in argv if word != AS_HOST), given.as_host)
    here = at(args.repo, NAME, write=False, once=once)
    if given.as_host and here.writer.app:  # the operation refuses this, beside every other broken rule
        here = at(args.repo, NAME, write=False)
    elif not given.dry_run:
        here.writer.ready()
    top, writer = here.top, here.writer
    tree = PullBranch(top, f"shipmill {NAME}")
    read = (lambda head, base: commits(top, head, base)) if session_rule(top, writer.environ, home()) else None
    return here.carry(lambda: pr_open(PullHub(writer), tree, given, writer.environ, lambda: open_items(writer), read))
