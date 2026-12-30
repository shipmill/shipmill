"""Spec 160 and spec 166's M-3: shipmill's markers, the registry of their kinds and the one codec
between a `Marker` and the lines that spell it on GitHub, in one `domain` module (D-197 as D-220
rewords it).

The registry, `MARKS`, declares every kind: its typed keys, who may write it, what it means and
its visible line's template. Every writer, every reader and the cache see it (D-195), and
`model.py` imports it back.

A marker is one line, `<!-- shipmill:<kind>( <key>=<value>)* -->`, right under its visible line,
which says the same in words. `render` writes the pair and `parse` reads a text's pairs back;
`marker_text.py` imports each back. The keys' value shapes (`_TOKEN_SHAPES`) and the visible
lines' templates are here too; the refs, ids, logins, SHAs and times they name are
`domain.grammar`'s.
"""

import datetime as dt
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from shipmill.domain.author import Author
from shipmill.domain.errors import ShipmillError
from shipmill.domain.grammar import (
    COMMENT_ID,
    DATE,
    GOAL_ID,
    LARGEST,
    LOGIN,
    NON_GOAL_ID,
    NUMBER,
    REPO,
    SHA,
    TIME,
    WHOLE,
    moment,
)
from shipmill.domain.reference import GoalRef, ItemRef

OPEN = "<!-- shipmill"  # every marker line opens so; a line holding it elsewhere is malformed
_PREFIX = OPEN + ":"
_CLOSE = " -->"
_KIND = re.compile(r"[a-z][a-z0-9-]*")
_MARKER_LINE = re.compile(rf"^\s*{OPEN}:[^>]*-->\s*$")
# A line that looks like any shipmill marker, in the grammar or not, a legacy `shipmill-` spelling
# or loose spaces included: what a writer refuses in text handed to it (S-150-11)
_MARKER_LIKE = re.compile(r"\s*<!--\s*shipmill[:-].*-->\s*")
_CLAIM = re.compile(rf" *{OPEN}:(?P<kind>{_KIND.pattern})(?=[ :]|-->)")  # a line that begins as a marker of the kind
_KEY = re.compile(r"[a-z][a-z0-9_]*")
# A value's characters: none of space, > and %, but as a %XX escape of one of them or of the comma
# that separates a list's values; no control character
_ESCAPES = {" ": "%20", ">": "%3E", "%": "%25", ",": "%2C"}
_UNESCAPES = {code: char for char, code in _ESCAPES.items()}
_RAW = re.compile(r"(?:[^\s\x00-\x1f\x7f>%,]|%(?:20|3E|25|2C))+")
_ESCAPE = re.compile(r"%(?:20|3E|25|2C)")


class KeyType(StrEnum):
    """S-160-1: the type of a marker key's value, each read into a value object"""

    REF = "ref"  # an item, #N in the item's repo or owner/name#N: ItemRef
    INT = "int"  # a whole number, 0 or more
    TIME = "time"  # YYYY-MM-DDTHH:MM:SSZ: a datetime in UTC
    DATE = "date"  # YYYY-MM-DD
    SHA = "sha"  # a commit's 40 hex digits
    LOGIN = "login"  # a GitHub login
    SESSION = "session"  # a session's id, in a commit trailer's shape
    DIGEST = "digest"  # 8 hex digits, the start of a sha256: the digest of what a run read
    GOAL = "goal"  # G-n: GoalRef
    NONGOAL = "nongoal"  # N-n, a non-goal of the direction
    DIRECTION = "direction"  # G-n or N-n, a goal or a non-goal
    WORK = "work"  # W-n, a plan's work item
    PATH = "path"  # a path, a branch, a tag or a version: no control character
    NAME = "name"  # an id the config or the host names, such as a zone, a lane or an environment
    WORD = "word"  # one of the words the registry lists for the key
    COMMENT = "comment"  # a comment's databaseId, or body for the item's own body: CommentRef
    YES = "yes"  # the key present means true; its only value is yes
    TEXT = "text"  # one line a person or a command gave, carried and never read (spec 160 section 1)


_TOKEN_SHAPES: Mapping[KeyType, re.Pattern[str]] = MappingProxyType(
    {
        KeyType.SHA: SHA,
        KeyType.LOGIN: LOGIN,
        # the shape of the commit trailer a session id is matched against (spec 160, part 3d)
        KeyType.SESSION: re.compile(r"[A-Za-z0-9-]{1,64}"),
        KeyType.DIGEST: re.compile(r"[0-9a-f]{8}"),
        KeyType.NONGOAL: NON_GOAL_ID,
        KeyType.DIRECTION: re.compile(f"{GOAL_ID.pattern}|{NON_GOAL_ID.pattern}"),
        KeyType.WORK: re.compile(rf"W-{NUMBER}"),
        # no whitespace but the plain space, which a marker line escapes, and no `<!--`, so neither
        # the marker line nor its visible line can break or open another marker
        KeyType.PATH: re.compile(r"(?:(?!<!--)[^\s\x00-\x1f\x7f]| )+"),
        KeyType.NAME: re.compile(r"[A-Za-z0-9._+/-]+"),
        KeyType.WORD: re.compile(r"[a-z][a-z0-9-]*"),
        # as a path: one line, no control character and no `<!--`; a reader passes it through
        KeyType.TEXT: re.compile(r"(?:(?!<!--)[^\s\x00-\x1f\x7f]| )+"),
    }
)


@dataclass(frozen=True, slots=True)
class Token:
    """S-160-1: a marker value of a type its text alone says, checked against the type's shape"""

    type: KeyType
    text: str

    def __post_init__(self) -> None:
        shape = _TOKEN_SHAPES.get(self.type)
        if shape is None:
            raise ShipmillError(f"a {self.type} value is no token")
        if not isinstance(self.text, str) or shape.fullmatch(self.text) is None:
            raise ShipmillError(f"{self.text!r} is no {self.type}")

    def __str__(self) -> str:
        return self.text


BODY = "body"  # a reading or a key that names the item's own body, not a comment


@dataclass(frozen=True, slots=True)
class CommentRef:
    """S-160-1: a comment of the item by its databaseId, or the item's body when id is None"""

    id: int | None

    def __post_init__(self) -> None:
        if self.id is not None and (
            isinstance(self.id, bool) or not isinstance(self.id, int) or not 1 <= self.id <= LARGEST
        ):
            raise ShipmillError(f"{self.id!r} is no comment id")

    @classmethod
    def parse(cls, text: str) -> CommentRef:
        """`body`, or a comment's databaseId"""
        if text == BODY:
            return cls(None)
        if COMMENT_ID.fullmatch(text) is None:
            raise ShipmillError(f"{text!r} is no comment id or {BODY}")
        return cls(int(text))

    def __str__(self) -> str:
        return BODY if self.id is None else str(self.id)

    @property
    def shown(self) -> str:
        """The text as a line names it: `comment 3141592653`, or `body`"""
        return BODY if self.id is None else f"comment {self.id}"


type MarkScalar = ItemRef | GoalRef | CommentRef | Token | int | dt.datetime | dt.date | bool
type MarkValue = MarkScalar | tuple[MarkScalar, ...]

_SCALAR_TYPES: Mapping[KeyType, tuple[type, ...]] = MappingProxyType(
    {
        KeyType.REF: (ItemRef,),
        KeyType.INT: (int,),
        KeyType.TIME: (dt.datetime,),
        KeyType.DATE: (dt.date,),
        KeyType.GOAL: (GoalRef,),
        KeyType.COMMENT: (CommentRef,),
        KeyType.YES: (bool,),
    }
)


@dataclass(frozen=True, slots=True)
class MarkKey:
    """S-160-4: one key of a marker kind: its name, its type, whether a marker must hold it,
    whether it holds a list, and for a word the words it may be"""

    name: str
    type: KeyType
    required: bool = False
    many: bool = False
    words: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if _KEY.fullmatch(self.name) is None:
            raise ShipmillError(f"{self.name!r} is no marker key name")
        if (self.type is KeyType.WORD) != bool(self.words):
            raise ShipmillError(f"key {self.name}: a word key lists its words, and only a word key does")
        for word in self.words:
            Token(KeyType.WORD, word)
        if self.type is KeyType.YES and (self.required or self.many):
            raise ShipmillError(f"key {self.name}: a yes key is optional and holds one value")

    def check(self, value: object) -> None:
        """Refuse a value this key can't hold: of another type, a word it doesn't list, a list
        for one value, an empty list or one naming a value twice"""
        if self.many:
            if not isinstance(value, tuple) or not value:
                raise ShipmillError(f"key {self.name} holds a non-empty tuple, got {value!r}")
            if len(set(value)) != len(value):
                raise ShipmillError(f"key {self.name} names a value twice: {value!r}")
            for one in value:
                self._check_one(one)
        else:
            self._check_one(value)

    def _check_one(self, value: object) -> None:
        types = _SCALAR_TYPES.get(self.type)
        if types is not None:
            if isinstance(value, bool) and bool not in types:
                raise ShipmillError(f"key {self.name} holds a {self.type}, got {value!r}")
            if self.type is KeyType.DATE and isinstance(value, dt.datetime):
                raise ShipmillError(f"key {self.name} holds a date, got the time {value!r}")
            if not isinstance(value, types):
                raise ShipmillError(f"key {self.name} holds a {self.type}, got {value!r}")
            if self.type is KeyType.INT and isinstance(value, int) and not 0 <= value <= LARGEST:
                raise ShipmillError(f"key {self.name} holds a whole number from 0 to {LARGEST}, got {value}")
            if self.type is KeyType.TIME:
                moment(value, f"key {self.name}")
                if isinstance(value, dt.datetime) and value.microsecond:
                    raise ShipmillError(f"key {self.name} holds a time to the second, got {value!r}")
            if self.type is KeyType.YES and value is not True:
                raise ShipmillError(f"key {self.name} is present only as yes, got {value!r}")
            return
        if not isinstance(value, Token) or value.type is not self.type:
            raise ShipmillError(f"key {self.name} holds a {self.type} token, got {value!r}")
        if self.type is KeyType.WORD and value.text not in self.words:
            raise ShipmillError(f"key {self.name} is one of {', '.join(self.words)}, got {value.text!r}")

    def coerce(self, value: object, repo: str) -> MarkValue:
        """A writer's value as this key's type: a typed value as it is, or its text read as the
        type reads it (a list from a sequence of either)"""
        if self.many:
            if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
                raise ShipmillError(f"key {self.name} holds a list, got {value!r}")
            many = tuple(self._coerce_one(one, repo) for one in value)
            self.check(many)
            return many
        one = self._coerce_one(value, repo)
        self.check(one)
        return one

    def _coerce_one(self, value: object, repo: str) -> MarkScalar:
        if not isinstance(value, str):
            self._check_one(value)
            return value  # type: ignore[return-value]  # _check_one proved it a MarkScalar
        return self.read(value, repo)

    def read(self, text: str, repo: str) -> MarkScalar:
        """One value's text, decoded, as this key's type, or ShipmillError naming why not"""
        match self.type:
            case KeyType.REF:
                return ItemRef.parse(text, home=repo)
            case KeyType.INT:
                if WHOLE.fullmatch(text) is None:
                    raise ShipmillError(f"{text!r} is no whole number")
                return int(text)
            case KeyType.TIME:
                if TIME.fullmatch(text) is None:
                    raise ShipmillError(f"{text!r} is no time YYYY-MM-DDTHH:MM:SSZ")
                try:
                    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
                except ValueError as error:
                    raise ShipmillError(f"{text!r} is no time: {error}") from error
            case KeyType.DATE:
                if DATE.fullmatch(text) is None:
                    raise ShipmillError(f"{text!r} is no date YYYY-MM-DD")
                try:
                    return dt.date.fromisoformat(text)
                except ValueError as error:
                    raise ShipmillError(f"{text!r} is no date: {error}") from error
            case KeyType.GOAL:
                return GoalRef.parse(text)
            case KeyType.COMMENT:
                return CommentRef.parse(text)
            case KeyType.YES:
                if text != "yes":
                    raise ShipmillError(f"{text!r} is not yes")
                return True
            case _:
                token = Token(self.type, text)
                self._check_one(token)
                return token

    def text(self, value: MarkScalar) -> str:
        """One value as the marker line spells it, before escaping; read gives it back"""
        if isinstance(value, ItemRef):
            return str(value)
        if isinstance(value, bool):
            return "yes"
        if isinstance(value, dt.datetime):
            return value.strftime("%Y-%m-%dT%H:%M:%SZ")
        if isinstance(value, dt.date):
            return value.isoformat()
        return str(value)

    def shown(self, value: MarkScalar, repo: str) -> str:
        """One value as the visible line says it: an item as #N in the marker's repo, a time to
        the minute, a comment by its id"""
        if isinstance(value, ItemRef):
            return value.shown(repo)
        if isinstance(value, bool):
            return ""
        if isinstance(value, dt.datetime):
            return value.strftime("%Y-%m-%d %H:%M")
        if isinstance(value, CommentRef):
            return "the body" if value.id is None else f"comment {value.id}"
        return self.text(value)

    @property
    def spelled(self) -> str:
        """How the Foundation's Markers list names the key: key=<type>, its words, `,…` for a
        list and `?` when optional"""
        value = "|".join(self.words) if self.words else f"<{self.type}>"
        return f"{self.name}={value}{',…' if self.many else ''}{'' if self.required else '?'}"


class Writer(StrEnum):
    """S-160-9: who may write a marker kind"""

    APP = "the App's operations"
    SESSION = "a session through shipmill gh"
    RELEASE = "the release workflow"


@dataclass(frozen=True, slots=True)
class KeyRule:
    """S-160-3: a word key's value that decides a kind's optional keys: while `key` holds `word`,
    a marker holds each of `needs`, and each of `only` goes with that word alone (`check`'s
    state=after needs `after`; `who` goes only with state=waiting)"""

    key: str
    word: str
    needs: tuple[str, ...] = ()
    only: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.needs and not self.only:
            raise ShipmillError(f"the rule on {self.key}={self.word} needs or allows a key")

    def broken(self, kind: str, values: Mapping[str, MarkValue]) -> str | None:
        """Why values break this rule, or None"""
        value = values.get(self.key)
        holds = isinstance(value, Token) and value.text == self.word
        if holds:
            missing = [name for name in self.needs if name not in values]
            if missing:
                return f"kind {kind} with {self.key}={self.word} holds {', '.join(missing)}"
            return None
        stray = [name for name in self.only if name in values]
        if stray:
            return f"kind {kind} holds {', '.join(stray)} only with {self.key}={self.word}"
        return None


_TEMPLATE_PART = re.compile(r"\[[^\[\]]*\]|[^\[\]]+")
_TEMPLATE_KEY = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_JOINED = re.compile(r"t?\[+t?")  # a joint's template: its [...] parts stand together


@dataclass(frozen=True, slots=True)
class MarkKind:
    """S-160-9: one kind of marker: its name, its keys, who may write it, what it means in one
    sentence, and its visible line's template. A template is text with `{key}` for a key's
    value, and `[...]` around a part shown only when every key it names is present. A kind with
    a `joint` (spec 160 part 2, the `read` kind) shows its `[...]` parts, which stand together,
    joined by it, and `none` in their place when none shows. `one_of` names optional keys of
    which a marker holds exactly one (`goal-overdue`'s `by` and `release`), and `rules` the
    optional keys a word key's value needs or alone allows (`check`'s `after` and `who`)"""

    name: str
    keys: tuple[MarkKey, ...]
    writers: tuple[Writer, ...]
    meaning: str
    template: str
    joint: str = ""
    none: str = ""
    one_of: tuple[str, ...] = ()
    rules: tuple[KeyRule, ...] = ()

    def __post_init__(self) -> None:
        if _KIND.fullmatch(self.name) is None:
            raise ShipmillError(f"{self.name!r} is no marker kind name")
        names = [key.name for key in self.keys]
        if len(set(names)) != len(names):
            raise ShipmillError(f"kind {self.name} names a key twice")
        if not self.writers or len(set(self.writers)) != len(self.writers):
            raise ShipmillError(f"kind {self.name} names each of its writers once")
        if not self.meaning or "\n" in self.meaning:
            raise ShipmillError(f"kind {self.name}'s meaning is one sentence on one line")
        if "".join(_TEMPLATE_PART.findall(self.template)) != self.template or "\n" in self.template:
            raise ShipmillError(f"kind {self.name}'s template has an unclosed or nested [")
        if "<!--" in self.template or not self.template.strip():
            raise ShipmillError(f"kind {self.name}'s template is a visible line")
        known = set(names)
        for part in _TEMPLATE_PART.findall(self.template):
            used = set(_TEMPLATE_KEY.findall(part))
            if not used <= known:
                raise ShipmillError(f"kind {self.name}'s template names unknown keys {sorted(used - known)}")
            if not part.startswith("["):
                optional = [k for k in self.keys if k.name in used and not k.required]
                if optional:
                    raise ShipmillError(f"kind {self.name}'s template shows optional {optional[0].name} outside [...]")
        if any(k.required for k in self.keys if k.name not in set(_TEMPLATE_KEY.findall(self.template))):
            raise ShipmillError(f"kind {self.name}'s template leaves out a required key")
        if self.none and not self.joint:
            raise ShipmillError(f"kind {self.name} says none only of parts it joins")
        unrequired = {key.name for key in self.keys if not key.required}
        if self.one_of and (len(self.one_of) < 2 or not set(self.one_of) <= unrequired):
            raise ShipmillError(f"kind {self.name}'s one_of names two or more of its optional keys")
        for rule in self.rules:
            decider = self.key(rule.key)
            if decider is None or decider.type is not KeyType.WORD or rule.word not in decider.words:
                raise ShipmillError(f"kind {self.name}'s rule names {rule.key}={rule.word}, no word of its word keys")
            if not set(rule.needs) | set(rule.only) <= unrequired:
                raise ShipmillError(f"kind {self.name}'s rule on {rule.key}={rule.word} names keys not optional in it")
        if self.joint:
            shape = "".join("[" if part.startswith("[") else "t" for part in _TEMPLATE_PART.findall(self.template))
            if _JOINED.fullmatch(shape) is None:
                raise ShipmillError(f"kind {self.name} joins its [...] parts, which stand together")

    def key(self, name: str) -> MarkKey | None:
        return next((key for key in self.keys if key.name == name), None)

    def visible(self, values: Mapping[str, MarkValue], repo: str) -> str:
        """S-160-8: the visible line of a marker of this kind with these values"""
        shown: dict[str, str] = {}
        for name, value in values.items():
            key = self.key(name)
            if key is None:
                raise ShipmillError(f"kind {self.name} has no key {name}")
            many = value if isinstance(value, tuple) else (value,)
            shown[name] = ", ".join(key.shown(one, repo) for one in many)

        def fill(part: str) -> str:
            return _TEMPLATE_KEY.sub(lambda found: shown[found[1]], part)

        parts = _TEMPLATE_PART.findall(self.template)
        shows = [
            not part.startswith("[") or all(name in shown for name in _TEMPLATE_KEY.findall(part)) for part in parts
        ]
        if not self.joint:
            return "".join(
                fill(part[1:-1] if part.startswith("[") else part) for part, on in zip(parts, shows, strict=True) if on
            )
        # the joined [...] parts stand together (checked above): the text before them, they, the text after
        first = next(n for n, part in enumerate(parts) if part.startswith("["))
        last = max(n for n, part in enumerate(parts) if part.startswith("["))
        said = [fill(parts[n][1:-1]) for n in range(first, last + 1) if shows[n]]
        before = "".join(fill(part) for part in parts[:first])
        after = "".join(fill(part) for part in parts[last + 1 :])
        return before + (self.joint.join(said) or self.none) + after


def _key(name: str, type: KeyType, required: bool = False, *, many: bool = False, words: str = "") -> MarkKey:
    return MarkKey(name, type, required, many, tuple(words.split()) if words else ())


_APP = (Writer.APP,)
_SESSION = (Writer.SESSION,)
_RELEASE = (Writer.RELEASE,)
_ANY = (Writer.APP, Writer.SESSION, Writer.RELEASE)
_APP_SESSION = (Writer.APP, Writer.SESSION)
_APP_RELEASE = (Writer.APP, Writer.RELEASE)
_R = True  # a required key
_K = KeyType
_VERDICTS = "implement opportunity feature clarify needs-decision plan postponed wont-fix duplicate upstream"

AGENT_KIND = "agent"  # D-62: the kind whose marker tells shipmill's own text from a person's
READINGS_KIND = "readings"  # S-160-10: the kind that opens an item's readings comment
READ_KIND = "read"  # S-160-10: one reading of a person's text
READ_VERSION = 1  # S-160-12: the readings' version; a reading of an older v is owed again
CALL_KIND = "call"  # S-155-8: the pair that ends a marked write's body, read back by its id
FILED_KIND = "filed"  # S-165-2: where an issue `shipmill gh issue create` filed came from

_KINDS = (
    MarkKind(AGENT_KIND, (), _ANY, "The text is shipmill's own, written by an agent (D-62)", "Written by shipmill."),
    MarkKind(
        "needs-decision",
        (
            _key("zone", _K.NAME),
            _key("to", _K.LOGIN, _R),
            _key("head", _K.SHA),
            _key("recheck", _K.DIRECTION),
            _key("asks", _K.WORD, words="approve"),
            _key("spec", _K.PATH),
            _key("answer", _K.WORD, words="recommended other"),
        ),
        _APP,
        "A question that waits on a person's decision in a zone",
        "Asks @{to} to decide[ in zone {zone}][ at {head}][, rechecking {recheck}][; asks to {asks}][ {spec}]"
        "[; answered with the {answer} option].",
    ),
    MarkKind(
        "relay-refused",
        (_key("reason", _K.WORD, _R, words="format zone"),),
        _APP,
        "A relayed answer shipmill refused, and why",
        "Relay refused: {reason}.",
    ),
    MarkKind(
        "decided",
        (_key("zone", _K.NAME, _R), _key("until", _K.TIME, _R), _key("head", _K.SHA)),
        _APP,
        "A decision shipmill took at notify in a zone, open to a veto until a time",
        "Decided in zone {zone}[ at {head}], open to a veto until {until}.",
    ),
    MarkKind(
        "withdrawn",
        (_key("question", _K.COMMENT),),
        _SESSION,
        "A question withdrawn",
        "Question withdrawn[: {question}].",
    ),
    MarkKind(
        "answers",
        (_key("question", _K.COMMENT, _R),),
        _APP,
        "A comment that answers a question",
        "Answers {question}.",
    ),
    MarkKind(
        "relay",
        (
            _key("by", _K.LOGIN, _R),
            _key("question", _K.COMMENT),
            _key("option", _K.INT),
            _key("own", _K.YES),
            _key("veto", _K.YES),
            _key("basis", _K.WORD, words="item round standing"),
            _key("refused", _K.WORD, words="format zone"),
            _key("answer", _K.WORD, words="accept decline hold edit continue stop"),
            _key("works", _K.WORK, many=True),
            _key("except", _K.WORK, many=True),
            _key("until", _K.DATE),
            _key("item", _K.REF),
            _key("release", _K.YES),
            _key("reason", _K.TEXT),
            _key("goal", _K.GOAL),
            _key("new_goal", _K.YES),
        ),
        _APP,
        "A person's decision relayed from a session, checked against the question's options or the plan's work once",
        "Decision by `@{by}`[ on {question}][: option {option}][: their own answer{own}][: a veto{veto}]"
        "[: {answer}][ {works}][ except {except}][ until {until}][ until {item} closes]"
        "[ until the next release{release}][ under {goal}][ under a new goal{new_goal}]"
        "[, basis {basis}][; refused: {refused}][: {reason}].",
    ),
    MarkKind(
        "decision-note",
        (_key("by", _K.LOGIN, _R), _key("choice", _K.TEXT, _R), _key("until", _K.TEXT), _key("accept", _K.YES)),
        _APP,
        "A note of a decision a person took, its choice and condition as the command was given them, and whether "
        "it accepts a self-found issue",
        "Decision note by `@{by}`[, accepting the issue{accept}]: {choice}[, until {until}].",
    ),
    MarkKind(
        "handoff",
        (_key("check", _K.YES), _key("step", _K.TEXT), _key("waits", _K.REF, many=True)),
        _SESSION,
        "A hand-off of the item to a person, its step and the items it waits on, with or without a check that "
        "must hold when it's done",
        "Hand-off[ with a check{check}][: {step}][; waits on {waits}].",
    ),
    MarkKind(
        "done",
        (_key("by", _K.LOGIN, _R),),
        _APP,
        "A done report on an item handed to a person, relayed from a session, and who gave it",
        "Done reported by `@{by}`.",
    ),
    MarkKind("status", (), _APP, "A status comment shipmill keeps on the item", "Status."),
    MarkKind("still-waits", (), _SESSION, "A reminder that the item still waits", "Still waits."),
    MarkKind("verified", (), _APP_SESSION, "The item's check was verified", "Verified."),
    MarkKind("close-confirmed", (), _SESSION, "A close of the item shipmill confirmed", "Close confirmed."),
    MarkKind(
        "reverted",
        (_key("pull", _K.REF, _R), _key("by", _K.REF, _R)),
        _APP,
        "A merged pull request reverted by another",
        "{pull} was reverted by {by}.",
    ),
    MarkKind(
        "check",
        (
            _key("state", _K.WORD, _R, words="failed waiting after"),
            _key("after", _K.TIME),
            _key("who", _K.LOGIN),
        ),
        _SESSION,
        "The state of the item's check: failed, waiting on a person, or due after the time state=after holds",
        "Check {state}[ {after}][ on `@{who}`].",
        rules=(KeyRule("state", "after", needs=("after",)), KeyRule("state", "waiting", only=("who",))),
    ),
    MarkKind(
        "veto-handled",
        (_key("zone", _K.NAME, _R),),
        _SESSION,
        "A veto taken up, in the zone of the decision it reverses",
        "Veto handled in zone {zone}.",
    ),
    MarkKind(
        "waits-on",
        (_key("item", _K.REF, _R), _key("turn", _K.YES)),
        _APP,
        "The item waits on another, or only its turn behind it, which is no hold",
        "Waits[ its turn{turn}] on {item}.",
    ),
    MarkKind(
        "review",
        (_key("verdict", _K.WORD, _R, words="merge refuse"),),
        _APP,
        "A review record's verdict",
        "Review verdict: {verdict}.",
    ),
    MarkKind(
        "findings",
        (_key("confirmed", _K.INT, _R), _key("rejected", _K.INT, _R), _key("minor", _K.INT, _R)),
        _APP,
        "A review's counts of findings",
        "Findings: {confirmed} confirmed, {rejected} rejected, {minor} minor.",
    ),
    MarkKind(
        "writer",
        (_key("session", _K.SESSION, _R),),
        _APP,
        "The session that wrote a pull request's commits",
        "Written by session {session}.",
    ),
    MarkKind(
        "base-red", (_key("branch", _K.PATH, _R),), _SESSION, "The base branch is red", "Base branch {branch} is red."
    ),
    MarkKind(
        "propose",
        (_key("lane", _K.NAME), _key("deploy", _K.NAME)),
        _RELEASE,
        "A release proposal on a lane, or a deploy proposal to an environment",
        "Proposes[ a release on {lane}][ a deploy to {deploy}].",
    ),
    MarkKind("tag", (_key("name", _K.PATH, _R),), _RELEASE, "The tag a proposal releases", "Tag {name}."),
    MarkKind(
        "incident",
        (
            _key("env", _K.NAME, _R),
            _key("tag", _K.PATH),
            _key("commit", _K.SHA),
            _key("to", _K.PATH),
            _key("state", _K.WORD, _R, words="failing proposed rolled-back stopped healthy"),
            _key("cause", _K.WORD, words="health compare"),
            _key("to_commit", _K.SHA),
        ),
        _RELEASE,
        "An incident in an environment, at a tag or a commit, and the tag or commit it rolls back to",
        "Incident in {env}[ at {tag}][ at {commit}][, to {to}][, to {to_commit}], state {state}[, cause {cause}].",
        one_of=("tag", "commit"),
    ),
    MarkKind(
        "project-stopped",
        (_key("reason", _K.TEXT, _R),),
        _SESSION,
        "The project was stopped, for the reason its stop gave",
        "Project stopped: {reason}.",
    ),
    MarkKind("intake-held", (), _SESSION, "Product intake is held", "Intake held."),
    MarkKind(
        "plan",
        (_key("goal", _K.GOAL, _R), _key("rev", _K.INT, _R), _key("work", _K.WORK, _R, many=True)),
        _SESSION,
        "A plan of work for a goal, at a revision, with its work items",
        "Plan for {goal}, revision {rev}: {work}.",
    ),
    MarkKind(
        "plan-item",
        (_key("plan", _K.REF, _R), _key("work", _K.WORK, _R)),
        _SESSION,
        "An issue filed for one work item of a plan",
        "{work} of plan {plan}.",
    ),
    MarkKind(
        "plan-revised", (_key("rev", _K.INT, _R),), _SESSION, "A plan's new revision", "Plan revised: revision {rev}."
    ),
    MarkKind(
        "plan-replaced", (_key("by", _K.REF, _R),), _SESSION, "A plan replaced by another", "Plan replaced by {by}."
    ),
    MarkKind("plan-recheck", (), _SESSION, "A plan asked to be checked again", "Plan recheck."),
    MarkKind(
        "plan-outcome",
        (_key("goal_check", _K.WORD, words="holds fails unknown"),),
        _SESSION,
        "A plan's outcome, by its goal's check, none for a goal with no check",
        "Plan outcome[: goal check {goal_check}].",
    ),
    MarkKind(
        "goal-overdue",
        (_key("goal", _K.GOAL, _R), _key("by", _K.DATE), _key("release", _K.YES)),
        _SESSION,
        "A goal past its horizon, a date or the next release, exactly one of them",
        "{goal} is overdue[: due by {by}][: due by the next release{release}].",
        one_of=("by", "release"),
    ),
    MarkKind(
        "rule-proposal",
        (_key("pulls", _K.INT, _R, many=True), _key("place", _K.WORD, _R, words="lint type import test prose")),
        _SESSION,
        "A proposed rule drawn from pull requests, and where it goes",
        "Rule proposal from pull requests {pulls}, for {place}.",
    ),
    MarkKind("pool-review", (), _APP, "A pool review's issue", "Pool review."),
    MarkKind("pool-run", (_key("at", _K.TIME, _R),), _APP, "One run of the pool review", "Pool run at {at}."),
    MarkKind(
        "pool-state",
        (_key("open", _K.DIGEST, _R), _key("direction", _K.DIGEST)),
        _APP,
        "The digests of the open items and the direction a pool run read, none for a repo with no direction",
        "Pool state: open {open}[, direction {direction}].",
    ),
    MarkKind(
        "upgrade",
        (_key("id", _K.NAME, _R), _key("version", _K.PATH, _R)),
        _APP_RELEASE,
        "A config upgrade's issue, by the upgrade's id and the version that brings it",
        "Upgrade {id} from {version}.",
    ),
    MarkKind("direction", (), _SESSION, "The repo's direction issue", "The direction."),
    MarkKind(
        "permission",
        (_key("key", _K.NAME, _R), _key("access", _K.WORD, _R, words="read write")),
        _APP,
        "A permission shipmill asks the App to be granted",
        "Permission {key}: {access}.",
    ),
    MarkKind(
        "verdict",
        (
            _key("word", _K.WORD, _R, words=_VERDICTS),
            _key("serves", _K.GOAL, many=True),
            _key("lead", _K.GOAL, many=True),
            _key("plan", _K.YES),
            _key("hits", _K.NONGOAL),
            _key("grouped", _K.REF, many=True),
            _key("revisit", _K.PATH, many=True),
            _key("kept", _K.TEXT),
        ),
        _APP_SESSION,
        "A triage verdict and what its wording says",
        "Triage verdict: {word}[; serves {serves}][; leads {lead}][; a plan{plan}][; hits {hits}]"
        "[; grouped into {grouped}][; revisit on {revisit}][; kept open until {kept}].",
    ),
    MarkKind(
        "item",
        (
            _key("builds", _K.PATH),
            _key("spec_for", _K.REF),
            _key("serves", _K.GOAL, many=True),
            _key("evidence", _K.REF, many=True),
            _key("check", _K.YES),
            _key("repairs", _K.PATH),
            _key("part_of", _K.REF),
            _key("depends", _K.REF, many=True),
        ),
        _APP_SESSION,
        "What the body of an item shipmill files says",
        "Filed by shipmill[; builds {builds}][; spec for {spec_for}][; serves {serves}][; evidence {evidence}]"
        "[; has a check{check}][; repairs {repairs}][; part of {part_of}][; depends on {depends}].",
    ),
    # Spec 165: `shipmill gh issue create` writes it under any item pair, from the environment alone,
    # so no session writes it by hand (WRITER_BY_OPERATION)
    MarkKind(
        FILED_KIND,
        (_key("origin", _K.WORD, _R, words="gate steered"),),
        _APP,
        "Where the issue shipmill gh filed came from: a gate session or a session started by hand",
        "Filed from a {origin} session.",
    ),
    # Spec 160 part 2: a person's prose is read once (D-198). The readings comment, one per item by
    # the App, holds a `read` pair per text it read, bound to the text by its id and edited time
    MarkKind(
        READINGS_KIND,
        (),
        _APP,
        "The item's one readings comment, which holds a read marker per text of a person it read",
        "How shipmill read this item's prose:",
    ),
    MarkKind(
        READ_KIND,
        (
            _key("of", _K.COMMENT, _R),
            _key("edited", _K.TIME, _R),
            _key("v", _K.INT, _R),
            _key("holds", _K.REF, many=True),
            _key("until", _K.DATE),
            _key("release", _K.YES),
            _key("veto", _K.YES),
            _key("done", _K.YES),
            _key("question", _K.COMMENT),
            _key("option", _K.INT),
            _key("own", _K.YES),
            _key("answer", _K.WORD, words="accept decline hold edit propose continue stop"),
            _key("works", _K.WORK, many=True),
            _key("except", _K.WORK, many=True),
            _key("reason", _K.NONGOAL),
            _key("item", _K.REF),
            _key("answer_by", _K.DATE),
            _key("depends", _K.REF, many=True),
            _key("part_of", _K.REF),
            _key("check", _K.YES),
            _key("serves", _K.GOAL, many=True),
            _key("spec_for", _K.REF),
            _key("repairs", _K.PATH),
            _key("builds", _K.PATH),
            _key("goal", _K.GOAL),
            _key("new_goal", _K.YES),
            _key("why", _K.TEXT),
        ),
        _APP,
        "What a person's comment or body says that a reader acts on, read once at its edited time",
        "Read as ({of}, edited {edited}, readings v{v}): [holds on {holds}][until {until}]"
        "[until the next stable release{release}][a veto{veto}][a done report{done}][answers {question}]"
        "[with option {option}][with their own answer{own}][plan answer {answer}][work {works}][except {except}]"
        "[reason {reason}][on {item}][answer by {answer_by}][depends on {depends}][part of {part_of}]"
        "[has a check{check}][serves {serves}][spec for {spec_for}][repairs {repairs}][builds {builds}]"
        "[under {goal}]"
        "[under a new goal{new_goal}][why: {why}].",
        joint="; ",
        none="nothing shipmill acts on",
        # part 3e (#2960): an opportunity's accept names its goal, and only an accept does
        rules=(KeyRule("answer", "accept", only=("goal", "new_goal")),),
    ),
    # S-155-8 as spec 166 section 8 amends it: the last pair of a marked write's body, which forge's
    # call path adds whoever writes, so a write that failed ambiguously is read back before it runs again
    MarkKind(
        CALL_KIND,
        (_key("id", _K.NAME, _R),),
        _ANY,
        "One gh write shipmill's call path sent, read back by its id before it is sent again",
        "Sent as write {id}.",
    ),
)

MARKS: Mapping[str, MarkKind] = MappingProxyType({kind.name: kind for kind in _KINDS})
if len(MARKS) != len(_KINDS):
    raise ShipmillError("model.MARKS names a kind twice")


@dataclass(frozen=True, slots=True)
class MarkSpot:
    """S-160-1: where a parsed marker stood: its line in its text, counted from 1, whether its
    pair opened the text, and its text's author and time"""

    line: int
    head: bool
    author: Author
    at: dt.datetime

    def __post_init__(self) -> None:
        if isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 1:
            raise ShipmillError(f"a marker's line counts from 1, got {self.line!r}")
        moment(self.at, "a marker's time")


@dataclass(frozen=True, slots=True)
class Marker:
    """S-160-1, S-160-2: one marker: its kind, its keys' typed values, the repo its refs are
    read against, and where it stood when parsed. A kind or key the registry doesn't know, which
    a newer shipmill wrote, is kept by name in `unknown` and holds no value; for an unknown kind
    `known` is false. S-160-20: `raw` keeps such a key's value as its line spelled it, so the
    item cache stores it and a reader whose registry knows the key types it later"""

    kind: str
    values: Mapping[str, MarkValue]
    repo: str
    spot: MarkSpot | None = None
    unknown: tuple[str, ...] = ()
    raw: Mapping[str, str] = MappingProxyType({})

    def __post_init__(self) -> None:
        if not isinstance(self.repo, str) or REPO.fullmatch(self.repo) is None:
            raise ShipmillError(f"{self.repo!r} is no owner/name repo")
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))
        object.__setattr__(self, "raw", MappingProxyType(dict(self.raw)))
        if not set(self.raw) <= set(self.unknown) or not all(isinstance(v, str) and v for v in self.raw.values()):
            raise ShipmillError(f"a marker's raw values are the spellings of its unknown keys, got {dict(self.raw)!r}")
        kind = MARKS.get(self.kind)
        if kind is None:
            if self.values:
                raise ShipmillError(f"an unknown kind {self.kind!r} holds no value")
            return
        for name, value in self.values.items():
            key = kind.key(name)
            if key is None:
                raise ShipmillError(f"kind {self.kind} has no key {name}; an unknown key is named in unknown")
            key.check(value)
        missing = [k.name for k in kind.keys if k.required and k.name not in self.values]
        if missing:
            raise ShipmillError(f"kind {self.kind} misses its required keys {', '.join(missing)}")
        if kind.one_of and sum(name in self.values for name in kind.one_of) != 1:
            raise ShipmillError(f"kind {self.kind} holds exactly one of {', '.join(kind.one_of)}")
        for rule in kind.rules:
            why = rule.broken(self.kind, self.values)
            if why is not None:
                raise ShipmillError(why)
        clash = [name for name in self.unknown if kind.key(name) is not None]
        if clash:
            raise ShipmillError(f"kind {self.kind} knows the keys {', '.join(clash)} named as unknown")

    @classmethod
    def of(cls, kind: str, repo: str, **values: object) -> Marker:
        """A marker to write: each value typed, or its text read as its key's type"""
        found = MARKS.get(kind)
        if found is None:
            raise ShipmillError(f"{kind!r} is no marker kind model.MARKS lists")
        typed: dict[str, MarkValue] = {}
        for name, value in values.items():
            key = found.key(name)
            if key is None:
                raise ShipmillError(f"kind {kind} has no key {name}")
            typed[name] = key.coerce(value, repo)
        return cls(kind, typed, repo)

    @property
    def known(self) -> bool:
        return self.kind in MARKS

    @property
    def shown(self) -> str:
        """S-160-2: the marker in words, naming what of it a newer shipmill wrote"""
        kind = MARKS.get(self.kind)
        if kind is None:
            return f"unknown marker kind {self.kind}"
        line = kind.visible(self.values, self.repo)
        return f"{line} (unknown keys: {', '.join(self.unknown)})" if self.unknown else line


@dataclass(frozen=True, slots=True)
class Malformed:
    """S-160-1: a line of shipmill's own text that opens a marker and breaks the grammar, by
    its line number and why, never its text"""

    line: int
    why: str

    def __post_init__(self) -> None:
        if isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 1:
            raise ShipmillError(f"a malformed line counts from 1, got {self.line!r}")
        if not self.why or "\n" in self.why:
            raise ShipmillError("why a marker line is malformed is one line")


# spec 050's agent marker line, any attributes after a space (`<!-- shipmill:agent via=gh -->`)
AGENT_LINE = re.compile(rf"{OPEN}:{AGENT_KIND}(?:\s[^>]*)?-->")


def _escape(text: str) -> str:
    return "".join(_ESCAPES.get(char, char) for char in text)


def _unescape(text: str) -> str:
    return _ESCAPE.sub(lambda found: _UNESCAPES[found[0]], text)


def _spell(key: MarkKey, value: MarkValue, repo: str) -> str:
    many: tuple[MarkScalar, ...] = value if isinstance(value, tuple) else (value,)
    return ",".join(_escape(one.shown(repo) if isinstance(one, ItemRef) else key.text(one)) for one in many)


def render(marker: Marker) -> tuple[str, str]:
    """S-160-3, S-160-8: the visible line and the marker line of a marker, refusing a kind or a
    key the registry doesn't list and a value its key's type refuses, so the parser takes back
    every pair it writes"""
    kind = MARKS.get(marker.kind)
    if kind is None:
        raise ShipmillError(f"{marker.kind!r} is no marker kind model.MARKS lists")
    if marker.unknown:
        raise ShipmillError(f"kind {marker.kind} has no keys {', '.join(marker.unknown)}")
    parts = [f"{_PREFIX}{kind.name}"]
    for key in kind.keys:  # the registry's order, so one marker is always spelled alike
        if key.name in marker.values:
            parts.append(f"{key.name}={_spell(key, marker.values[key.name], marker.repo)}")
    return kind.visible(marker.values, marker.repo), " ".join(parts) + _CLOSE


def _signed(lines: Sequence[str]) -> bool:
    """Whether a text's lines carry the agent marker on a line of its own (D-62)"""
    agent = f"{_PREFIX}{AGENT_KIND}{_CLOSE}"
    return any(line.strip(" ") == agent for line in lines)


def marker_like(line: str) -> bool:
    """Whether a whole line looks like a shipmill marker line, in the grammar or not (S-150-11): a
    writer refuses one in text it is handed, so no hand-written marker reaches GitHub"""
    return _MARKER_LIKE.fullmatch(line) is not None


def marker_line(line: str) -> bool:
    """Whether a line is a marker line of the grammar's shape, whole, past spaces: what a reader
    that shows a text's prose leaves out (the retro's report, pr_gate.py's first line)"""
    return _MARKER_LINE.match(line) is not None


def signed(text: str) -> bool:
    """Whether a text carries the agent marker on a line of its own (D-62), as `opening` reads it:
    a text without it is a person's prose"""
    return _signed(text.splitlines())


def _own(lines: Sequence[str], author: Author, app: str | None) -> bool:
    """S-160-6: whether a text is shipmill's own (D-62): it carries the agent marker on a line
    of its own, and where the App is set, the App wrote it, its login compared in any case"""
    return _signed(lines) and (app is None or author.login.lower() == app.lower())


def own(text: str, author: Author, app: str | None) -> bool:
    """S-160-6: whether a text is shipmill's own (D-62), so its markers count"""
    return _own(text.splitlines(), author, app)


class _Broken(Exception):
    """One marker line that breaks the grammar, and why"""


def _read(line: str, repo: str, above: str | None, spot: MarkSpot | None) -> Marker:
    body = line.lstrip(" ")
    if not body.startswith(OPEN):
        raise _Broken("text before the marker")
    if not body.startswith(_PREFIX):
        raise _Broken(f"{body.split()[0]!r} is no shipmill: spelling")
    if not body.endswith(_CLOSE):
        raise _Broken("text after the marker" if "-->" in body else "no closing -->")
    inner = body[len(_PREFIX) : -len(_CLOSE)]
    tokens = inner.split(" ")
    if any(not token for token in tokens):
        raise _Broken("more than one space between parts")
    name, pairs = tokens[0], tokens[1:]
    if ":" in name:
        raise _Broken(f"{name!r}: a shipmill:<kind>: spelling")
    if _KIND.fullmatch(name) is None:
        raise _Broken(f"{name!r} is no kind")
    seen: dict[str, str] = {}
    for pair in pairs:
        word, equals, value = pair.partition("=")
        if not equals:
            raise _Broken(f"positional token {pair!r}")
        if _KEY.fullmatch(word) is None:
            raise _Broken(f"{word!r} is no key")
        if word in seen:
            raise _Broken(f"key {word} given twice")
        if any(_RAW.fullmatch(part) is None for part in value.split(",")):
            raise _Broken(f"key {word}'s value {value!r} holds a character the grammar escapes, or none")
        seen[word] = value
    try:
        marker = typed(name, seen, repo, spot)
    except ShipmillError as error:
        raise _Broken(str(error)) from error
    kind = MARKS.get(name)
    # A newer shipmill's kind or key may show in its visible line, so only a marker of a kind and
    # keys this registry knows is held to the line its template renders
    _visible_above(above, None if kind is None or marker.unknown else kind.visible(marker.values, repo))
    return marker


def typed(name: str, keys: Mapping[str, str], repo: str, spot: MarkSpot | None = None) -> Marker:
    """S-160-1, S-160-20: a marker from its kind and its keys as its line spells them, each value
    typed through `model.MARKS`; a kind or a key the registry doesn't know is kept by name and
    spelling, unknown. A value its key's type refuses, or a required key missing, is refused as
    a ShipmillError naming why. The item cache decodes its rows through it, so a row written
    before the registry knew a kind or a key decodes after it does"""
    kind = MARKS.get(name)
    if kind is None:
        return Marker(name, {}, repo, spot, tuple(keys), keys)
    values: dict[str, MarkValue] = {}
    unknown: dict[str, str] = {}
    for key_name, raw in keys.items():
        key = kind.key(key_name)
        if key is None:
            unknown[key_name] = raw
            continue
        texts = raw.split(",")
        if len(texts) > 1 and not key.many:
            raise ShipmillError(f"key {key_name} holds one value, got a list")
        try:
            read = tuple(key.read(_unescape(text), repo) for text in texts)
            values[key_name] = read if key.many else read[0]
            key.check(values[key_name])
        except ShipmillError as error:
            raise ShipmillError(f"key {key_name}: {error}") from error
    missing = [k.name for k in kind.keys if k.required and k.name not in values]
    if missing:
        raise ShipmillError(f"kind {name} misses its required keys {', '.join(missing)}")
    return Marker(name, values, repo, spot, tuple(unknown), unknown)


def spelled(marker: Marker) -> dict[str, str]:
    """S-160-19: a marker's keys as its line spells them, an unknown key's as it was read, so
    `typed` gives the same marker back"""
    kind = MARKS.get(marker.kind)
    found: dict[str, str] = {}
    if kind is not None:
        for key in kind.keys:
            if key.name in marker.values:
                found[key.name] = _spell(key, marker.values[key.name], marker.repo)
    missing = [name for name in marker.unknown if name not in marker.raw]
    if missing:
        raise ShipmillError(f"kind {marker.kind}'s unknown keys {', '.join(missing)} were read with no spelling")
    return found | dict(marker.raw)


def _visible_above(above: str | None, expected: str | None) -> None:
    if above is None or not above.strip() or OPEN in above:
        raise _Broken("no visible line above the marker")
    if expected is not None and above.strip() != expected:
        raise _Broken(f"its visible line says {above.strip()!r}, its keys say {expected!r}")


def _markers(
    lines: Sequence[str], repo: str, spot: Callable[[int, bool], MarkSpot | None]
) -> tuple[Marker | Malformed, ...]:
    """The markers of a text's lines in line order, as `parse` and `marks` read them: the one
    loop over the grammar. spot gives a marker's spot from its line, counted from 1, and whether
    its pair opened the text"""
    first = next((n for n, line in enumerate(lines) if line.strip()), None)
    found: list[Marker | Malformed] = []
    for index, line in enumerate(lines):
        if OPEN not in line:
            continue
        above = lines[index - 1] if index else None
        try:
            found.append(_read(line, repo, above, spot(index + 1, index - 1 == first)))
        except _Broken as refused:
            found.append(Malformed(index + 1, str(refused)))
    return tuple(found)


def parse(
    text: str, author: Author, at: dt.datetime, repo: str, *, app: str | None = None
) -> tuple[Marker | Malformed, ...]:
    """S-160-1, S-160-6, S-160-8: the markers of a text in line order, each a `model.Marker`
    with typed values, and a `model.Malformed` for each line holding `<!-- shipmill` that breaks
    the grammar or disagrees with its visible line. A text that is not shipmill's own (D-62) is
    a person's prose and holds none. `app` is the App's login where the App is set"""
    lines = text.splitlines()
    if not _own(lines, author, app):
        return ()
    return _markers(lines, repo, lambda line, head: MarkSpot(line, head, author, at))


def written(text: str, repo: str) -> tuple[tuple[int, str | None, Marker | Malformed], ...]:
    """Spec 160 section 2: each line of a text about to be written as shipmill's own that opens
    `<!-- shipmill`, past leading spaces, as `parse` will read it once posted, each marker with no
    spot, beside its line's number, counted from 1, and the kind the line claims: the name right
    after `<!-- shipmill:`, up to a space, a colon or the close, when it is a kind's spelling; and
    a registered kind's legacy `<!-- shipmill-<kind>` spelling claims that kind, malformed, so the
    write check refuses it (D17: `shipmill-upgrade:`, `shipmill-direction`, `shipmill-permission:`).
    None for a line that claims none, such as a `shipmill-` spelling of no registered kind. A line
    holding `<!-- shipmill` after other text opens none and is left out. `shipmill gh`'s write
    check reads it"""
    lines = text.splitlines()
    found: list[tuple[int, str | None, Marker | Malformed]] = []
    for index, line in enumerate(lines):
        body = line.lstrip(" ")
        if not body.startswith(OPEN):
            continue
        legacy = _legacy(body)
        if legacy is not None:
            why = f"`{OPEN}-{legacy}` is the legacy spelling of kind {legacy}, which no reader reads"
            found.append((index + 1, legacy, Malformed(index + 1, why)))
            continue
        name = body[len(_PREFIX) :].split(" ", 1)[0].split(":", 1)[0] if body.startswith(_PREFIX) else ""
        name = name.removesuffix("-->")
        claimed = name if _KIND.fullmatch(name) else None
        above = lines[index - 1] if index else None
        try:
            found.append((index + 1, claimed, _read(line, repo, above, None)))
        except _Broken as refused:
            found.append((index + 1, claimed, Malformed(index + 1, str(refused))))
    return tuple(found)


def _legacy(body: str) -> str | None:
    """The registered kind a line's legacy `<!-- shipmill-<kind>` spelling names, up to a space, a
    colon or the close; None for any other line"""
    if not body.startswith(f"{OPEN}-"):
        return None
    name = body[len(OPEN) + 1 :].split(" ", 1)[0].split(":", 1)[0].removesuffix("-->")
    return name if name in MARKS else None


def opening(text: str, repo: str) -> tuple[Marker | Malformed, ...]:
    """S-160-1, S-160-6: the markers of the pairs that open a text carrying the agent marker on a
    line of its own, in order: from its first line that isn't blank, each visible line with its
    marker line right under it, up to the first line that is neither, each marker with no spot.
    A pair further down, such as one a comment quotes, is not among them: the opening pair says
    what the text is. A text without the agent marker is a person's prose and holds none. It
    checks no author: D-62's other half, that the App wrote the text, is the caller's own trust
    check on the comment it reads, as a reader that holds a body alone does"""
    lines = text.splitlines()
    if not _signed(lines):
        return ()
    found: list[Marker | Malformed] = []
    for index in _opening_pairs(lines):
        try:
            found.append(_read(lines[index + 1], repo, lines[index], None))
        except _Broken as refused:
            found.append(Malformed(index + 2, str(refused)))
    return tuple(found)


def _opening_pairs(lines: Sequence[str]) -> list[int]:
    """The index of each opening pair's visible line, as `opening` reads them"""
    index = next((n for n, line in enumerate(lines) if line.strip()), len(lines))
    found: list[int] = []
    while index + 1 < len(lines) and OPEN not in lines[index] and OPEN in lines[index + 1]:
        found.append(index)
        index += 2
    return found


def opening_lines(text: str) -> frozenset[int]:
    """The marker lines of the pairs that open a text, each counted from 1, as `opening` places
    them, signed or not: the write check tells a pair an edit moves among them from one it quotes
    further down"""
    return frozenset(index + 2 for index in _opening_pairs(text.splitlines()))


def claimed(line: str) -> str | None:
    """The kind a line that begins as a marker names, whether its keys read or not and whatever signs it; None
    for any other line. It tells a reader which mark a text claims, never that the mark holds"""
    found = _CLAIM.match(line)
    return None if found is None else found["kind"]


def past_opening(text: str) -> str:
    """A text past the pairs that open it, as `opening` reads them, for a reader that shows the
    prose under them (the retro's review record); the text as it is when no pair opens it"""
    lines = text.splitlines()
    pairs = _opening_pairs(lines)
    return "\n".join(lines[pairs[-1] + 2 :]) if pairs else text
