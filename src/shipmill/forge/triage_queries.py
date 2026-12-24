"""The triage read's GraphQL queries and their page sizes: the open issues, recent closes and tags in
one first query, the follow-up pages, the numbered and the patched read (spec 103), and the states
of the items holds name.

Lifted from `state/triage.py` (spec 169, slice 7), which imports each name back.
"""

import json
from collections.abc import Sequence

from shipmill.domain.items.item_rules import DECIDED_LABEL
from shipmill.domain.items.item_text import Ref
from shipmill.forge.item_facts import (
    AUTHOR,
    COMMENT,
    COMMENTS_CAP,
    FIELD_NODES,
    NATIVE_FIELDS,
    OPEN_TIMELINE,
    accepted_fields,
    issue_fields,
)
from shipmill.forge.repo_reads import DECIDED_PRS_PAGE, TAG_NODES, TAGS_PAGE

CLOSED_REFS = """
          nodes {
            ... on CrossReferencedEvent {
              willCloseTarget isCrossRepository
              source { ... on PullRequest { number state title body } }
            }
          }
"""


# The fields only a forge with sub-issues and dependencies has: refusing one falls back
NATIVE_SCHEMA = (*NATIVE_FIELDS, "parent")


# The first query's page of them; more are paged with VETOABLE_PAGE. GitHub charges a request
# for each one's comments, so a page of 50 alone would tip the first query to 3 points (#1459)
VETOABLE_FIRST = 20


VETOABLE_LATER = 50  # VETOABLE_PAGE's page, a query of its own that costs 1 point at 50


VETOABLE_NODES = (
    "pageInfo { hasNextPage endCursor } nodes { number title comments(last: 50) { nodes { " + COMMENT + " } } }"
)


def vetoable(size: str, cursor: str = "") -> str:
    """The closed issues labelled decided and updated since $since, newest first"""
    return (
        f'vetoable: issues(states: CLOSED, labels: ["{DECIDED_LABEL}"], first: {size}{cursor},'
        " filterBy: {since: $since}, orderBy: {field: UPDATED_AT, direction: DESC}) { " + VETOABLE_NODES + " }"
    )


def open_issue_fields(native: bool) -> str:
    """An open issue's fields, as a connection's nodes; without ``native``, the text holds'
    only, for a forge or token that can't read blockedBy or subIssues"""
    return "\n      nodes {" + issue_fields(native, accepted=False) + "\n      }\n"  # S-165-8: as it was


def label_filter(labels: Sequence[str]) -> str:
    """The open issues' filter by --label (spec 046): those carrying any of the labels; none
    without one. Each label is a JSON string, so a quote in one can't end the query's"""
    return f", labels: [{', '.join(json.dumps(label) for label in labels)}]" if labels else ""


def first_query(native: bool, labels: Sequence[str] = ()) -> str:
    return (
        """
query($owner: String!, $name: String!, $size: Int!, $closed: Int!, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    open: issues(states: OPEN"""
        + label_filter(labels)
        + """, first: $size, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }"""
        + open_issue_fields(native)
        + (CLOSED_AND_TAGS.replace(CLOSED_FIELDS, CLOSED_FIELDS + CLOSED_NATIVE, 1) if native else CLOSED_AND_TAGS)
    )


def open_page(native: bool, labels: Sequence[str] = ()) -> str:
    return (
        """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    open: issues(states: OPEN"""
        + label_filter(labels)
        + """, first: $size, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }"""
        + open_issue_fields(native)
        + """
    }
  }
}
"""
    )


def native_page(field: str) -> str:
    """The next page of an issue's blockedBy or subIssues"""
    return (
        """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      """
        + field
        + "(first: $size, after: $cursor) { "
        + FIELD_NODES[field]
        + """ }
    }
  }
}
"""
    )


# Whether a closed issue has sub-issues, which makes it a parent whose ## Check a close may
# owe (spec 042): a native field, so the native first query alone asks for it
# A closed body's createdAt, lastEditedAt and author bind a person's body to its reading (spec 160)
CLOSED_FIELDS = "number title stateReason body createdAt lastEditedAt " + AUTHOR


CLOSED_NATIVE = " subIssues(first: 1) { totalCount }"


TAGS_AND_CLOSED = (
    """
    tags: refs(refPrefix: "refs/tags/", last: 50, orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      pageInfo { hasPreviousPage startCursor }
      """
    + TAG_NODES
    + """
    }
    closed: issues(states: CLOSED, first: $closed, orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes {
        """
    + CLOSED_FIELDS
    + """
        labels(first: 100) { pageInfo { hasNextPage } nodes { name } }
        comments(last: 5) { nodes { """
    + COMMENT
    + """ } }
        refs: timelineItems(itemTypes: [CROSS_REFERENCED_EVENT], first: 50) {
          pageInfo { hasNextPage endCursor }"""
    + CLOSED_REFS
    + """
        }
        timelineItems(itemTypes: [CLOSED_EVENT], last: 1) {
          nodes {
            ... on ClosedEvent {
              createdAt
              actor { __typename login }
              closer {
                __typename
                ... on PullRequest { number merged }
                ... on Commit { abbreviatedOid message }
              }
            }
          }
        }
      }
    }
    """
    + vetoable(str(VETOABLE_FIRST))
    + """
  }
}
"""
)


CLOSED_AND_TAGS = "\n    }" + TAGS_AND_CLOSED  # after the open issues' connection, which it closes


def numbered_query(native: bool, numbers: Sequence[int], first: bool) -> str:
    """Spec 103, Part 3: these open issues read by number, each as an alias i<N> with the
    fields the open issues' pages ask for and its state, so a closed one, a pull request, or a
    number GitHub doesn't know drops out; the first such query also reads the tags, the recent
    closes, and the closed decided issues, as the first query does"""
    aliases = "".join(
        f"\n    i{n}: issueOrPullRequest(number: {n}) {{ ... on Issue {{ state{issue_fields(native, False)}\n    }} }}"
        for n in numbers
    )
    if not first:
        head = "\nquery($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {"
        return head + aliases + "\n  }\n}\n"
    rest = TAGS_AND_CLOSED.replace(CLOSED_FIELDS, CLOSED_FIELDS + CLOSED_NATIVE, 1) if native else TAGS_AND_CLOSED
    declared = "$owner: String!, $name: String!, $closed: Int!, $since: DateTime!"
    return f"\nquery({declared}) {{\n  repository(owner: $owner, name: $name) {{" + aliases + rest


QUERY = first_query(native=True)


TEXT_QUERY = first_query(native=False)  # once the forge refused blockedBy or subIssues


# Follow-up queries, each run only for a connection that an earlier page reports as capped
# (comments: one that filled its page). Every query takes its page size as $size, which
# halves when GitHub rejects the page for its resource limits (see SIZES and sized)
OPEN_PAGE = open_page(native=True)


TEXT_OPEN_PAGE = open_page(native=False)


NATIVE_PAGES = {field: native_page(field) for field in NATIVE_FIELDS}


COMMENTS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      comments(last: $size, before: $cursor) { pageInfo { hasPreviousPage startCursor } nodes { """
    + COMMENT
    + """ } }
    }
  }
}
"""
)


TIMELINE_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      timelineItems(itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT], first: $size, after: $cursor) {
        pageInfo { hasNextPage endCursor }"""
    + OPEN_TIMELINE
    + """
      }
    }
  }
}
"""
)


REFS_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $number: Int!, $cursor: String!) {
  repository(owner: $owner, name: $name) {
    issue(number: $number) {
      refs: timelineItems(itemTypes: [CROSS_REFERENCED_EVENT], first: $size, after: $cursor) {
        pageInfo { hasNextPage endCursor }"""
    + CLOSED_REFS
    + """
      }
    }
  }
}
"""
)


VETOABLE_PAGE = (
    """
query($owner: String!, $name: String!, $size: Int!, $cursor: String!, $since: DateTime!) {
  repository(owner: $owner, name: $name) {
    """
    + vetoable("$size", ", after: $cursor")
    + """
  }
}
"""
)


# Each query's first page size, and what a page holds, for the error line. GitHub's rate limit
# charges a query by its worst case, not what it returns: a request for each connection per
# node of the connections it sits in, a point per 100 requests (#1459). An open issue's six
# connections cost 6 requests each, so a page of 100 cost 8 points a run even with 64 open
# issues; a page of 20 costs 2 in the first query and 1 in each later one. Older open issues
# carry more history too: a page of 100 tripped GitHub's resource limits on astral-sh/uv
OPEN_ISSUES_PAGE = 20


SIZES = {
    QUERY: OPEN_ISSUES_PAGE,
    TEXT_QUERY: OPEN_ISSUES_PAGE,
    OPEN_PAGE: OPEN_ISSUES_PAGE,
    TEXT_OPEN_PAGE: OPEN_ISSUES_PAGE,
    COMMENTS_PAGE: 100,
    TIMELINE_PAGE: 100,
    REFS_PAGE: 100,
    TAGS_PAGE: 100,
    VETOABLE_PAGE: VETOABLE_LATER,
    DECIDED_PRS_PAGE: 50,
    **{query: 100 for query in NATIVE_PAGES.values()},
}


# #1995: the open issues' numbers alone, a page of NUMBERS_PAGE, in the order the open issues'
# pages read them (newest first), so the issues past the first query's page are read by number
# beside each other rather than one cursor after another (--open-by-number). The oldest page
# is read beside the newest, so up to twice NUMBERS_PAGE less one open issues are listed in one
# round (the two pages must share a number to prove they meet)
NUMBERS_PAGE = 100


def numbers_query(labels: Sequence[str] = (), direction: str = "DESC") -> str:
    return (
        """
query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    open: issues(states: OPEN"""
        + label_filter(labels)
        + f""", first: {NUMBERS_PAGE}, after: $cursor, orderBy: {{field: CREATED_AT, direction: {direction}}}) {{
      totalCount
      pageInfo {{ hasNextPage endCursor }}
      nodes {{ number }}
    }}
  }}
}}
"""
    )


def states_query(ordered: list[Ref], labelled: frozenset[Ref] = frozenset()) -> str:
    """One query reading each ref's state, the i-th under alias r<i>, and the labels of an issue
    among ``labelled`` (#2054: whether a grouped request's opportunity closed planned)"""
    parts = []
    for i, ref in enumerate(ordered):
        o, n, k = ref
        labels = f" labels(first: {OPPORTUNITY_LABELS_READ}) {{ nodes {{ name }} }}" if ref in labelled else ""
        parts.append(
            f'r{i}: repository(owner: "{o}", name: "{n}") {{ issueOrPullRequest(number: {k}) '
            f"{{ __typename ... on Issue {{ state stateReason closedAt{labels} }}"
            " ... on PullRequest { state closedAt } } }"
        )
    return "{" + " ".join(parts) + "}"


# Spec 111: the closed requests a Won't fix (non-goal) declined, one search per run
DECLINED_SEARCH = 'repo:{repo} is:issue is:closed reason:"not planned" "it hits"'


DECLINED_FIRST = 100


DECLINED_QUERY = f"""
query($q: String!) {{
  search(query: $q, type: ISSUE, first: {DECLINED_FIRST}) {{
    nodes {{
      ... on Issue {{
        number title state stateReason {AUTHOR}
        comments(last: {COMMENTS_CAP}) {{ pageInfo {{ hasPreviousPage startCursor }} nodes {{ {COMMENT} }} }}
      }}
    }}
  }}
}}
"""


def accepted_query(numbers: Sequence[int], native: bool) -> str:
    """The `+1` reactions, and with ``native`` the open issues it blocks, of each of numbers"""
    fields = accepted_fields(native)
    aliases = "".join(f"\n    a{n}: issue(number: {n}) {{ {fields} }}" for n in numbers)
    head = "\nquery($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {"
    return head + aliases + "\n  }\n}\n"


SPEC_TEXT = (
    "query($owner: String!, $name: String!, $at: String!) { repository(owner: $owner, name: $name) {"
    " object(expression: $at) { ... on Blob { text } } } }"
)


OPPORTUNITY_LABELS_READ = 20  # labels(first: N) of a grouped request's opportunity, for its planned label


CHANGED_FIRST = 100  # changed issues or pull requests one query reads; more read every open issue


MILESTONES = (
    "milestones(first: 100, orderBy: {field: NUMBER, direction: ASC})"
    " { pageInfo { hasNextPage } nodes { number title } }"
)


INPUT_TAGS = (
    'tags: refs(refPrefix: "refs/tags/", last: 50, orderBy: {field: TAG_COMMIT_DATE, direction: ASC})'
    " { pageInfo { hasPreviousPage startCursor } " + TAG_NODES + " }"
)


INPUTS_QUERY = (
    "\nquery($owner: String!, $name: String!) {\n  repository(owner: $owner, name: $name) {\n    "
    + INPUT_TAGS + "\n    " + MILESTONES + "\n  }\n}\n"
)  # fmt: skip


CHANGED_QUERY = (
    "\nquery($owner: String!, $name: String!, $since: DateTime!) {\n  repository(owner: $owner, name: $name) {\n    "
    + INPUT_TAGS + "\n    " + MILESTONES
    + f"\n    changed: issues(first: {CHANGED_FIRST}, filterBy: {{since: $since}},"
    " orderBy: {field: UPDATED_AT, direction: DESC}) { pageInfo { hasNextPage } nodes { number state updatedAt } }"
    + f"\n    pulls: pullRequests(first: {CHANGED_FIRST}, orderBy: {{field: UPDATED_AT, direction: DESC}})"
    " { pageInfo { hasNextPage } nodes { number updatedAt merged labels(first: 50) { nodes { name } } } }\n  }\n}\n"
)  # fmt: skip


def changed_query(held: Sequence[int]) -> str:
    """CHANGED_QUERY, with each of held's `+1` reactions beside it as an alias a<N> (S-165-14): a
    +1 leaves an issue's updatedAt as it was, so the patched read asks it in the query it sends
    anyway, and sends no query of its own for it. Without held, CHANGED_QUERY as it is (S-165-8)"""
    if not held:
        return CHANGED_QUERY
    tail = "\n  }\n}\n"
    aliases = "".join(f"\n    a{n}: issue(number: {n}) {{ {accepted_fields(False)} }}" for n in held)
    return CHANGED_QUERY.removesuffix(tail) + aliases + tail
