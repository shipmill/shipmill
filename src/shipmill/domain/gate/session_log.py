"""A headless session's log, the stream-json lines `claude -p` writes, as text already read: its
events with their checked types, its last line as a person reads it, and the tool calls the session
was denied (specs 048, 089 and 095). Reading the file is `store.session_log`"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.grammar import CONTROL, DENIED, Pattern

LAST_LINE_CUT = 200  # a log's last line, as last_line keeps it, its ellipsis included


def last_line(text: str) -> str:
    """The last non-blank line, its control characters as spaces, cut to LAST_LINE_CUT characters"""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    shown = CONTROL.sub(" ", lines[-1]).strip()
    return shown if len(shown) <= LAST_LINE_CUT else shown[: LAST_LINE_CUT - 1] + "…"


def stream_event(line: str) -> dict[str, object] | None:
    """A stream-json line's event, a JSON object with a string type; None for any other line,
    such as one Claude Code wrote to stderr, which goes to the same log"""
    try:
        found = json.loads(line)
    except json.JSONDecodeError:
        return None
    return found if isinstance(found, dict) and isinstance(found.get("type"), str) else None


def has_result(lines: Sequence[str]) -> bool:
    """A stream-json log ended with a result: its last `result` event has is_error false; none,
    or one with is_error true or missing, is no result (S-048-17)"""
    results = [found for line in lines if (found := stream_event(line)) is not None and found["type"] == "result"]
    return bool(results) and results[-1].get("is_error") is False


def event_text(event: Mapping[str, object]) -> str:
    """What a person reads of an event: a result's text, or its subtype when it carries none,
    and an assistant message's text; "" for every other event"""
    if event["type"] == "result":
        for key in ("result", "subtype"):
            text = event.get(key)
            if isinstance(text, str) and text.strip():
                return text
        return ""
    message = event.get("message")
    if event["type"] != "assistant" or not isinstance(message, dict) or not isinstance(message.get("content"), list):
        return ""
    blocks = message["content"]
    return "\n".join(b["text"] for b in blocks if isinstance(b, dict) and isinstance(b.get("text"), str))


def stream_last_line(lines: Sequence[str]) -> str:
    """A stream-json log's last line as a person reads it, cut as last_line cuts it: the last
    line that isn't an event, or the last event with text to read. A line that starts as JSON
    but doesn't parse is an event cut off mid-write, possibly a tool's output, and never shown"""
    for line in reversed([line for line in lines if line.strip()]):
        found = stream_event(line)
        if found is None and line.lstrip().startswith("{"):
            continue
        text = line if found is None else event_text(found)
        if text.strip():
            return last_line(text)
    return ""


def stream_says(lines: Sequence[str], pattern: Pattern, failed: bool = False) -> bool:
    """A stream-json log's tail holds pattern on a line that isn't an event, Claude Code's own
    stderr, or in a `result` event's text; with failed, only a result whose is_error isn't
    false, so a finished session's summary that names the error isn't it. A tool's result or
    an assistant message that quotes it doesn't count, nor does a line that starts as JSON but
    doesn't parse, an event cut off mid-write"""
    for line in lines:
        found = stream_event(line)
        if found is None and line.lstrip().startswith("{"):
            continue
        if found is not None and (found["type"] != "result" or (failed and found.get("is_error") is False)):
            continue
        if pattern.search(line if found is None else event_text(found)) is not None:
            return True
    return False


def checked_event(event: Mapping[str, object]) -> Mapping[str, object]:
    """A stream-json event whose fields session_end reads have the types Claude Code writes:
    a `result`'s is_error a boolean, an api_error_status an integer or null, a
    `rate_limit_event`'s rate_limit_info an object whose status is a string. Any other fails, so
    an end is never guessed from a log shipmill can't read (spec 089)"""
    kind = event["type"]
    if kind == "result" and not isinstance(event.get("is_error"), bool):
        raise ValueError(f"a result event's is_error must be true or false, got {event.get('is_error')!r}")
    status = event.get("api_error_status")
    if status is not None and (not isinstance(status, int) or isinstance(status, bool)):
        raise ValueError(f"a {kind} event's api_error_status must be an integer or null, got {status!r}")
    if kind == "result" and "permission_denials" in event:
        denials = event["permission_denials"]
        if not isinstance(denials, list) or not all(
            isinstance(d, dict) and isinstance(d.get("tool_name"), str) for d in denials
        ):
            raise ValueError(
                f"a result's permission_denials must be a list of objects with a tool_name, got {denials!r}"
            )
    if kind == "user":
        for block in content_blocks(event):
            if block.get("type") != "tool_result":
                continue
            if "is_error" in block and not isinstance(block["is_error"], bool):
                raise ValueError(f"a tool_result's is_error must be true or false, got {block['is_error']!r}")
            if "content" in block and not isinstance(block["content"], str | list | type(None)):
                raise ValueError(f"a tool_result's content must be text or a list, got {block['content']!r}")
    if kind == "rate_limit_event":
        info = event.get("rate_limit_info")
        if not isinstance(info, dict) or not isinstance(info.get("status"), str):
            raise ValueError(
                f"a rate_limit_event's rate_limit_info must be an object with a string status, got {info!r}"
            )
    return event


def content_blocks(event: Mapping[str, object]) -> list[Mapping[str, object]]:
    """A user or assistant event's message content blocks; none when its content is text"""
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def result_text(block: Mapping[str, object]) -> str:
    """A tool_result's text: its content string, or the text of its content's items"""
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(i["text"]) for i in content if isinstance(i, dict) and isinstance(i.get("text"), str))
    return ""


def failed_results(events: Sequence[Mapping[str, object]]) -> list[Mapping[str, object]]:
    """The tool_result blocks with is_error true in the user events of a log's tail"""
    return [
        b
        for e in events
        if e["type"] == "user"
        for b in content_blocks(e)
        if b.get("type") == "tool_result" and b.get("is_error") is True
    ]


@dataclass(frozen=True, slots=True)
class Denial:
    """A tool call a headless session was denied: the tool, and its command (spec 095)"""

    tool: str
    command: str


COMMAND_SHOWN = 120  # characters of a denied command's first line a notification shows (spec 095)


def input_command(given: object) -> str:
    """A tool call's command as a person reads it: its input's `command`, else the input's first
    string value, else nothing; its first line only, cut at COMMAND_SHOWN characters, so a heredoc
    or a token further on reaches no notification, output, or record"""
    if not isinstance(given, dict):
        return ""
    command = given.get("command")
    found = command if isinstance(command, str) else next((v for v in given.values() if isinstance(v, str)), "")
    first = found.strip().split("\n", 1)[0].rstrip()
    return first if len(first) <= COMMAND_SHOWN else first[: COMMAND_SHOWN - 1] + "…"


def denials_of(events: Sequence[Mapping[str, object]]) -> list[Denial]:
    """Spec 095 (S-095-7): the tool calls a session was denied, from its last result's
    permission_denials, else from the failed tool results that read a denied permission, each
    named by the tool_use it answers; one per tool, in the order met"""
    results = [e for e in events if e["type"] == "result"]
    listed = results[-1].get("permission_denials") if results else None
    found: list[Denial] = []
    if isinstance(listed, list) and listed:
        found = [Denial(str(d["tool_name"]), input_command(d.get("tool_input"))) for d in listed]
    else:
        uses = {
            str(b["id"]): b
            for e in events
            if e["type"] == "assistant"
            for b in content_blocks(e)
            if b.get("type") == "tool_use" and isinstance(b.get("id"), str)
        }
        for block in failed_results(events):
            if DENIED.search(result_text(block)) is None:
                continue
            use = uses.get(str(block.get("tool_use_id")))
            tool = str(use["name"]) if use is not None and isinstance(use.get("name"), str) else "a tool"
            found.append(Denial(tool, "" if use is None else input_command(use.get("input"))))
    unique: dict[str, Denial] = {}
    for denial in found:
        unique.setdefault(denial.tool, denial)
    return list(unique.values())


FIRST_WORDS = 4  # how many words of a refused command the tick names (S-087-14)


def first_words(command: str) -> str:
    """A command's first FIRST_WORDS words, `…` after them when it has more"""
    words = command.split()
    shown = " ".join(words[:FIRST_WORDS])
    return f"{shown} …" if len(words) > FIRST_WORDS else shown
