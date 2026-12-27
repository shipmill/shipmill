"""Product intake's GraphQL queries and their page sizes.

Lifted from `state/intake.py` (spec 169, slice 15).
"""

from shipmill.domain.items.item_rules import PROJECT_LABEL
from shipmill.domain.items.project_rows import HEAD_PRS

# #1459: GitHub charges a query its worst-case requests over 100, rounded, at least 1 point: one
# request per connection, times the nodes of the connections it sits in, whatever its own first
# or last. A page of issues with labels and comments nested costs 1 + 2 x ISSUE_PAGE requests, so
# 70 (141) is 1 point where 75 (151) is 2; the nested connections' sizes cost no request, and a
# connection with none nested is 1 request at any size, so those read 100 a page, GitHub's most
ISSUE_PAGE = 70
PAGE = 100
# A comment with its author, so a triage verdict counts only from a trusted one (D-16, #1374)
# databaseId and lastEditedAt bind a person's comment to its reading (spec 160 section 3)
COMMENT_FIELDS = "body createdAt author { __typename login } authorAssociation databaseId lastEditedAt"
COMMENTS = f"comments(last: {PAGE}) {{ pageInfo {{ hasPreviousPage startCursor }} nodes {{ {COMMENT_FIELDS} }} }}"
OLDER = f"comments(last: {PAGE}, before: $cursor) {{ pageInfo {{ hasPreviousPage startCursor }} nodes {{ "
ISSUE_FIELDS = (
    """
        number title url state stateReason closedAt createdAt lastEditedAt body milestone { title } parent { number }
        author { __typename login } authorAssociation
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        reactions(content: THUMBS_UP) { totalCount }
        """
    + COMMENTS
    + """
"""
)
OPEN_ISSUES = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    hasDiscussionsEnabled
    issues(states: OPEN, first: """
    + str(ISSUE_PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + ISSUE_FIELDS
    + """      }
    }
  }
}
"""
)
OPPORTUNITIES = (
    """
query($owner: String!, $name: String!, $label: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: [$label], first: """
    + str(ISSUE_PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + ISSUE_FIELDS
    + """      }
    }
  }
}
"""
)
DISCUSSIONS = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    discussions(first: """
    + str(PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url closed category { name } reactions(content: THUMBS_UP) { totalCount }
        author { __typename login }
      }
    }
  }
}
"""
)
OLDER_COMMENTS = (
    """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      """
    + OLDER
    + COMMENT_FIELDS
    + """ } }
    }
  }
}
"""
)
MEMBER_THUMBS = "... on Issue { reactions(content: THUMBS_UP) { totalCount } }"
TAG_NODES = "nodes { name target { ... on Tag { tagger { date } } ... on Commit { committedDate } } }"
TAGS = (
    """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    tags: refs(refPrefix: "refs/tags/", last: 50, orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      pageInfo { hasPreviousPage startCursor }
      """
    + TAG_NODES
    + """
    }
  }
}
"""
)
HELD_ITEM = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    issueOrPullRequest(number: $number) { ... on Issue { state closedAt } ... on PullRequest { state closedAt } }
  }
}
"""
PLAN_ISSUES = (
    """
query($owner: String!, $name: String!, $label: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: [$label], first: """
    + str(ISSUE_PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url state stateReason closedAt createdAt lastEditedAt body
        author { __typename login } authorAssociation
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        """
    + COMMENTS
    + """
      }
    }
  }
}
"""
)
OLDER_PLAN_COMMENTS = (
    """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      """
    + OLDER
    + COMMENT_FIELDS
    + """ } }
    }
  }
}
"""
)
PULLS = (
    """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    specs: object(expression: "HEAD:docs/specs") { ... on Tree { entries { name object { ... on Blob { text } } } } }
    pullRequests(states: OPEN, first: """
    + str(PAGE)
    + """, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number body }
    }
  }
}
"""
)


PARENT_FIELDS = (
    "number state author { __typename login } authorAssociation "
    "labels(first: 100) { pageInfo { hasNextPage } nodes { name } } repository { nameWithOwner }"
)
# The page sizes keep each read to a few of the host's rate-limit points (#1459): GitHub charges
# a query by its worst case, one request per node of each nested connection, so a page of heads
# with their sub-issues and those sub-issues' own is small; tests/test_intake_projects.py pins them
PROJECT_PAGE = 10  # heads per page of the checkout's own read
PRODUCT_HEADS = 25  # open heads per repo in a product count, refused past it
# sub-issues of a head, and of each of its sub-issues (the check issue's parts); the checkout's
# own read pages a head or check issue with more (#1827, read_in_full), a product count refuses it
PROJECT_SUBS = 20
PROJECT_PARTS = 10
# the pull requests that close the head or one of its sub-issues, read for an open head of the
# checkout's own only (the idle read); a part's pull request moves the part's own updatedAt
LINKED = "closedByPullRequestsReferences(first: 5, includeClosedPrs: true) { nodes { updatedAt } }"
WORK = (
    f"prs: timelineItems(itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT], first: {HEAD_PRS}) {{"
    " pageInfo { hasNextPage endCursor } nodes {"
    " ... on CrossReferencedEvent { willCloseTarget isCrossRepository"
    " source { ... on PullRequest { number state title body mergedAt updatedAt } } }"
    " ... on ConnectedEvent { subject { ... on PullRequest { number state mergedAt updatedAt } } } } }"
)


def more_work(number: int) -> str:
    """#3738: the page of head #number's linked pull requests (WORK) after $cursor. The number stands in the
    query, since `shipmill gh --product` sends each variable as a string"""
    return (
        "query($owner: String!, $name: String!, $cursor: String!) { repository(owner: $owner, name: $name) {"
        f" issue(number: {number}) {{ {WORK.replace(f'first: {HEAD_PRS}', f'first: {HEAD_PRS}, after: $cursor')} }}"
        " } }"
    )


PART_FIELDS = "number state updatedAt"  # a check issue's part's fields
# #1827: a connection with more than its first read is read again in full by a follow-up query
# on its one issue, in pages of PROJECT_SUBS sub-issues of a head, PARTS_PAGE parts of a check
PARTS_PAGE = 100
ISSUE_SUBS = (
    "query($owner: String!, $name: String!, $number: Int!, $first: Int!, $cursor: String) {"
    " repository(owner: $owner, name: $name) { issue(number: $number) {"
    " subIssues(first: $first, after: $cursor) { totalCount pageInfo { hasNextPage endCursor }"
    " nodes { FIELDS } } } } }"
)


def sub_fields(linked: str, summary: bool) -> str:
    """A head's sub-issue's fields, as GraphQL text (head_fields' linked and summary)"""
    parts = (
        "subIssuesSummary { total completed }"
        if summary
        else f"subIssues(first: {PROJECT_PARTS}) {{ totalCount nodes {{ {PART_FIELDS} }} }}"
    )
    return f"number title body state updatedAt author {{ __typename login }} {linked}\n    {parts}"


def head_fields(linked: str, summary: bool = False, work: bool = True) -> str:
    """A head's fields, as GraphQL text; linked adds the head's and its sub-issues' pull requests;
    work the head's linked ones (WORK); summary reads each sub-issue's own sub-issues as counts
    (subIssuesSummary), no connection"""
    work_fields = WORK if work else ""
    return f"""
number title body state stateReason createdAt closedAt author {{ __typename login }} authorAssociation {linked}
{work_fields}
parent {{ number }}
labels(first: 100) {{ pageInfo {{ hasNextPage }} nodes {{ name }} }}
timelineItems(itemTypes: [LABELED_EVENT], first: 20) {{
  nodes {{ ... on LabeledEvent {{ createdAt label {{ name }} actor {{ __typename login }} }} }}
}}
comments(last: 30) {{ nodes {{ {COMMENT_FIELDS} }} }}
subIssues(first: {PROJECT_SUBS}) {{
  totalCount
  nodes {{
    {sub_fields(linked, summary)}
  }}
}}
"""


# a closed head's and a product count's: the states alone, a check issue's parts as counts, so
# an owner's repos cost a point or two (a part closed as not planned that GitHub doesn't count
# completed leaves the head active: counted, never a slot given away)
COUNT_FIELDS = head_fields("", summary=True)  # an open head's of another repo of the product
LOCAL_FIELDS = head_fields(LINKED)  # an open head's of the checkout's own
CLOSED_FIELDS = head_fields("", summary=True, work=False)  # a closed head's: its work is no longer read


def projects_query(states: str, fields: str) -> str:
    """One page of the checkout's heads in states, oldest first; the closed ones since $since"""
    return (
        "query($owner: String!, $name: String!, $since: DateTime, $cursor: String) {"
        " repository(owner: $owner, name: $name) {"
        f' issues(labels: ["{PROJECT_LABEL}"], states: {states}, first: {PROJECT_PAGE}, after: $cursor,'
        " filterBy: {since: $since}, orderBy: {field: CREATED_AT, direction: ASC}) {"
        " pageInfo { hasNextPage endCursor } nodes { " + fields + " } } } }"
    )


OPEN_HEADS = projects_query("OPEN", LOCAL_FIELDS)
CLOSED_HEADS = projects_query("CLOSED", CLOSED_FIELDS)


OPEN_PLAN_ISSUES = PLAN_ISSUES.replace(
    "issues(labels: [$label], first:", "issues(labels: [$label], states: OPEN, first:"
)
if OPEN_PLAN_ISSUES == PLAN_ISSUES:
    raise RuntimeError("OPEN_PLAN_ISSUES no longer narrows PLAN_ISSUES to open plans")
GOAL_REVIEWS = """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: ["goal-review"], first: 100, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor } nodes { number body author { __typename login } }
    }
  }
}
"""
# #2554: state labels (spec 117) add several label events per state change, so an issue's label
# events are read GitHub's most at a time, at no extra request (#1459), and paged back only for
# an issue whose window holds no accept-label event
LABEL_EVENTS = "pageInfo { hasPreviousPage startCursor } nodes { ... on LabeledEvent { createdAt label { name } } }"
ACCEPTED_OPPORTUNITIES = (
    """
query($owner: String!, $name: String!, $label: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issues(labels: [$label], states: OPEN, first: 50, after: $cursor, orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number parent { number }
        timelineItems(itemTypes: [LABELED_EVENT], last: """
    + str(PAGE)
    + ") { "
    + LABEL_EVENTS
    + """ }
      }
    }
  }
}
"""
)
OLDER_LABEL_EVENTS = (
    """
query($owner: String!, $name: String!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      timelineItems(itemTypes: [LABELED_EVENT], last: """
    + str(PAGE)
    + ", before: $cursor) { "
    + LABEL_EVENTS
    + """ }
    }
  }
}
"""
)

# The product home's config on its default branch (HEAD), read in a component (spec 101)
HOME_CONFIG = (
    "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) "
    '{ object(expression: "HEAD:.github/shipmill.toml") { ... on Blob { text } } } }'
)

# One plan issue with the fields PLAN_ISSUES reads of each (spec 122)
ONE_PLAN = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { "
    "issue(number: $number) { number title url state stateReason closedAt createdAt lastEditedAt body "
    "author { __typename login } authorAssociation labels(first: 100) { pageInfo { hasNextPage } nodes { name } } "
    f"{COMMENTS} }} }} }}"
)
