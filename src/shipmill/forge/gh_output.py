"""Spec 166, F-9: forge's reading of gh's and GitHub's text with `re`, the one forge module on
`RE_ALLOWED`: gh's error text (a transient failure, a client error, a rate limit), the status
line `gh api --include` prints, the lines shipmill's own budget says, and the words of a gh call
the budget and the kinds read (an endpoint, a bucket's name). Each pattern is lifted as it was
from `scripts/gh_call.py`, `github_budget.py`, `gh_kind.py` and `app_gh.py`"""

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
GH_STATUS_LINE = re.compile(r"HTTP/\d+(?:\.\d+)? (\d{3})\b[^\n]*\n")
GH_LIMIT_NAMED = re.compile(r"rate limited: resets in \d+ s$")
# the gh budget shim's line (spec 114, S-114-6): it already ran the call again after a wait,
# so gh_call adds none (S-011-23)
GH_BUDGET_WAITED = re.compile(r"GitHub's secondary limit refused gh on ")

# -- GitHub's limits, lifted from github_budget.py (spec 114, spec 155) ---------------------------

RATE_LIMITED = re.compile(r'"type"\s*:\s*"RATE_LIMITED"')  # a GraphQL answer refused on the primary limit
PRIMARY = re.compile(r"API rate limit (?:already )?exceeded", re.IGNORECASE)
SECONDARY = re.compile(r"secondary rate limit", re.IGNORECASE)
HTTP_STATUS = re.compile(r"\bHTTP (\d{3})\b")  # the status gh names in its error

# -- a gh call's words: a bucket's name, and the endpoints the kinds read ------------------------

BUCKET = re.compile(r"host|app-[1-9][0-9]*-[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?")  # EMU owners carry `_`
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
