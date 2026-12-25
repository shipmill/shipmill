"""What `script fleet` runs for each repo: a fresh clone, the repo's own state reads as shipmill commands in
a child, so one repo's failure stays its own, and GitHub's GraphQL reads of the items they name. It judges
nothing: each run is handed back as it ended"""

import functools
import subprocess
import tempfile
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.forge import gh_call
from shipmill.forge.pinned_cli import pinned
from shipmill.plugin_pin import shipmill_cli
from shipmill.policy.fleet import FleetRepo
from shipmill.script_commands import SCRIPT, STATE, child, child_failure

type Ran = subprocess.CompletedProcess[str]


class Run(Protocol):
    """Runs a command, in cwd when given (the triage, intake and roles reads run in the clone)"""

    def __call__(self, cmd: Sequence[str], cwd: Path | None = None) -> Ran: ...


def run(cmd: Sequence[str], cwd: Path | None = None) -> Ran:
    """A command through the one gh path, a read that failed on a transient error run once more (S-011-11)"""
    return gh_call.run(list(cmd), cwd)


def why(ran: Ran) -> str:
    """Why a run failed: a moved command's refusals, else its stderr; empty when it gave no reason"""
    return child_failure(ran)


def in_order[T, R](read: Callable[[T], R], given: Sequence[T], jobs: int) -> list[R]:
    """read of each, at most jobs at once, the results in the given order; a read that raises raises here,
    once those already started have ended and the rest are dropped"""
    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        return list(pool.map(read, given))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


# -- the clone ---------------------------------------------------------------------------------------


class Clones:
    """Each repo's fresh blobless clone of its default branch, with its tags, made once: a second read of the
    repo gets the same clone, or the same failure"""

    def __init__(self, folder: Path, execute: Run) -> None:
        self._folder = folder
        self._execute = execute
        self._made: dict[RepoName, tuple[Path, Ran]] = {}

    def of(self, repo: RepoName) -> tuple[Path, Ran]:
        """The repo's checkout, and how its clone went"""
        if repo not in self._made:
            checkout = self._folder / repo.value
            checkout.parent.mkdir(parents=True, exist_ok=True)
            self._made[repo] = checkout, self._execute(clone_command(repo, checkout))
        return self._made[repo]


@contextmanager
def clones(execute: Run) -> Iterator[Clones]:
    """The clones of one run, in a temporary folder removed when it ends"""
    with tempfile.TemporaryDirectory(prefix="fleet-") as folder:
        yield Clones(Path(folder), execute)


def clone_command(repo: RepoName, checkout: Path) -> list[str]:
    return ["gh", "repo", "clone", repo.value, str(checkout), "--", "--filter=blob:none", "--quiet"]


# -- the repo's own reads ----------------------------------------------------------------------------


def bot(login: str | None) -> list[str]:
    return [] if login is None else ["--bot-login", login]


def role_flags(roles: Sequence[str]) -> list[str]:
    """Each role's value as its own --role"""
    return [word for value in roles for word in ("--role", value)]


def watch_command(entry: FleetRepo, checkout: Path) -> list[str]:
    cmd = [*child(STATE, "watch"), entry.repo.value, "--repo-dir", str(checkout), "--json"]
    return cmd + ([] if entry.incident_label is None else ["--incident-label", entry.incident_label])


def queue_watch_command(entry: FleetRepo, checkout: Path, bot_login: str | None) -> list[str]:
    """The watch of one repo's queue: with the watch's trust (--trusted-only and the --bot-login, D-16), none
    of this host's rows, and no trends read, since a DRIFT row is no item (spec 078)"""
    return [*watch_command(entry, checkout), "--no-host", "--no-trends", "--trusted-only", *bot(bot_login)]


def metrics_command(repo: RepoName, until: str, label: str) -> list[str]:
    """The measures over the 30 days to until, counting label's issues as incidents"""
    return [*child(SCRIPT, "metrics"), repo.value, "--json", "--until", until, "--incident-label", label]


def roles_command(checkout: Path) -> list[str]:
    """`shipmill roles --flags` on the clone, by the CLI the plugin pins: its [agents.roles] resolved, the
    maintainer included (spec 036, #1409)"""
    try:
        cli = shipmill_cli()
    except SystemExit as refused:  # the plugin's own refusal, which would end the run past the runner
        raise ShipmillError(str(refused).removeprefix("error: ")) from None
    return [*cli, "--repo", str(checkout), "roles", "--flags"]


def triage_command(
    repo: RepoName, bot_login: str | None, roles: Sequence[str], home: str | None, config: Path | None
) -> list[str]:
    """The triage read, with the watch's trust (D-16), the clone's roles (spec 036), the --home the watch
    passes, whose coordinator routes the upstream reports (#1487), and the clone's config. It runs in the
    clone, whose direction it reads"""
    cmd = [*child(STATE, "triage"), repo.value, "--json", "--trusted-only", *bot(bot_login), *role_flags(roles)]
    cmd += [] if home is None else ["--home", home]
    return cmd + ([] if config is None else ["--config", str(config)])


def intake_command(repo: RepoName, bot_login: str | None, plans: bool, roles: Sequence[str]) -> list[str]:
    """The intake read, run in the clone, where it reads the config and the direction. plans only when the
    clone has a direction, without which --plans fails; the roles go with it alone, so a plan answer the
    --bot-login relays for the maintainer counts (D-68)"""
    cmd = [*child(STATE, "intake"), repo.value, *(["--plans"] if plans else []), "--json", *bot(bot_login)]
    return cmd + (role_flags(roles) if plans else [])


def impact_command(repos: Sequence[RepoName], bot_login: str | None) -> list[str]:
    """One chain walk over every open issue of every repo, so an item's count takes in its waiters across the
    fleet; with the watch's trust, so an outsider's issue adds nothing (spec 086)"""
    cmd = [*child(SCRIPT, "chains"), "impact", "--json", "--trusted-only", *bot(bot_login)]
    return cmd + [word for repo in repos for word in ("--repo", repo.value)]


def roles(execute: Run, checkout: Path) -> Ran:
    """The pinned CLI's run in the clone, once more with uv's index refreshed when uv found no such version"""
    return pinned(roles_command(checkout), functools.partial(execute, cwd=checkout))


# -- GitHub's own reads ------------------------------------------------------------------------------

READER = ("gh", "api", "user", "--jq", ".login")

CHUNK = 50  # items per GraphQL read: one read per 50 items of a repo
# a body's lastEditedAt and each comment's databaseId and lastEditedAt bind a person's text to its
# reading (spec 160)
FIELDS = """number title url state createdAt lastEditedAt closedAt body authorAssociation author { __typename login }
labels(first: 100) { nodes { name } }
comments(last: 100) { nodes { databaseId author { __typename login } authorAssociation body createdAt lastEditedAt } }
timelineItems(itemTypes: [LABELED_EVENT], last: 100) { nodes { ... on LabeledEvent { createdAt label { name } } } }"""

PULLS_PAGE = 25  # open pull requests per GraphQL read, each with its newest 100 comments and 100 files
PULL_FIELDS = """__typename number title url state isDraft createdAt body authorAssociation author { __typename login }
files(first: 100) { pageInfo { hasNextPage } nodes { path } }
comments(last: 100) { pageInfo { hasPreviousPage }
nodes { databaseId author { __typename login } authorAssociation body createdAt lastEditedAt } }
timelineItems(itemTypes: [READY_FOR_REVIEW_EVENT], last: 1) { nodes { ... on ReadyForReviewEvent { createdAt } } }"""
PULLS_QUERY = (
    "query($owner: String!, $name: String!, $cursor: String) { repository(owner: $owner, name: $name) {\n"
    f"pullRequests(states: OPEN, first: {PULLS_PAGE}, after: $cursor) {{ pageInfo {{ hasNextPage endCursor }}\n"
    f"nodes {{ {PULL_FIELDS} }} }} }} }}"
)


def items_query(numbers: Sequence[int]) -> str:
    """One read of the items by number, an alias each (issue or pull request alike)"""
    aliases = "\n".join(f"i{n}: issueOrPullRequest(number: {n}) {{ __typename ...I ...P }}" for n in numbers)
    return (
        "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {\n"
        f"{aliases}\n}} }}\nfragment I on Issue {{ {FIELDS} }}\nfragment P on PullRequest {{ {FIELDS} }}"
    )


def graphql_command(repo: RepoName, query: str) -> list[str]:
    owner, name = repo.value.split("/", 1)
    return ["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}"]


def pulls_command(repo: RepoName, cursor: str | None) -> list[str]:
    """One page of the repo's open pull requests"""
    return graphql_command(repo, PULLS_QUERY) + ([] if cursor is None else ["-f", f"cursor={cursor}"])
