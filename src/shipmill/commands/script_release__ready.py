"""`shipmill script release-ready`: whether a release commit is ready to tag, and the pull requests open
beside it, for a person to judge which belong in the release. It writes nothing but git's fetch"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill import ops
from shipmill.commands import arguments
from shipmill.domain.release import ready
from shipmill.domain.release.ready import MANIFESTS, Check, OpenPull
from shipmill.forge.branch_gh import BranchGh, BranchReads
from shipmill.forge.ready_reads import default_branch, open_pulls, runs_on
from shipmill.host import checkout
from shipmill.host.git import Git

NAME = "script release-ready"
HELP = "whether a release commit is ready to tag, a PASS or FAIL per check"
ERRORS_AS_LINES = True
ABOUT = (
    "Check that a release commit is ready to tag: every workflow run on it is green; it is on the default branch; the"
    " tag is free here and on origin; its manifest declares the version; its CHANGELOG's first released section is"
    ' the version\'s and dated, says "not additive" if it has a Breaking part, and has its compare link. Then list'
    " the open pull requests. Exit 0 when every check passes, 1 when any fails, 2 on bad input or a failed read."
)


@dataclass(frozen=True, slots=True)
class Report:
    tag: str
    checks: tuple[Check, ...]
    open_pulls: tuple[OpenPull, ...]


@dataclass(frozen=True, slots=True)
class ReleaseReady(ops.Result):
    """`ready` is whether every check of the report passed"""

    ready: bool
    report: Report


@dataclass(frozen=True, slots=True)
class Candidate:
    """The commit to tag, its version, and the files that say so: the manifests it may have, the first found
    at the commit being read, and the changelog. None skips a file's checks"""

    sha: str
    version: str
    prefix: str = "v"
    manifests: tuple[str, ...] | None = MANIFESTS
    changelog: str | None = "CHANGELOG.md"


def read(git: Git, gh: BranchReads, given: Candidate) -> ReleaseReady:
    git.fetch()
    sha, tag = git.sha(given.sha), f"{given.prefix}{given.version}"
    branch = default_branch(gh)
    taken = git.ok("show-ref", "--verify", "--quiet", f"refs/tags/{tag}") or git.remote_tag(tag)
    checks = [
        ready.ci(runs_on(gh, sha)),
        Check("on-branch", git.is_ancestor(sha, f"origin/{branch}"), f"origin/{branch}"),
        Check("tag", not taken, f"{tag} {'exists' if taken else 'is free'}"),
    ]
    if given.manifests is not None:
        checks.append(_manifest(git, sha, given.version, given.manifests))
    if given.changelog is not None:
        text = git.show(sha, given.changelog)
        missing = Check("changelog", False, f"no {given.changelog} at {sha[:7]}; pass --no-changelog")
        checks += [missing] if text is None else ready.changelog(text, given.version)
    report = Report(tag, tuple(checks), tuple(open_pulls(gh)))
    return ReleaseReady(NAME, all(check.passed for check in checks), report)


def _manifest(git: Git, sha: str, version: str, paths: Sequence[str]) -> Check:
    for path in paths:
        text = git.show(sha, path)
        if text is not None:
            return ready.manifest(text, path, version)
    return Check("manifest", False, f"none of {', '.join(paths)} at {sha[:7]}; pass --manifest or --no-manifest")


def run(argv: Sequence[str], reads: Callable[[str], BranchReads] = BranchGh) -> ReleaseReady:
    parser = arguments(NAME, ABOUT, checkout=False)
    parser.add_argument("repo", help="owner/name")
    parser.add_argument("sha", help="the release commit")
    parser.add_argument("version", help="the version to tag, without the prefix")
    parser.add_argument("--repo-dir", default=Path("."), type=Path, help="the repo's checkout (default: .)")
    parser.add_argument("--tag-prefix", default="v")
    parser.add_argument("--manifest", help=f"version file (default: first found of {', '.join(MANIFESTS)})")
    parser.add_argument("--no-manifest", action="store_true", help="skip the manifest check (e.g. Go)")
    parser.add_argument("--changelog", default="CHANGELOG.md")
    parser.add_argument("--no-changelog", action="store_true", help="skip the Keep a Changelog checks")
    args = parser.parse_args(argv)
    manifests = None if args.no_manifest else (args.manifest,) if args.manifest else MANIFESTS
    changelog = None if args.no_changelog else args.changelog
    given = Candidate(args.sha, args.version, args.tag_prefix, manifests, changelog)
    return read(Git(checkout.top(args.repo_dir)), reads(args.repo), given)
