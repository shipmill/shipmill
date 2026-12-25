"""What a pool review reads in an item's prose (spec 145): its phrases, its code spans, and the items
its sentences name. Two items are compared by them; none of it says what an item waits on, which
its marks and relations say"""

import re
from collections.abc import Iterator

from shipmill.domain.grammar import BODY_FENCE
from shipmill.domain.items.pool_proposal import ref_of
from shipmill.domain.reference import ItemRef

# owner/name#N, an issue or pull request URL or a #N; 18 digits at most, as `domain.grammar`'s NUMBER
REFERENCE = re.compile(
    r"(?:(?:https://github\.com/)?(?P<owner>[\w.-]+)/(?P<name>[\w.-]+)(?:#|/issues/|/pull/)|(?<![\w/])#)"
    r"(?P<num>\d{1,18})\b"
)


def _named(match: re.Match[str], home: str) -> ItemRef:
    owner, name = match["owner"], match["name"]
    return ref_of(home if owner is None else f"{owner}/{name}", int(match["num"]))


SHINGLE = 8  # words per phrase
_WORD = re.compile(r"[a-z0-9_'-]+")
_SPAN = re.compile(r"`([^`\n]{3,80})`")
_PIN = re.compile(r"^uvx shipmill==\S+ ")
_PLACEHOLDER = re.compile(r"<[^>]*>")
_NUMBERISH = re.compile(r"[\d.]+|#\d+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_QUALITY = re.compile(r"\bQ-[1-9][0-9]*\b")
QUALITY_BAR = "quality bar"


def prose(body: str) -> list[str]:
    """A body's lines outside ``` or ~~~ fences: a `Depends on` line among them, which links nothing
    (S-160-23)"""
    kept: list[str] = []
    fenced = False
    for line in body.replace("\r\n", "\n").split("\n"):
        if BODY_FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            kept.append(line)
    return kept


def phrases(body: str) -> list[str]:
    """Every eight-word phrase of a body's prose, its words lowercased, in order"""
    words = _WORD.findall("\n".join(prose(body)).lower())
    return [" ".join(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)]


def line_naming(body: str, ref: ItemRef, home: str) -> str | None:
    """The first line of body naming ref (`#N` in its own repo, or `owner/name#N`), stripped"""
    for line in body.replace("\r\n", "\n").split("\n"):
        for m in REFERENCE.finditer(line):
            if _named(m, home) == ref:
                return line.strip()
    return None


def spans(body: str) -> frozenset[str]:
    """A body's code spans outside fences, normalized: lowercased, the
    CLI's pin and name dropped, blanks collapsed, each `<placeholder>` alike; no bare number"""
    found = set()
    for raw in _SPAN.findall("\n".join(prose(body))):
        span = _PIN.sub("", raw.strip().lower()).removeprefix("shipmill ")
        span = _PLACEHOLDER.sub("<>", re.sub(r"\s+", " ", span))
        if not _NUMBERISH.fullmatch(span):
            found.add(span)
    return frozenset(found)


def mentions(body: str, home: str) -> Iterator[tuple[ItemRef, str]]:
    """Each item a sentence outside a fence names, in order, with the sentence"""
    for line in prose(body):
        for sentence in _SENTENCE.split(line):
            for m in REFERENCE.finditer(sentence):
                yield _named(m, home), sentence.strip()


def quality_bar(serves: str) -> bool:
    """Whether a plan's `Serves:` line names the quality bar or one of its ids"""
    return QUALITY_BAR in serves.lower() or _QUALITY.search(serves) is not None


def quoted(line: str) -> str:
    """Another author's line in a code span, so its @logins mention no one (D-61) and its
    markup shows as written: the span's backticks outnumber any run inside it"""
    ticks = "`" * (max((len(run) for run in re.findall(r"`+", line)), default=0) + 1)
    return f"{ticks}{line}{ticks}" if len(ticks) == 1 else f"{ticks} {line} {ticks}"
