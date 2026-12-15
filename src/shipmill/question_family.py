"""The question family's markers in one place, as every reader reads them (#2960, spec 160 part 3):
a needs-decision question, its zone and head lines, a decided comment, a relay's first line and
its `Note:` line, and the agent marker.

Each reader of these markers imports them from here rather than spelling them again. Where the
readers differ (a stripped line matched whole, against a whole body searched line by line), the
variants stay apart under their own names, each keeping its reader's exact reading.

Spec 160 part 3b-2 swaps these bodies to `marker_text.parse` (docs/specs/160-marker-grammar.md),
together with the writers in asking.py, answer.py, decision_note.py, decision_label.py and
agent_marker.py; the readers' calls stay as they are.
"""

import re

from shipmill import agent_marker, model

# -- the question --------------------------------------------------------------------------------

QUESTION = "<!-- shipmill:needs-decision -->"  # a needs-decision question's first line, exactly


def first_line(body: str) -> str:
    """A comment's first line, past any leading blank lines, stripped"""
    return body.lstrip().split("\n", 1)[0].strip()


def is_question(body: str) -> bool:
    """Whether a comment's first line, as first_line reads it, is the needs-decision marker"""
    return first_line(body) == QUESTION


# -- the zone line -------------------------------------------------------------------------------

# any id and any tail, matched against one stripped marker line (decision_label.question_zone)
ZONE_LINE = re.compile(r"<!-- shipmill:zone (\S+)(?: .*)? -->")
# a lowercase id, then an optional `answer=`, matched against a question's stripped second line (retro.py)
ZONE_WITH_ANSWER = re.compile(r"^<!-- shipmill:zone ([a-z][a-z-]*)(?: answer=(recommended|other))? -->$")
# a lowercase id at the start of any line of a whole body, its tail unread (pr_gate.py)
ZONE_IN_BODY = re.compile(r"(?m)^<!-- shipmill:zone ([a-z][a-z-]*)\b")


def zone_of_line(line: str) -> str | None:
    """The zone id a stripped marker line names, any id and any tail after it; None for another line"""
    found = ZONE_LINE.fullmatch(line)
    return None if found is None else found.group(1)


def zone_with_answer(line: str) -> tuple[str, str | None] | None:
    """The zone id and the `answer=` (recommended, other, or None) a question's stripped second
    line names; None for another line"""
    found = ZONE_WITH_ANSWER.match(line)
    return None if found is None else (found.group(1), found.group(2))


def zone_in_body(body: str) -> str | None:
    """The zone id of the first line of a whole body that starts with a zone marker; None without one"""
    found = ZONE_IN_BODY.search(body)
    return None if found is None else found.group(1)


# -- the head line -------------------------------------------------------------------------------

# a full head, matched against one stripped line (pr_gate.py's asked_at)
HEAD_LINE = re.compile(r"<!-- shipmill:head ([0-9a-f]{40}) -->")
# a full head on a line of its own, whitespace around it, searched in a whole body (retro.py's head_of)
HEAD_IN_BODY = re.compile(r"(?m)^\s*<!-- shipmill:head ([0-9a-f]{40}) -->\s*$")


def head_of_line(line: str) -> str | None:
    """The full head a stripped line names as `<!-- shipmill:head <sha> -->`; None for another line"""
    found = HEAD_LINE.fullmatch(line)
    return None if found is None else found.group(1)


def head_in_body(body: str) -> str | None:
    """The full head of the first head line in a whole body, whitespace around it allowed; None without one"""
    found = HEAD_IN_BODY.search(body)
    return None if found is None else found.group(1)


# -- the decided comment -------------------------------------------------------------------------

# spec 030's decided marker, any attributes after a space
DECIDED = re.compile(r"<!-- shipmill:decided(?:\s[^>]*)?-->")
# the decided marker with its zone and until, groups 1 and 2
DECIDED_FIELDS = re.compile(r"<!-- shipmill:decided zone=([a-z][a-z-]*) until=(\S+) -->")
# spec 067: the decided marker of the zone accepted-spec, its until group 1
DECIDED_ACCEPTED_SPEC = re.compile(r"<!-- shipmill:decided zone=accepted-spec until=(\S+) -->")


def is_decided(line: str) -> bool:
    """Whether a stripped first line is a decided marker, any attributes after a space"""
    return DECIDED.fullmatch(line) is not None


def decided_fields(line: str) -> tuple[str, str] | None:
    """The zone and the until text a stripped first line's decided marker names; None for another line"""
    found = DECIDED_FIELDS.fullmatch(line)
    return None if found is None else (found.group(1), found.group(2))


def accepted_spec_until(line: str) -> str | None:
    """The until text of a stripped first line's decided marker for the zone accepted-spec;
    None for another line"""
    found = DECIDED_ACCEPTED_SPEC.fullmatch(line)
    return None if found is None else found.group(1)


# -- the relay -----------------------------------------------------------------------------------

# a relay's first line (needs-decision.md, Answered in the session), the login bare or in a code
# span (D-61): model.DECISION_BY, its groups 1 and 2
DECISION_BY = re.compile(model.DECISION_BY)
# the same, its groups named `bare` and `span` (credit.py)
DECISION_BY_NAMED = re.compile(
    r"Decision by (?:@(?P<bare>" + model.MENTIONED + r")(?=$|\s|[,;:)]|[.!?](?:\s|$))"
    r"|`@(?P<span>" + model.LOGIN.pattern + r")`(?![\w`-]))"
)
NOTE_START = "note:"  # a relay's line starting `Note:`, in any case, ends what is read (D-93)

# -- the agent marker ----------------------------------------------------------------------------

# spec 050's agent marker, any attributes after a space, matched against a stripped line
AGENT_LINE = agent_marker.LINE
