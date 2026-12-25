"""What the weekly measures read of GitHub (spec 078, spec 109, spec 119), in one `fetch`"""

import datetime as dt
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from shipmill.domain import grammar
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import RepoName
from shipmill.domain.items.label import LabelName
from shipmill.domain.items.label_registry import OPPORTUNITY, PLANNED
from shipmill.domain.measures.deciders import accepter
from shipmill.domain.measures.measured import (
    Closed,
    Data,
    Decision,
    Node,
    Release,
    Thread,
    Window,
    agent_made,
    agent_wrote,
    closed_issues,
    merged,
    previous,
    stable_releases,
    succeeded,
    timestamp,
)
from shipmill.forge.graphql_pages import (
    PAGE_INFO,
    Runner,
    Sizes,
    Variables,
    advance,
    dig,
    each,
    gh_graphql,
    pages,
    repository,
    sized,
)

RELEASES = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    releases(first: $size, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      """
    + PAGE_INFO
    + """
      nodes { tagName publishedAt isDraft isPrerelease }
    }
  }
}
"""
)

COMPARE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $base: String!, $head: String!) {
  repository(owner: $owner, name: $name) {
    base: ref(qualifiedName: $base) {
      compare(headRef: $head) {
        commits(first: $size, after: $cursor) { """
    + PAGE_INFO
    + """ nodes { oid committedDate } }
      }
    }
  }
}
"""
)

LINE = """
query($owner: String!, $name: String!, $branch: String!, $head: String!) {
  repository(owner: $owner, name: $name) {
    line: ref(qualifiedName: $branch) { compare(headRef: $head) { status } }
  }
}
"""

VERDICT_FIELDS = " nodes { state authorAssociation submittedAt body commit { oid } author { __typename login } }"

PULLS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: MERGED, first: $size, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      """
    + PAGE_INFO
    + """
      nodes {
        number createdAt updatedAt mergedAt body
        baseRefName baseRepository { defaultBranchRef { name } }
        mergeCommit { oid }
        mergedBy { __typename login }
        closingIssuesReferences(first: 20) {
          nodes {
            url number createdAt body
            author { __typename login }
            repository { owner { login } name }
            comments(first: 10) { """
    + PAGE_INFO
    + """ nodes { createdAt body author { __typename login } } }
          }
        }
        commits(first: 100) { """
    + PAGE_INFO
    + """ nodes { commit { authoredDate message parents { totalCount } } } }
        reviews(states: APPROVED, first: 50) { pageInfo { hasNextPage } nodes { author { __typename login } } }
        verdicts: reviews(first: 50) { """
    + PAGE_INFO
    + VERDICT_FIELDS
    + """ }
        files(first: 100) { """
    + PAGE_INFO
    + """ nodes { path } }
      }
    }
  }
}
"""
)

ISSUE_COMMENTS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) { comments(first: $size, after: $cursor) { """
    + PAGE_INFO
    + """ nodes { createdAt body author { __typename login } } } }
  }
}
"""
)

PULL_COMMITS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) { commits(first: $size, after: $cursor) { """
    + PAGE_INFO
    + """ nodes { commit { authoredDate message parents { totalCount } } } } }
  }
}
"""
)

PULL_VERDICTS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) { verdicts: reviews(first: $size, after: $cursor) { """
    + PAGE_INFO
    + VERDICT_FIELDS
    + """ } }
  }
}
"""
)

PULL_FILES = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) { files(first: $size, after: $cursor) { """
    + PAGE_INFO
    + """ nodes { path } } }
  }
}
"""
)

DEPLOYMENTS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    deployments(first: $size, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      totalCount
      """
    + PAGE_INFO
    + """
      nodes { environment createdAt statuses(first: 100) { pageInfo { hasNextPage } nodes { state } } }
    }
  }
}
"""
)

LABELLED = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $label: String!, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    issues(first: $size, after: $cursor, filterBy: {labels: [$label], since: $since},
           orderBy: {field: UPDATED_AT, direction: DESC}) {
      """
    + PAGE_INFO
    + """
      nodes { number createdAt closedAt comments(first: 50) { """
    + PAGE_INFO
    + """ nodes { body createdAt } } }
    }
  }
}
"""
)

LABELLED_COMMENTS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) { comments(first: $size, after: $cursor) { """
    + PAGE_INFO
    + """ nodes { body createdAt } } }
  }
}
"""
)

FILED = (
    "number repository { nameWithOwner } authorAssociation body author { __typename login }"
    " labels(first: 100) { pageInfo { hasNextPage } nodes { name } }"
)

COMMENT_FIELDS = " nodes { body authorAssociation author { __typename login } }"

COMMENTS = " comments(first: $size) { " + PAGE_INFO + COMMENT_FIELDS + " }"

BATCH = 10

DECIDED = (
    "query($owner: String!, $name: String!, $size: Int!, "
    + ", ".join(f"$n{k}: Int!" for k in range(BATCH))
    + ") {\n  repository(owner: $owner, name: $name) {\n"
    + "".join(f"    p{k}: pullRequest(number: $n{k}) {{ ...decided }}\n" for k in range(BATCH))
    + """  }
}
fragment decided on PullRequest {
  author { __typename login }
  mergeCommit {
    message
    author { user { login } }
    authors(first: 100) { pageInfo { hasNextPage } nodes { user { login } } }
  }
 """
    + COMMENTS
    + """
  closingIssuesReferences(first: 20) { pageInfo { hasNextPage } nodes { ...filed parent { ...filed } } }
}
fragment filed on Issue { """
    + FILED
    + COMMENTS
    + " }\n"
)

THREAD_COMMENTS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    thread: issueOrPullRequest(number: $number) {
      ... on Issue { comments(first: $size, after: $cursor) { """
    + PAGE_INFO
    + COMMENT_FIELDS
    + """ } }
      ... on PullRequest { comments(first: $size, after: $cursor) { """
    + PAGE_INFO
    + COMMENT_FIELDS
    + """ } }
    }
  }
}
"""
)

LABELERS = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      timelineItems(itemTypes: [LABELED_EVENT], first: $size, after: $cursor) { """
    + PAGE_INFO
    + """ nodes { ... on LabeledEvent { label { name } actor { __typename login } } } }
    }
  }
}
"""
)

PERMISSION = """
query($owner: String!, $name: String!, $login: String!) {
  repository(owner: $owner, name: $name) {
    collaborators(login: $login, first: 1) { edges { permission } }
  }
}
"""

SIZES = {
    DECIDED: 50,
    THREAD_COMMENTS: 100,
    LABELERS: 100,
    RELEASES: 100,
    COMPARE: 100,
    PULLS: 50,
    PULL_COMMITS: 100,
    PULL_VERDICTS: 100,
    PULL_FILES: 100,
    ISSUE_COMMENTS: 100,
    DEPLOYMENTS: 100,
    LABELLED: 50,
    LABELLED_COMMENTS: 100,
}


def fetch(
    repo: RepoName,
    window: Window,
    environments: frozenset[str],
    incident: str,
    blocker: str | None,
    run: Runner = gh_graphql,
    bots: frozenset[str] = frozenset(),
    decided: bool = False,
) -> Data:
    """What the measures read; decided adds spec 109's records of each PR merged in the
    window, which only Decided work credited and written as the decider and Merges by origin
    (its merge commit's message) read (`script trends` leaves them out). A blocker of None, the gate
    off, is no issue's label"""
    owner, _, name = repo.value.partition("/")
    base: Variables = {"owner": owner, "name": name}
    sizes = dict(SIZES)
    since = window.start.isoformat().replace("+00:00", "Z")

    def beside() -> tuple[list[Node], list[Node], list[Node]]:
        """The deployments, newest first, back to the window's start; with --environment, also
        back to a chosen environment's deployment, so one deployed only before the window still
        counts as deployed. Then the incident and blocker issues. None of them depends on the
        releases or the PRs, so they are read beside them (#2256)"""
        deploys = pages(
            run,
            DEPLOYMENTS,
            base,
            sizes,
            ["deployments"],
            "deployments",
            lambda n: (
                timestamp(n["createdAt"]) < window.start and (not environments or n["environment"] in environments)
            ),
        )
        incidents = labelled(run, base, sizes, incident, since)
        return deploys, incidents, [] if blocker is None else labelled(run, base, sizes, blocker, since)

    with ThreadPoolExecutor(max_workers=1) as side:
        later = side.submit(beside)
        found = fetch_releases_and_pulls(run, base, sizes, window, decided, bots)
        deploys, incidents, blockers = later.result()  # a failure above is raised once this read ends
    releases, shipped, hotfixes, pulls, decisions = found
    # Deployed by the window's end: with --until, a repo that first deployed later still
    # counted its releases then
    chosen = [d for d in deploys if not environments or d["environment"] in environments]
    deployed = any(timestamp(d["createdAt"]) <= window.end for d in chosen)
    in_window = [d for d in chosen if timestamp(d["createdAt"]) in window]
    for d in in_window:
        if d["statuses"]["pageInfo"]["hasNextPage"] and not succeeded(d):
            raise ShipmillError(
                f"a deployment to {d['environment']} at {d['createdAt']} has over 100 statuses, none a success"
            )

    data = Data(releases, shipped, hotfixes, pulls, deployed, in_window, incidents, blockers, bots, decisions)
    each(lambda closed: issue_comments(run, sizes, closed, bots), closed_issues(data, window))
    return data


Fetched = tuple[list[Release], dict[str, set[str]], set[str], list[Node], dict[int, Decision]]


def fetch_releases_and_pulls(
    run: Runner, base: Variables, sizes: Sizes, window: Window, decided: bool, bots: frozenset[str]
) -> Fetched:
    """fetch's releases, the commits each in the window ships and its hotfixes, the merged PRs
    back to the oldest of those commits, and with decided their deciders' records"""
    # Every release: a release's previous version may be older than any date cutoff
    releases = stable_releases(pages(run, RELEASES, base, sizes, ["releases"], "releases"))
    recent = [r for r in releases if r.published in window]

    def release_reads(release: Release) -> tuple[list[Node] | None, bool]:
        """The commits the release adds over its previous stable version (None without one),
        and whether it is a hotfix"""
        head = f"refs/tags/{release.tag}"
        prev = previous(release, releases)
        commits = None
        if prev is not None:
            what = f"the commits {release.tag} adds over {prev.tag}"
            variables: Variables = {**base, "base": f"refs/tags/{prev.tag}", "head": head}
            commits = pages(run, COMPARE, variables, sizes, ["base", "compare", "commits"], what)
        hotfix = False
        if release.version is not None and release.version[2] > 0:
            major, minor, _ = release.version
            variables = {**base, "branch": f"refs/heads/release/{major}.{minor}", "head": head}
            line = repository(run, LINE, variables)["line"]  # one status, nothing to page or shrink
            hotfix = line is not None and line["compare"]["status"] in ("IDENTICAL", "BEHIND")
        return commits, hotfix

    shipped: dict[str, set[str]] = {}
    hotfixes: set[str] = set()
    oldest = window.start
    for release, (commits, hotfix) in zip(recent, each(release_reads, recent), strict=True):
        if commits is not None:
            shipped[release.tag] = {c["oid"] for c in commits}
            oldest = min([oldest, *(timestamp(c["committedDate"]) for c in commits)])
        if hotfix:
            hotfixes.add(release.tag)

    # Merged PRs, newest update first, back to the oldest commit a release in the window
    # shipped (a merge's commit date is its merge time; a day covers clock skew)
    cutoff = oldest - dt.timedelta(days=1)
    pulls = pages(run, PULLS, base, sizes, ["pullRequests"], "merged pull requests", lambda n: older(n, cutoff))

    def pull_reads(pr: Node) -> bool:
        """Page the PR's commits, and for one merged in the window what its measures read;
        whether it was merged in the window"""
        pull_commits(run, base, sizes, pr, window)
        if not merged(pr, window):
            return False
        made = agent_made(pr)
        if made or decided:  # the agent quality measures and spec 109's approvers read all its reviews
            extend(run, base, sizes, pr, "verdicts", PULL_VERDICTS, f"the reviews of PR #{pr['number']}")
        if made:  # the agent quality measures read its files
            extend(run, base, sizes, pr, "files", PULL_FILES, f"the changed files of PR #{pr['number']}")
        return True

    # the PRs merged in the window, whose deciders spec 109 reads
    todo = [pr for pr, inside in zip(pulls, each(pull_reads, pulls), strict=True) if inside and decided]
    return releases, shipped, hotfixes, pulls, decisions_of(run, base, sizes, todo, bots)


def decisions_of(
    run: Runner, base: Variables, sizes: Sizes, pulls: Sequence[Node], bots: frozenset[str]
) -> dict[int, Decision]:
    """Spec 109: each PR's records, read BATCH PRs to a DECIDED query; a batch short of BATCH
    asks its last PR again in the free places. The batches' queries run at once (each), and
    their records are read in the batches' order, so an issue or a person is read once"""
    decisions: dict[int, Decision] = {}
    threads: dict[int, Thread] = {}
    permissions: dict[str, str] = {}
    batches = [pulls[start : start + BATCH] for start in range(0, len(pulls), BATCH)]

    def deciders(batch: Sequence[Node]) -> dict[str, Any]:
        numbers = [pr["number"] for pr in batch]
        padded = numbers + [numbers[-1]] * (BATCH - len(numbers))
        variables: Variables = {**base, **{f"n{k}": n for k, n in enumerate(padded)}}
        what = f"the deciders of PRs {', '.join(f'#{n}' for n in numbers)}"
        return sized(run, DECIDED, variables, sizes, what)

    for batch, found in zip(batches, each(deciders, batches), strict=True):
        for k, pr in enumerate(batch):
            node = dig(found, [f"p{k}"], f"the deciders of PR #{pr['number']}")
            decisions[pr["number"]] = decision(run, base, sizes, pr, node, threads, permissions, bots)
    return decisions


def decision(
    run: Runner,
    base: Variables,
    sizes: Sizes,
    pr: Node,
    found: Node,
    threads: dict[int, Thread],
    permissions: dict[str, str],
    bots: frozenset[str],
) -> Decision:
    """Spec 109: the records that name a PR's deciders (spec 049) and its merge commit's
    credit, from its DECIDED node. threads and permissions are shared across PRs, so an issue
    or a person is read once"""
    number = pr["number"]
    merge = found["mergeCommit"]
    if merge is not None and merge["authors"]["pageInfo"]["hasNextPage"]:
        raise ShipmillError(f"the merge commit of PR #{number} has over 100 authors")
    closes = found["closingIssuesReferences"]
    if closes["pageInfo"]["hasNextPage"]:
        raise ShipmillError(f"PR #{number} closes over 20 issues")
    repo = f"{base['owner']}/{base['name']}".lower()
    issues: list[Thread] = []
    for node in closes["nodes"]:
        if home(node) != repo:
            continue  # an issue of another repo: its records are that repo's
        parent = node["parent"]
        for one in (node, parent if parent is not None and home(parent) == repo else None):
            if one is None or any(i.number == one["number"] for i in issues):
                continue
            if one["number"] not in threads:
                threads[one["number"]] = thread(run, base, sizes, one)
            issues.append(threads[one["number"]])
    held: dict[str, str] = {}
    for issue in issues:
        who = accepter(issue, bots)
        if who is not None:
            key = who["login"].lower()
            if key not in permissions:
                permissions[key] = permission(run, base, who["login"])
            held[key] = permissions[key]
    comments = thread_comments(run, base, sizes, number, found["comments"])
    return Decision(found["author"], list(pr["verdicts"]["nodes"]), comments, issues, merge, held)


def home(node: Node) -> str:
    """The repo an issue is of, lowercased"""
    return str(dig(node, ["repository"], f"issue #{node['number']}")["nameWithOwner"]).lower()


def thread(run: Runner, base: Variables, sizes: Sizes, node: Node) -> Thread:
    """An issue as FILED gives it, with the rest of its comments, and for an opportunity
    labelled planned the actors of its `labeled` events adding planned"""
    number = node["number"]
    if node["labels"]["pageInfo"]["hasNextPage"]:
        raise ShipmillError(f"issue #{number} has over 100 labels")
    # spec 151: a label's name is compared by `LabelName.key` alone
    labels = frozenset(LabelName(str(label["name"])).key for label in node["labels"]["nodes"])
    labelers: list[Node | None] = []
    if {OPPORTUNITY, PLANNED} <= labels:
        what = f"the label events of #{number}"
        events = pages(run, LABELERS, {**base, "number": number}, sizes, ["issue", "timelineItems"], what)
        planned = LabelName(PLANNED)
        labelers = [e["actor"] for e in events if LabelName(str(e["label"]["name"])) == planned]
    comments = thread_comments(run, base, sizes, number, node["comments"])
    return Thread(
        number, node["author"], str(node["authorAssociation"]), node["body"] or "", labels, comments, labelers
    )


def thread_comments(run: Runner, base: Variables, sizes: Sizes, number: int, first: Node) -> list[Node]:
    """Every comment on the issue or PR number, oldest first, from its first page to its last"""
    what = f"the comments on #{number}"
    path = ["thread", "comments"]
    connection = first
    nodes: list[Node] = list(connection["nodes"])
    seen: set[str] = set()
    while connection["pageInfo"]["hasNextPage"]:
        cursor = advance(connection["pageInfo"]["endCursor"], seen, what)
        variables: Variables = {**base, "number": number, "cursor": cursor}
        connection = dig(sized(run, THREAD_COMMENTS, variables, sizes, what), path, what)
        nodes += connection["nodes"]
    return nodes


def permission(run: Runner, base: Variables, login: str) -> str:
    """The person's permission on the repo, lowercased (admin, maintain, write, triage, read),
    or none when they aren't a collaborator"""
    collaborators = repository(run, PERMISSION, {**base, "login": login}).get("collaborators")
    if collaborators is None:
        raise ShipmillError(f"GitHub returned no collaborators for {login}'s permission")
    edges = collaborators["edges"]
    return str(edges[0]["permission"]).lower() if edges else "none"


def issue_comments(run: Runner, sizes: Sizes, closed: Closed, bots: frozenset[str]) -> None:
    """Page a counted issue's comments forwards, oldest first, while none is an agent's and
    none came after its release: only those can end Issue to first agent comment"""
    issue = closed.issue
    comments = issue["comments"]
    seen: set[str] = set()
    where = issue["repository"]
    base: Variables = {"owner": where["owner"]["login"], "name": where["name"]}
    what = f"comments on {issue['url']}"
    while comments["pageInfo"]["hasNextPage"] and not any(
        agent_wrote(c, bots) or timestamp(c["createdAt"]) > closed.release.published for c in comments["nodes"]
    ):
        cursor = advance(comments["pageInfo"]["endCursor"], seen, what)
        variables: Variables = {**base, "number": issue["number"], "cursor": cursor}
        page = dig(sized(run, ISSUE_COMMENTS, variables, sizes, what), ["issue", "comments"], what)
        comments["nodes"] = comments["nodes"] + page["nodes"]
        comments["pageInfo"] = page["pageInfo"]


def extend(
    run: Runner,
    base: Variables,
    sizes: Sizes,
    pr: Node,
    key: str,
    query: str,
    what: str,
    stop: Callable[[], bool] = lambda: False,
) -> None:
    """Page the PR's connection at key forwards to its end, or until stop() holds"""
    connection = pr[key]
    seen: set[str] = set()
    while connection["pageInfo"]["hasNextPage"] and not stop():
        cursor = advance(connection["pageInfo"]["endCursor"], seen, what)
        variables: Variables = {**base, "number": pr["number"], "cursor": cursor}
        page = dig(sized(run, query, variables, sizes, what), ["pullRequest", key], what)
        connection["nodes"] = connection["nodes"] + page["nodes"]
        connection["pageInfo"] = page["pageInfo"]


def pull_commits(run: Runner, base: Variables, sizes: Sizes, pr: Node, window: Window | None = None) -> None:
    """Page the PR's commits forwards while none carries an agent's mark, and to their end for
    an agent's PR merged in the window, whose fix commits are counted (the retro gives none)"""
    what = f"the commits of PR #{pr['number']}"

    def done() -> bool:
        return agent_made(pr) and (window is None or not merged(pr, window))

    extend(run, base, sizes, pr, "commits", PULL_COMMITS, what, done)


def older(node: Node, cutoff: dt.datetime) -> bool:
    return timestamp(node["updatedAt"]) < cutoff


def labelled(run: Runner, base: Variables, sizes: Sizes, label: str, since: str) -> list[Node]:
    """Issues with the label updated since, each with its comments up to the first
    "healthy again" one (paged forwards only while none is found)"""
    what = f"issues labelled {label}"
    issues = pages(run, LABELLED, {**base, "label": label, "since": since}, sizes, ["issues"], what)
    for issue in issues:
        comments = issue["comments"]
        seen: set[str] = set()
        while comments["pageInfo"]["hasNextPage"] and not any(
            grammar.HEALTHY_AGAIN.match(c["body"]) for c in comments["nodes"]
        ):
            cursor = advance(comments["pageInfo"]["endCursor"], seen, f"comments on #{issue['number']}")
            variables: Variables = {**base, "number": issue["number"], "cursor": cursor}
            page = dig(sized(run, LABELLED_COMMENTS, variables, sizes, what), ["issue", "comments"], what)
            comments["nodes"] = comments["nodes"] + page["nodes"]
            comments["pageInfo"] = page["pageInfo"]
    return issues
