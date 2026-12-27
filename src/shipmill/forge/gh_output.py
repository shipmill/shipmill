"""Spec 166, F-9: forge's reading of gh's and GitHub's text with `re`, the one forge module on
`RE_ALLOWED`: gh's error text (a transient failure, a client error, a rate limit), the status
line `gh api --include` prints, the lines shipmill's own budget says, and the words of a gh call
the budget and the kinds read (an endpoint), and a merge's words. Each pattern is lifted as it was
from `scripts/gh_call.py`, `github_budget.py`, `gh_kind.py` and the module `shipmill gh` was"""

import re

# -- gh's output, lifted from scripts/gh_call.py (S-011-11, S-011-21 to S-011-23) ----------------

# a failure whose stderr names one of these is transient: a server error, a timeout, a reset
# or refused connection, or a cut-off response
GH_TRANSIENT = re.compile(
    r"\bHTTP 5\d\d\b|\btime(?:d )?out\b|deadline exceeded|connection (?:reset|refused)|unexpected EOF",
    re.IGNORECASE,
)
GH_CLIENT_ERROR = re.compile(r"\bHTTP 4\d\d\b")  # auth, not found, a rate limit, a bad query: never retried
# the status line gh prints first with --include: "HTTP/2.0 429 Too Many Requests"
GH_UNAVAILABLE = re.compile(r"\(HTTP 5\d\d\)")  # gh's stderr for a 5xx, as `gh: Bad Gateway (HTTP 502)`
GH_STATUS_LINE = re.compile(r"HTTP/\d+(?:\.\d+)? (\d{3})\b[^\n]*\n")
GH_LIMIT_NAMED = re.compile(r"rate limited: resets in \d+ s$")
# the gh budget shim's line (spec 114, S-114-6): it already ran the call again after a wait,
# so gh_call adds none (S-011-23)
GH_BUDGET_WAITED = re.compile(r"GitHub's secondary limit refused gh on ")

# -- GitHub's limits, lifted from github_budget.py (spec 114, spec 155) ---------------------------

RATE_LIMITED = re.compile(r'"type"\s*:\s*"RATE_LIMITED"')  # a GraphQL answer refused on the primary limit
LIMIT_SAID = re.compile(r"\brate limit\b", re.IGNORECASE)  # either limit, as the REST API's answer says it
PRIMARY = re.compile(r"API rate limit (?:already )?exceeded", re.IGNORECASE)
SECONDARY = re.compile(r"secondary rate limit", re.IGNORECASE)
HTTP_STATUS = re.compile(r"\bHTTP (\d{3})\b")  # the status gh names in its error

# -- a gh call's words: the endpoints the kinds read -----------------------------------------------

MERGE = re.compile(r"repos/([^/]+/[^/]+)/pulls/(\d+)/merge")
API_HOST = re.compile(r"^https?://api\.github\.com/", re.IGNORECASE)
# `gh api` POST endpoints that create a comment, an issue, or a pull request, and the one POST
# that only adds labels, which adds nothing for a label already there
MARKED_POSTS = (
    re.compile(r"repos/[^/]+/[^/]+/issues"),
    re.compile(r"repos/[^/]+/[^/]+/pulls"),
    re.compile(r"repos/[^/]+/[^/]+/issues/\d+/comments"),
)
LABELS_POST = re.compile(r"repos/[^/]+/[^/]+/issues/\d+/labels")


def status_named(stderr: str) -> int | None:
    """The status gh names in its error (`HTTP 404`), None when it names none"""
    found = HTTP_STATUS.search(stderr)
    return int(found.group(1)) if found else None


# -- a merge's words, for `forge.gh_merge`, of `shipmill gh` (S-030-13, S-030-24) -------------

REPO_NAMED = re.compile(r"(?:github\.com/)?([A-Za-z0-9-]+/[A-Za-z0-9._-]+)", re.IGNORECASE)  # gh's -R value
PULL_URL = re.compile(r"https?://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/pull/([1-9][0-9]*)(?:[/?#].*)?")
# GitHub reads the number with leading zeros (pulls/007 is #7), so they don't hide a merge
MERGE_PATH = re.compile(r"repos/([^/]+)/([^/]+)/pulls/0*([1-9][0-9]*)/merge/?")
FULL_SHA = re.compile(r"[0-9a-fA-F]{40}")

# -- a text write's words, for `forge.gh_text` ---------------------------------------------------

# an endpoint in a repo, and an item's URL, whose repo gh writes to whatever repo it works on (S-081-3)
REPOS_PATH = re.compile(r"repos/([^/]+)/([^/]+)(?:/.*)?", re.IGNORECASE)
TARGET_URL = re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/(?:issues|pull)/.*", re.I)
ANY_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
QUERY = re.compile(r"[?#]")  # where an endpoint's path ends
NUMBER = re.compile(r"#?([1-9][0-9]*)")
ITEM_URL = re.compile(r"https?://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9._-]+)/(?:issues|pull)/([1-9][0-9]*)(?:[/?#].*)?")
# the REST endpoints that create a record with a body, and those that edit one
API_CREATES = re.compile(
    r"repos/([^/]+/[^/]+)/(?:issues|issues/[0-9]+/comments|pulls|pulls/[0-9]+/comments"
    r"|pulls/[0-9]+/comments/[0-9]+/replies|pulls/[0-9]+/reviews)",
    re.IGNORECASE,
)
API_EDITS = re.compile(
    r"repos/([^/]+/[^/]+)/(?:issues/[0-9]+|pulls/[0-9]+|issues/comments/[0-9]+|pulls/comments/[0-9]+"
    r"|pulls/[0-9]+/reviews/[0-9]+)",
    re.IGNORECASE,
)
API_REVIEW_EVENTS = re.compile(r"repos/[^/]+/[^/]+/pulls/[0-9]+/reviews/[0-9]+/events", re.IGNORECASE)
API_ITEM = re.compile(r"repos/([^/]+/[^/]+)/(?:issues|pulls)/0*([1-9][0-9]*)(?=/|\Z)", re.IGNORECASE)
API_PULLS = re.compile(r"(?:repos/[^/]+/[^/]+|repositories/[^/]+)/pulls(?:/.*)?", re.IGNORECASE)
API_BY_ID = re.compile(r"repositories/[0-9]+/(?:issues|pulls)(?=/|\Z)", re.IGNORECASE)
API_LABELS = re.compile(r"repos/[^/]+/[^/]+/issues/[0-9]+/labels(?:/(.+))?", re.IGNORECASE)
MUTATIONS = re.compile(  # each writes a body
    r"\b(addComment|updateIssueComment|createIssue|updateIssue|createPullRequest|updatePullRequest"
    r"|addPullRequestReview|submitPullRequestReview|updatePullRequestReview|addPullRequestReviewComment"
    r"|addPullRequestReviewThread|addDiscussionComment|updateDiscussionComment|createDiscussion"
    r"|updateDiscussion)\b"
)

# -- what lands on a branch, for `forge.gh_landing` ------------------------------------------------

HEADS = re.compile(r"^(?:(?:refs/)?heads/)+", re.IGNORECASE)
NO_BRANCH = re.compile(  # what `git check-ref-format` refuses in a branch's name, or gh fills in
    r"[\x00-\x20\x7f~^:?*\[\\{]|\.\.|//|^/|[/.]$|\.lock$"
)
TYPED = re.compile(r"true|false|null|[+-]?\d+")  # what -F sends as JSON's own value, not as text
FILLED = re.compile(r"\{(?:owner|repo|branch)\}|:(?:owner|repo|branch)\b")  # gh's placeholders, old form too
FILLED_BRANCH = re.compile(r"\{branch\}|:branch\b")
GRAPHQL_TEXT = re.compile(  # a block string, a string, a comment
    r'"""(?:\\"""|.)*?"""|"(?:\\.|[^"\\\n\r])*"|#[^\n\r]*', re.DOTALL
)
GRAPHQL_MUTATION = re.compile(r"\bmutation\b")
PULL_LANDINGS = frozenset({"mergePullRequest", "enablePullRequestAutoMerge", "enqueuePullRequest"})
LANDINGS = re.compile(
    r"\b(?:mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest|mergeBranch|createCommitOnBranch"
    r"|createRef|updateRefs?|deleteRef|createLinkedBranch|updatePullRequestBranch)\b"
)
