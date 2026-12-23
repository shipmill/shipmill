"""The machine's private file, `~/.config/shipmill/private.toml` (spec 081, D-94), and the secrets
the leak check looks for, lifted from `leaks.py` (spec 169, slice 25). The file is never in a repo,
and no environment variable, flag, config key, or marker in a text names another one"""

import os
import pwd
import re
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.leaks import ListedRepo, Secret, Term, dotenv_secrets

PRIVATE_FILE = Path(".config") / "shipmill" / "private.toml"
TERM_MIN = 3  # a term's least length, trimmed
_KEYS = frozenset({"terms", "secret_files", "repos"})
# a TOML key's first part: basic-quoted, literal-quoted, or bare
_KEY_PART = re.compile(r"""[ \t]*(?:"(?:[^"\\\n]|\\.)*"|'[^'\n]*'|[A-Za-z0-9_-]+)""")


def account_home(lookup: Callable[[int], pwd.struct_passwd] = pwd.getpwuid) -> Path:
    """The home folder of the account this process runs as, from the password database: $HOME
    names no other private file, since a session can set it (D-94). A lookup the host's directory
    service fails is a one-line ShipmillError, never a fall back to $HOME (#1673)"""
    uid = os.getuid()
    try:
        entry = lookup(uid)
    except KeyError as exc:
        raise ShipmillError(
            f"the password database did not resolve uid {uid}, so the private file's home is unknown;"
            " the host's directory service failed the lookup: retry the command"
        ) from exc
    return Path(entry.pw_dir)


@dataclass(frozen=True, slots=True)
class Private:
    """The private file as loaded: where it is, whether it exists, its terms, the secret files
    it names (`~` expanded), each kept with its path as written for the findings, and the
    private repos it lists (S-081-20)"""

    path: Path
    present: bool
    terms: tuple[Term, ...]
    secret_files: tuple[tuple[str, Path], ...]
    repos: tuple[ListedRepo, ...]

    @classmethod
    def load(cls, home: Path) -> Private:
        """The private file under home; one with no file holds nothing. An unknown key (by its
        line), a wrong type (by its key), a term under 3 characters, a repos entry that isn't
        owner/name or owner/* (by its place), or a file that isn't TOML exits 2 naming the file
        (Q-1)"""
        path = home / PRIVATE_FILE
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return cls(path, False, (), (), ())
        except OSError as exc:
            raise ShipmillError(
                f"{path} can't be read ({exc.strerror}); the leak check reads it before any write"
            ) from None
        # Neither error's own text reaches the message: the parser's quotes the file's keys, which
        # may be private terms, and the decoder's the bytes; only where it failed (#1407)
        refuses = "fix it, the leak check refuses every write until then"
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ShipmillError(f"{path} isn't UTF-8 at byte {exc.start}; {refuses}") from None
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ShipmillError(
                f"{path} isn't valid TOML at line {exc.lineno}, column {exc.colno}; {refuses}"
            ) from None
        # An unknown key is named by its line, never its text, which may be a private term (#1416)
        if set(data) - _KEYS:
            raise ShipmillError(
                f"{path} has an unknown key at line {_unknown_line(text)}; "
                "it takes only terms, secret_files, and repos (spec 081)"
            )
        listed = _strings(data, "terms", path)
        short = next((text for text in listed if len(text.strip()) < TERM_MIN), None)
        if short is not None:
            raise ShipmillError(
                f"{path}'s terms holds a term under {TERM_MIN} characters ({len(short.strip())}); "
                "list a longer one, since a short one matches common words"
            )
        terms = tuple(Term.of(text.strip()) for text in listed)
        files = tuple((given, _expanded(given, home)) for given in _strings(data, "secret_files", path))
        repos: list[ListedRepo] = []
        for place, given in enumerate(_strings(data, "repos", path), 1):
            entry = ListedRepo.of(given)
            if entry is None:  # named by its place, never its text, which is a private name
                raise ShipmillError(
                    f"{path}'s repos holds an entry that isn't owner/name or owner/* (entry {place}); {refuses}"
                )
            repos.append(entry)
        return cls(path, True, terms, files, tuple(repos))


def _unknown_line(text: str) -> int:
    """The line of text's first top-level key outside terms, secret_files, and repos: a table header's
    first part or a root key's. tomllib gives no positions, so this scans text, which has
    already parsed, statement by statement, stepping over strings, comments, and arrays"""
    position, line, root = 0, 1, True
    while position < len(text):
        while position < len(text) and text[position] in " \t\r":
            position += 1
        if position == len(text):
            break
        if text[position] in "#\n":
            position, line = _statement_end(text, position, 0, line)
            continue
        depth = 0
        if text[position] == "[":
            depth = 2 if text.startswith("[[", position) else 1
            position += depth
            root = False
        part = _KEY_PART.match(text, position)
        if part is None:
            raise ValueError(f"no key at line {line} of text that parsed as TOML")
        if (depth or root) and _key_name(part.group().strip()) not in _KEYS:
            return line
        position, line = _statement_end(text, part.end(), depth, line)
    raise ValueError("no unknown top-level key in text that has one")


def _key_name(part: str) -> str:
    """A key part as TOML reads it: a quoted part with its escapes decoded"""
    return next(iter(tomllib.loads(f"{part} = 0")))


def _statement_end(text: str, position: int, depth: int, line: int) -> tuple[int, int]:
    """The position past the newline that ends the statement going on at position, at depth
    brackets open, and the line it starts"""
    while position < len(text):
        char = text[position]
        if char == "\n":
            position, line = position + 1, line + 1
            if depth == 0:
                return position, line
        elif char == "#":
            newline = text.find("\n", position)
            position = len(text) if newline < 0 else newline
        elif char in "\"'":
            end = _string_end(text, position)
            line += text.count("\n", position, end)
            position = end
        else:
            depth += (char in "[{") - (char in "]}")
            position += 1
    return position, line


def _string_end(text: str, position: int) -> int:
    """The position past the string that opens at position: basic or literal, on one line or
    many; a multi-line one may end in up to two more quotes than its delimiter"""
    quote = text[position]
    delimiter = quote * 3 if text.startswith(quote * 3, position) else quote
    position += len(delimiter)
    while position < len(text):
        if quote == '"' and text[position] == "\\":
            position += 2
        elif text.startswith(delimiter, position):
            position += len(delimiter)
            extra = 0
            while len(delimiter) == 3 and extra < 2 and text.startswith(quote, position):
                position, extra = position + 1, extra + 1
            return position
        else:
            position += 1
    raise ValueError("an unclosed string in text that parsed as TOML")


def _expanded(given: str, home: Path) -> Path:
    """A secret_files path with a leading `~` as home, the private file's own, never $HOME,
    which a session can set (D-94); `~user` as the password database has it"""
    if given == "~" or given.startswith("~/"):
        return home / given[2:]
    return Path(given).expanduser()


def _strings(data: dict[str, object], key: str, path: Path) -> list[str]:
    """data's key as a list of strings, [] without it; any other type exits 2 naming the key"""
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ShipmillError(f"{path}'s {key} must be a list of strings")
    return [item for item in value if isinstance(item, str)]


def _read_dotenv(path: Path, shown: str, why: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) else "it isn't UTF-8"
        raise ShipmillError(f"{shown} can't be read ({reason}); {why}") from None


def checkout_dotenvs(top: Path, tracked: Iterable[str]) -> list[str]:
    """The names of the dotenv files in the checkout's root, `.env` and `.env.*`, that git
    doesn't track (tracked: the names among them git does), sorted"""
    kept = set(tracked)
    names = [
        entry.name
        for entry in top.iterdir()
        if (entry.name == ".env" or entry.name.startswith(".env.")) and not entry.is_dir()
    ]
    return sorted(name for name in names if name not in kept)


def secrets(top: Path | None, tracked: Iterable[str], private: Private) -> tuple[Secret, ...]:
    """The secrets of the checkout at top (its untracked `.env` and `.env.*`; none without a
    checkout) and of the private file's secret_files. A file that can't be read exits 2 naming
    it, and a secret_files path the key too"""
    found: list[Secret] = []
    if top is not None:
        for name in checkout_dotenvs(top, tracked):
            text = _read_dotenv(top / name, str(top / name), "the leak check reads the checkout's .env files")
            found.extend(dotenv_secrets(text, name))
    for given, path in private.secret_files:
        why = f"fix secret_files in {private.path}; the leak check refuses every write until then"
        found.extend(dotenv_secrets(_read_dotenv(path, f"secret_files' {given}", why), given))
    return tuple(found)
