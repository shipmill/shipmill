"""How a headless session ended, read from its log's events (spec 089, spec 095, D-100, D-147, D-183),
and the numbers its GitHub writes touched and what the sandbox refused it. `store.session_log` reads
the file and hands the events in"""

from collections.abc import Callable, Iterable, Mapping, Sequence

from shipmill.domain.gate.gate_records import End, SandboxRefused
from shipmill.domain.gate.sandbox_refusal import Violation, violations
from shipmill.domain.gate.session_command import (
    GhWrite,
    gh_writes,
    github_call,
    network_call,
    same_repo,
)
from shipmill.domain.gate.session_log import content_blocks, failed_results, first_words, result_text, stream_says
from shipmill.domain.grammar import (
    AUTH_FAILURE,
    CLAUDE_REFUSED,
    CLAUDE_UNREACHED,
    CREDIT_EXHAUSTED,
    DISK_FULL,
    GITHUB_LIMITED,
    ITEM_URL,
    Pattern,
)

LIMITED = 429  # a stream-json event's api_error_status when a usage limit refused the request
UNAUTHORIZED = 401  # and when the credential was refused
UNREACHED = "connection_failed"  # a failed result's api_error when Claude's API couldn't be reached (#3719)
FORBIDDEN = 403  # and when Claude's API refused the account, such as an organization's disabled access (#2493)


def stream_auth_failed(lines: Sequence[str]) -> bool:
    """#822: a stream-json log's tail holds an authentication failure, as stream_says reads one"""
    return stream_says(lines, AUTH_FAILURE)


def refused_by_claude(events: Sequence[Mapping[str, object]], lines: Sequence[str]) -> bool:
    """#2493: Claude's API refused the session's account: an event holds an api_error_status of
    403, or CLAUDE_REFUSED shows on stderr or in a failed result, as stream_says reads it. A
    tool's result, GitHub's 403 among them, never counts"""
    return any(e.get("api_error_status") == FORBIDDEN for e in events) or stream_says(lines, CLAUDE_REFUSED, True)


def limited(event: Mapping[str, object]) -> bool:
    """A usage limit stopped the session: an api_error_status of 429, or a rate_limit_event
    whose status is rejected"""
    if event.get("api_error_status") == LIMITED:
        return True
    info = event.get("rate_limit_info")
    return event["type"] == "rate_limit_event" and isinstance(info, dict) and info["status"] == "rejected"


def outside_end(events: Sequence[Mapping[str, object]]) -> End | None:
    """Spec 095 (S-095-1): an outside cause read from the failed tool results of a
    session whose result is ok, in this order: github_limit, a result reads GitHub's rate limit;
    disk, `No space left on device`. None for any other failure, a denied permission too, so the
    session ends ok as spec 089 reads it, and a network failure, which the session retried on
    its way to its result (#2493, replacing D-112's error)"""
    texts = [result_text(b) for b in failed_results(events)]
    if any(GITHUB_LIMITED.search(t) for t in texts):
        return End.GITHUB_LIMIT
    if any(DISK_FULL.search(t) for t in texts):
        return End.DISK
    return None


def unreached(event: Mapping[str, object]) -> bool:
    """#3719: a failed result whose api_error says that Claude's API couldn't be reached"""
    return event["type"] == "result" and event.get("is_error") is not False and event.get("api_error") == UNREACHED


def network_failed(events: Sequence[Mapping[str, object]], lines: Sequence[str]) -> bool:
    """#2493 (D-183): the network stopped a session: a failed result's api_error as unreached reads
    it, or CLAUDE_UNREACHED in Claude Code's own error, on stderr or in a failed result as
    stream_says reads it, or a Bash call of its tail that network_call reads as a network call's
    alone whose last run's result failed with the network failure it reads: a call run again with
    the same command that then went through, or failed otherwise, was not stopped by the network. Any
    other command's output, a test run's included, is the project's, never the network's"""
    if any(unreached(e) for e in events) or stream_says(lines, CLAUDE_UNREACHED, failed=True):
        return True
    calls: dict[str, tuple[str, Pattern]] = {}
    stopped: set[str] = set()  # the commands whose last run failed on the network
    for event in events:
        for block in content_blocks(event):
            given, called = block.get("input"), str(block.get("id"))
            command = given.get("command") if isinstance(given, dict) else None
            bash = event["type"] == "assistant" and block.get("type") == "tool_use" and block.get("name") == "Bash"
            if bash and isinstance(command, str) and (reads := network_call(command)) is not None:
                calls[called] = (command, reads)
            answers = calls.get(str(block.get("tool_use_id")))
            if event["type"] != "user" or block.get("type") != "tool_result" or answers is None:
                continue
            ran, reads = answers
            if block.get("is_error") is True and reads.search(result_text(block)) is not None:
                stopped.add(ran)
            else:
                stopped.discard(ran)
    return bool(stopped)


def github_end(events: Iterable[Mapping[str, object]]) -> End | None:
    """S-095-9 (D-147): how a session whose GitHub calls all failed ends, read from its whole log's
    events, one at a time: None when a tool_result answering a GitHub call (github_call) has is_error
    other than true, which ends the read, or when no GitHub call has a failed tool_result, since a
    call with no result (a session stopped during it) neither failed nor succeeded; otherwise
    github_limit when one of those failed results reads GitHub's rate limit, and no_github"""
    calls: set[str] = set()
    failed = limited = False
    for event in events:
        for block in content_blocks(event):
            if event["type"] == "assistant" and (called := github_call(block)) is not None:
                calls.add(called)
            elif (
                event["type"] == "user"
                and block.get("type") == "tool_result"
                and str(block.get("tool_use_id")) in calls
            ):
                if block.get("is_error") is not True:
                    return None
                failed = True
                limited = limited or GITHUB_LIMITED.search(result_text(block)) is not None
    if not failed:
        return None
    return End.GITHUB_LIMIT if limited else End.NO_GITHUB


def text_end(text: str) -> End:
    """The end of a session whose log is not stream-json, from its tail's text: auth when it holds an
    authentication failure, else error (S-089-1)"""
    return End.AUTH if AUTH_FAILURE.search(text) is not None else End.ERROR


def stream_end(
    events: Sequence[Mapping[str, object]], lines: Sequence[str], github: Callable[[], End | None], stopped: bool
) -> End:
    """Spec 089 (S-089-1, D-100): how a headless session ended, from its stream-json log's tail, its
    checked events and its lines, in this order: limit, when an event holds an api_error_status of
    429 or a rate_limit_event's status is rejected, or the API's `credit balance is too low` shows
    as stream_says reads it on stderr or a failed result (S-100-13), whatever its result says and
    however long it ran; auth, an api_error_status of 401 or an authentication failure as
    stream_auth_failed reads one (#822), or Claude's API refusing the account as refused_by_claude
    reads it (#2493); github_limit and no_github, as github reads them from the whole log
    (github_end, S-095-9, D-147), asked only here, save that a failed tool result in the tail that
    reads GitHub's rate limit leaves a no_github to S-095-1; error, a session a STALLED tick stopped;
    ok, the last `result` event has is_error false and outside_end reads no outside cause in its
    failed tool results, which otherwise names the end (spec 095); network, a result with is_error
    true or none, with a network failure as network_failed reads it (#2493, D-183); error, anything
    else"""
    if any(limited(e) for e in events) or stream_says(lines, CREDIT_EXHAUSTED, failed=True):
        return End.LIMIT
    if (
        any(e.get("api_error_status") == UNAUTHORIZED for e in events)
        or stream_auth_failed(lines)
        or refused_by_claude(events, lines)
    ):
        return End.AUTH
    found = github()
    if found is End.GITHUB_LIMIT:
        return found
    tail_limited = any(GITHUB_LIMITED.search(result_text(b)) for b in failed_results(events))
    if found is End.NO_GITHUB and not tail_limited:
        return found
    if stopped:
        return End.ERROR
    results = [e for e in events if e["type"] == "result"]
    if not results or results[-1]["is_error"] is not False:  # #2493: network, when the network stopped it
        return End.NETWORK if network_failed(events, lines) else End.ERROR
    return outside_end(events) or End.OK


def touched(events: Iterable[Mapping[str, object]], repo: str) -> tuple[int, ...]:
    """Spec 138 (S-138-3): the numbers of repo's issues and pull requests a session's `shipmill gh`
    writes named, from its whole log's events: each Bash tool use whose command writes (gh_writes)
    and whose tool_result has is_error false adds the number it names, and a create the numbers of
    repo's item URLs its result prints. Each number once, ascending"""
    calls: dict[str, list[GhWrite]] = {}
    found: set[int] = set()
    for event in events:
        for block in content_blocks(event):
            if event["type"] == "assistant" and (called := github_call(block)) is not None:
                given = block.get("input")
                command = given.get("command") if isinstance(given, dict) else None
                writes = gh_writes(command, repo) if isinstance(command, str) else []
                if writes:
                    calls[called] = writes
            elif event["type"] == "user" and block.get("type") == "tool_result" and block.get("is_error") is False:
                for write in calls.get(str(block.get("tool_use_id")), []):
                    if write.number is not None:
                        found.add(write.number)
                        continue
                    printed = ITEM_URL.finditer(result_text(block))
                    found |= {int(u.group(2)) for u in printed if same_repo(u.group(1), repo)}
    return tuple(sorted(found))


def refusals(events: Iterable[Mapping[str, object]], session: str) -> SandboxRefused | None:
    """S-087-14: what the sandbox refused in a session, from its whole log's events: each failed
    result (is_error) of a Bash call (the only tool the sandbox confines) whose text holds a refusal
    as violations reads one; a command that succeeded only printed the text. None when it holds
    none. Its events come unchecked, so a refusal never fails the tick: it changes no decision"""
    commands: dict[str, str] = {}  # each Bash call's id -> its command
    refused: list[tuple[str, Violation]] = []
    for event in events:
        kind = event["type"]
        for block in content_blocks(event):
            called, given = block.get("id"), block.get("input")
            if kind == "assistant" and block.get("type") == "tool_use" and block.get("name") == "Bash":
                if isinstance(called, str) and isinstance(given, dict) and isinstance(given.get("command"), str):
                    commands[called] = given["command"]
                continue
            answered = block.get("tool_use_id")
            if kind != "user" or block.get("type") != "tool_result" or not isinstance(answered, str):
                continue
            if block.get("is_error") is not True:  # a refused command exits nonzero; a `cat` of the text doesn't
                continue
            found = violations(result_text(block)) if answered in commands else ()
            if found:
                refused.append((commands[answered], found[0]))
    if not refused:
        return None
    command, first = refused[0]
    return SandboxRefused(session, len(refused), first_words(command), first.named, first.fix())
