"""The merge gate's refusals of a pull request for its closing keywords (D-76, D-79) and for a Dependabot
alert written as an issue's number (#1321)"""

from collections.abc import Callable, Mapping
from typing import Any

from shipmill.domain.grammar import DEPENDABOT, LISTED_NUMBER
from shipmill.domain.items.closing import closing_words, commit_closes, title_closes
from shipmill.domain.items.item_rules import has_check
from shipmill.ops.gate_reason import Reason
from shipmill.ops.gate_thread import GRAPHQL_INT, Issues, closing_refs, commit_messages, dig_repo, parts_of
from shipmill.ops.refusal import Code

OTHER_ISSUE = (
    "{where} closes #{n} by {words}, and this spec pull request may close only the issue its spec was written "
    "for, #{own}: {instead}"
)
REWORD = "write #{n} there with no close, fix or resolve word before it"
UNLINK = "remove that link in the pull request's Development section"


def closing_problems(
    data: Mapping[str, Any],
    number: int,
    thread: Mapping[str, Any],
    read: Callable[[list[int]], Issues],
    bot_login: str | None = None,
    spec_issue: int | None = None,
) -> list[Reason]:
    """Why the pull request is refused for what it closes. A commit closes by a keyword anywhere in its
    message (#988), the title by one outside a code span, as the squash commit it becomes (D-96, #987), and
    the body by GitHub's closing references alone (spec 160 E5). None may close the issue the pull request
    builds part of, an open issue with a check, another open pull request or, for a pull request that adds a
    spec, an open issue other than spec_issue, the one the spec is for (S-053-15, #3318); read gives the
    numbers named"""
    home = dig_repo(thread, number)
    title = str(data.get("title") or "")
    messages = commit_messages(data, number)
    parts = parts_of(data, thread, bot_login)
    landed = [("the title", n) for n in sorted(title_closes(title))]  # with the commits, what a merge lands
    landed += [
        (f"commit {sha}", ref.number)
        for sha, text in messages
        for ref in commit_closes(text, home)
        if ref.repo.lower() == home.lower()
    ]
    problems = [
        Reason(Code.CLOSES_PART_OF, f"{where} closes #{n}, which the pull request builds part of")
        for where, n in landed
        if n in parts
    ]
    problems += [
        Reason(Code.DEPENDABOT_NUMBER, f"{where} writes Dependabot alert #{n}: write alert {n} or its URL")
        for where, text in [("the title", title), *((f"commit {sha}", text) for sha, text in messages)]
        for n in dependabot_alerts(text)
    ]
    named = [(where, n) for where, n in landed if n not in parts]
    named += [("the body", n) for n in closing_refs(thread, number)]
    numbers = sorted({n for _, n in named if n <= GRAPHQL_INT})
    nodes = read(numbers) if numbers else {}
    texts = {"the title": title, "the body": str(data.get("body") or "")}
    texts |= {f"commit {sha}": text for sha, text in messages}
    for where, n in named:
        node = nodes.get(n)
        if node is None or node.get("state") != "OPEN":
            continue
        if node.get("__typename") == "PullRequest" and n != number:
            problems.append(Reason(Code.CLOSES_PULL_REQUEST, f"{where} closes #{n}, an open pull request"))
        elif node.get("__typename") == "Issue" and has_check(node, bot_login):
            checked = f"{where} closes #{n}, an open issue with a ## Check: link it with --part-of {n} instead"
            problems.append(Reason(Code.CLOSES_CHECKED_ISSUE, checked))
        elif node.get("__typename") == "Issue" and spec_issue is not None and n != spec_issue:
            words = closing_words(texts[where], home, n)
            problems.append(Reason(Code.CLOSES_OTHER_ISSUE, other_issue(where, n, words, spec_issue)))
    return problems


def other_issue(where: str, n: int, words: str | None, own: int) -> str:
    """Why a spec pull request may not close issue n: the closing words, where they stand and what to write
    instead; a link made by hand has no words"""
    said, instead = ("a link made by hand", UNLINK) if words is None else (f"`{words}`", REWORD.format(n=n))
    return OTHER_ISSUE.format(where=where, n=n, words=said, own=own, instead=instead)


def dependabot_alerts(text: str) -> list[int]:
    """The alert numbers a text writes as #N after Dependabot, in order, each once"""
    found = (n for match in DEPENDABOT.finditer(text) for n in LISTED_NUMBER.findall(match[0]))
    return list(dict.fromkeys(map(int, found)))
