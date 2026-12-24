"""What the weekly retro's `findings`, `proposal` and `dedupe` read of a repo (spec 077, D-10): the pull
requests closed in a window with their reviews, review threads and conversation over GraphQL, batched
(#1376), the rule-proposal issues of any age, the open issues, and the closed ones whose titles hold a
title's words. Every read goes at the report's priority (spec 114); more than a read lists is refused,
never cut"""

import datetime as dt
import json
from collections.abc import Sequence

from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.label_registry import RULE_PROPOSAL
from shipmill.domain.measured import Node
from shipmill.domain.review_findings import PullItems
from shipmill.domain.rule_proposal import Proposed, labels_of, proposed
from shipmill.forge.graphql_pages import Runner, Sizes, Variables, advance, dig, pages, sized
from shipmill.forge.run_reads import GH_FIX, Command, gh_json

PULL_LIMIT = 500
"""The closed pull requests of one window"""

ISSUE_LIMIT = 1000
"""The open issues, or the closed ones of one title search"""

# A pull request's reviews, review threads with their comments, and conversation, read for BATCH pull
# requests per query; a connection longer than its page is paged on alone. At 50 pull requests and 50
# per page the query asks for about 132,500 nodes, inside GitHub's 500,000, and `sized` halves the page
# while GitHub rejects it for its resource limits
BATCH = 50
PAGE = 50
MORE = 100  # the page of a connection paged on alone
_INFO = "pageInfo { hasNextPage endCursor }"
_AUTHOR = "authorAssociation author { __typename login }"
_REVIEW = f"state body submittedAt commit {{ oid }} {_AUTHOR}"
_REVIEW_COMMENT = f"fullDatabaseId state body createdAt path line originalLine originalCommit {{ oid }} {_AUTHOR}"
_TALK = f"body createdAt {_AUTHOR}"
_THREAD_COMMENTS = f"comments(first: $size) {{ {_INFO} nodes {{ {_REVIEW_COMMENT} }} }}"
_THREADS = f"{_INFO} edges {{ cursor node {{ id {_THREAD_COMMENTS} }} }}"
_PULL_ITEMS = f"""
fragment items on PullRequest {{
  reviews(first: $size) {{ {_INFO} nodes {{ {_REVIEW} }} }}
  reviewThreads(first: $size) {{ {_THREADS} }}
  comments(first: $size) {{ {_INFO} nodes {{ {_TALK} }} }}
}}
"""
_ONE_PULL = """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      %s
    }
  }
}
"""
MORE_REVIEWS = _ONE_PULL % f"reviews(first: $size, after: $cursor) {{ {_INFO} nodes {{ {_REVIEW} }} }}"
MORE_TALK = _ONE_PULL % f"comments(first: $size, after: $cursor) {{ {_INFO} nodes {{ {_TALK} }} }}"
MORE_THREADS = _ONE_PULL % f"reviewThreads(first: $size, after: $cursor) {{ {_THREADS} }}"
# One thread, addressed by the cursor of the thread before it ($thread left out for the first)
MORE_THREAD_COMMENTS = (
    _ONE_PULL.replace("$cursor: String)", "$cursor: String, $thread: String)")
    % f"reviewThreads(first: 1, after: $thread) {{ nodes {{ id comments(first: $size, after: $cursor)"
    f" {{ {_INFO} nodes {{ {_REVIEW_COMMENT} }} }} }} }}"
)


def batch_query(count: int) -> str:
    """The query for count pull requests, numbers $p0 to $p<count-1>, each under its alias"""
    numbers = "".join(f", $p{i}: Int!" for i in range(count))
    pulls = "".join(f"    p{i}: pullRequest(number: $p{i}) {{ ...items }}\n" for i in range(count))
    head = f"query($owner: String!, $name: String!, $size: Int!{numbers}) {{\n"
    return f"{head}  repository(owner: $owner, name: $name) {{\n{pulls}  }}\n}}\n{_PULL_ITEMS}"


def closed_since(command: Command, repo: RepoName, since: dt.datetime) -> list[Node]:
    """The pull requests closed since that day, merged or not, with their heads"""
    search = ["--state", "closed", "--search", f"closed:>={since:%Y-%m-%d}", "-L", str(PULL_LIMIT)]
    fields = ["--json", "number,title,url,mergedAt,closedAt,headRefOid"]
    found: list[Node] = gh_json(command, ["pr", "list", "-R", repo.value, *search, *fields])
    if len(found) >= PULL_LIMIT:
        raise ShipmillError(f"{repo} closed {PULL_LIMIT}+ pull requests since {since:%Y-%m-%d}; use a shorter --days")
    return found


def _paged_on(
    run: Runner, base: Variables, sizes: Sizes, connection: Node, query: str, key: str, what: str
) -> list[Node]:
    """A connection's nodes, with the pages after the first read by query, which reads key"""
    nodes = list(connection["nodes"])
    if connection["pageInfo"]["hasNextPage"]:
        cursor = advance(connection["pageInfo"]["endCursor"], set(), what)
        nodes += pages(run, query, {**base, "cursor": cursor}, sizes, ["pullRequest", key], what)
    return nodes


def _thread_comments(
    run: Runner, base: Variables, sizes: Sizes, thread: Node, before: str | None, what: str
) -> list[Node]:
    """A review thread's comments, every page; before is the cursor of the thread before it"""
    connection = thread["comments"]
    nodes = list(connection["nodes"])
    seen: set[str] = set()
    while connection["pageInfo"]["hasNextPage"]:
        variables: Variables = {**base, "cursor": advance(connection["pageInfo"]["endCursor"], seen, what)}
        if before is not None:
            variables["thread"] = before
        found = dig(sized(run, MORE_THREAD_COMMENTS, variables, sizes, what), ["pullRequest", "reviewThreads"], what)
        if [t["id"] for t in found["nodes"]] != [thread["id"]]:
            raise ShipmillError(f"{what} changed while they were read; run findings again")
        connection = found["nodes"][0]["comments"]
        nodes += connection["nodes"]
    return nodes


def _review_comments(run: Runner, base: Variables, sizes: Sizes, threads: Node, what: str) -> list[Node]:
    """Every comment of every review thread, every page of both"""
    nodes: list[Node] = []
    seen: set[str] = set()
    before: str | None = None  # the cursor the page was read after
    while True:
        for edge in threads["edges"]:
            nodes += _thread_comments(run, base, sizes, edge["node"], before, what)
            before = edge["cursor"]
        if not threads["pageInfo"]["hasNextPage"]:
            return nodes
        before = advance(threads["pageInfo"]["endCursor"], seen, what)
        variables: Variables = {**base, "cursor": before}
        threads = dig(sized(run, MORE_THREADS, variables, sizes, what), ["pullRequest", "reviewThreads"], what)


def pull_items(run: Runner, repo: RepoName, pulls: Sequence[Node]) -> dict[int, PullItems]:
    """Each pull request's items, BATCH pull requests per query; an unmerged one's conversation alone,
    as only its refusal is read from it. A failed read names the fix (S-077-5)"""
    try:
        return _pull_items(run, repo, pulls)
    except ShipmillError as exc:
        if exc.fix is not None:
            raise
        raise ShipmillError(str(exc), GH_FIX) from exc


def _pull_items(run: Runner, repo: RepoName, pulls: Sequence[Node]) -> dict[int, PullItems]:
    owner, _, name = repo.value.partition("/")
    sizes: Sizes = {MORE_REVIEWS: MORE, MORE_TALK: MORE, MORE_THREADS: MORE, MORE_THREAD_COMMENTS: MORE}
    found: dict[int, PullItems] = {}
    for start in range(0, len(pulls), BATCH):
        batch = pulls[start : start + BATCH]
        query = batch_query(len(batch))
        sizes.setdefault(query, PAGE)
        variables: Variables = {"owner": owner, "name": name}
        variables.update({f"p{i}": int(p["number"]) for i, p in enumerate(batch)})
        data = sized(run, query, variables, sizes, f"the reviews and comments of {len(batch)} pull requests")
        for i, pull in enumerate(batch):
            number = int(pull["number"])
            base: Variables = {"owner": owner, "name": name, "number": number}
            items = dig(data, [f"p{i}"], f"#{number}")
            comments = _review_comments(run, base, sizes, items["reviewThreads"], f"the review threads of #{number}")
            talk: list[Node] = []
            if pull["mergedAt"] is None:
                what = f"the comments of #{number}"
                talk = _paged_on(run, base, sizes, items["comments"], MORE_TALK, "comments", what)
            found[number] = PullItems(
                _paged_on(run, base, sizes, items["reviews"], MORE_REVIEWS, "reviews", f"the reviews of #{number}"),
                sorted(comments, key=lambda c: int(c["fullDatabaseId"])),  # REST's order, by id
                talk,
            )
    return found


def proposal_issues(command: Command, repo: RepoName) -> list[Node]:
    """Every issue labelled rule-proposal, in any state and of any age, as REST gives it, every page"""
    path = f"repos/{repo}/issues?labels={RULE_PROPOSAL}&state=all&per_page=100"
    args = ["api", "--paginate", path, "--jq", ".[]"]
    proc = command(args)
    if proc.returncode != 0:
        raise ShipmillError(f"gh {' '.join(args[:2])}: {proc.stderr.strip()}", GH_FIX)
    try:
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    except ValueError:
        raise ShipmillError(f"gh {' '.join(args[:2])} printed no JSON lines", GH_FIX) from None


def proposals(command: Command, repo: RepoName, bots: frozenset[str]) -> list[tuple[Proposed, frozenset[str]]]:
    """Every rule proposal of the repo, newest first, each with its labels' names"""
    found = []
    for issue in proposal_issues(command, repo):
        entry = proposed(issue, bots)
        if entry is not None:
            found.append((entry, labels_of(issue)))
    return sorted(found, key=lambda p: -p[0].number)


def open_issues(command: Command, repo: RepoName) -> list[Node]:
    """The repo's open issues' numbers and titles"""
    args = ["issue", "list", "-R", repo.value, "--state", "open", "-L", str(ISSUE_LIMIT), "--json", "number,title"]
    found: list[Node] = gh_json(command, args)
    if len(found) >= ISSUE_LIMIT:
        raise ShipmillError(f"{repo} has {ISSUE_LIMIT}+ open issues")
    return found


def closed_matching(command: Command, repo: RepoName, words: str) -> list[Node]:
    """The closed issues whose titles hold every one of the words, with why each closed"""
    query = f"in:title {words}"
    args = ["issue", "list", "-R", repo.value, "--state", "closed", "--search", query, "-L", str(ISSUE_LIMIT)]
    found: list[Node] = gh_json(command, [*args, "--json", "number,title,stateReason"])
    if len(found) >= ISSUE_LIMIT:
        raise ShipmillError(f"{repo} has {ISSUE_LIMIT}+ closed issues for the search {query!r}")
    return found
