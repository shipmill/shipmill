"""shipmill's delivery hooks for Claude Code (spec 026, D-36)

`delivery.py pre` reads a PreToolUse input for Bash and refuses a command the delivery rules
forbid, in a repo whose .github/shipmill.toml has an [agents] section: exit 2 with three lines
on stderr, the refused command, the rule, and the command to run instead. `delivery.py post`
reads a PostToolUse input for Edit, Write, and MultiEdit, and after an edit of the direction
(docs/product.md, docs/product/) or a REVIEW.md runs `shipmill product check --local` (spec
071: never the product home's direction) or `shipmill review check`: exit 2 shows each problem
the check's JSON names to the model. Exit 0 allows; exit 1 means the input wasn't the hook JSON,
or a check didn't run to an answer, a crash included. hooks/hooks.json runs it with a Python
3.11+ that uv finds or installs, and exits 1 itself, letting the command run, when it can't
start it (D-40).

`delivery.py stop` reads a Stop input (spec 062): in a headless gate session (SHIPMILL_GATE=1)
of a repo with [agents], a final message that addresses the maintainer (@SHIPMILL_MAINTAINER, or
a line starting with one of ADDRESSES) while the transcript holds no successful issue create or
needs-decision label exits 2, once per session: stop_hook_active and a refusal record in the
temporary directory each let a later stop end. What it can't read exits 1, never 2.

One rule of `pre` runs in every repo, with or without a config, and outside any repo (D-160,
#2498): bare-shipmill refuses a command whose program is shipmill, by name or a path ending in
/shipmill, which runs whatever release is on PATH, with the same words after `uvx
shipmill==<version>`, the plugin's own. It comes last, so an earlier rule's refusal keeps its
name and its Instead line is pinned too. `delivery.py start` is the SessionStart hook: when a
shipmill on PATH answers `shipmill --version` with another version than the plugin's, it
prints both and the command to run on stdout; it installs nothing, reads no network, runs that
one command with a timeout under a second, and always exits 0.

Stdlib only and Python 3.11+ (tomllib), since the plugin can't import the installed shipmill.
The hooks catch an agent's mistake: a command shlex can't split, and `bash -c`, `eval`,
`$(...)`, and here-documents, pass; the trust filter (D-16) is the control against hostile
text. No command but a `git push`, or a rebase's, merge's, or cherry-pick's `--continue` while
one stopped, and no edit but of the direction or a REVIEW.md, may start a process, and each
call reads a repo's config, and its pyproject.toml, at most once. A `gh api graphql` call's `-F query=@file`, `-F
<variable>=@file`, and --input file are read too, to tell a merge mutation's mergeMethod
(#1373); one the hook can't read, such as stdin, is refused.

The leaks rule (spec 081, D-94) judges a `git push` the other rules allow: it runs `uvx
shipmill==<version> leaks push` with the push's remote and refspecs and refuses the push when
that exits 2 with findings, can't run, or takes over 45 seconds, printing its output after the
three lines.

The app-writes rule applies only where the App is available to the session (spec 033, D-54):
a non-empty SHIPMILL_APP_KEY in the hook's own environment, which shipmill gate sets on every
session it starts, or the App's key file at $HOME/.config/shipmill/app-<app_id>.pem, checked
with one stat and never read. A command's own NAME=value assignments are never read for it.
session-trailer and review-writer (spec 118, D-132) are on exactly where app-writes is, by the
same reading: a git commit needs --trailer "Shipmill-Session: <id>", and shipmill review record
--writer <id>, the id the hook input's session_id gives; an input with no session id refuses
both. A rebase, cherry-pick, revert, or merge isn't git commit and is never refused by them,
but for D-150: where they are on, `git rebase --continue`, `git merge --continue`, or `git
cherry-pick --continue` while one stopped (a rebase-merge or rebase-apply folder, a MERGE_HEAD,
or a CHERRY_PICK_HEAD in the git folder: a linked worktree's own, or the one --git-dir or a
GIT_DIR= assignment names) and the index differs from HEAD, such as a resolved conflict, is
refused until that change is committed with the session's trailer, so its writer shows; --abort,
--skip, and a stop with nothing staged pass (#2405).

The uv-run rule (D-82) applies only in a session shipmill gate started headless, whose
--settings env sets SHIPMILL_GATE=1, read from the hook's own environment alone: there `uv run`
starts only python, pytest, ruff, mypy, a [hooks] uv_run program, a path to a .py file, or an
entry of the checkout's [project.scripts]; a call to test_proof.py, which starts the command
after its `--`, is refused when that command would be, or when its program is none the headless
allowlist runs as a call of its own: gh, git, uv, or uvx, as written (S-076-11). Its known
limit: `uv run python -c`, the allowlist's `Bash(uvx *)`, and `uv tool run`, the long form of
uvx, still start any program, so it narrows the routing around a denied command without closing
it.

The gate-checkout rule (D-155, #2345) applies in the same gate sessions: a git write (switch,
checkout, commit, cherry-pick, push, reset, rebase, merge, pull, revert, am, restore) from a
subagent, a hook input with an agent_id, is refused when its working tree (--work-tree, else -C,
else the cwd) is the session's own checkout, CLAUDE_PROJECT_DIR in the hook's environment,
compared as resolved real paths. The subagent's own worktree, with its own .git file, passes;
with no CLAUDE_PROJECT_DIR the rule passes. The gate session's own call (D-264, #3955) is
refused there too when it commits, or puts the checkout on a branch: a git switch without
--detach, or a git checkout with -b, -B, --orphan, or --track, or of one revision, with no paths,
that doesn't read as a commit (a hex id, HEAD, or a name under origin/, refs/remotes/, or
refs/tags/); its Instead line names a worktree of its own.
"""

from __future__ import annotations

import fnmatch
import io
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TextIO

CONFIG = Path(".github") / "shipmill.toml"
# The CLI runs as `uvx shipmill==<version>`, the version in the plugin's own plugin.json one
# folder above hooks/ (spec 031, D-43): the release the plugin was written against, never a
# bare shipmill from PATH. It runs anywhere the hook does: the hook itself needs uv, and a
# headless session's allowlist has `Bash(uvx *)`
PLUGIN_JSON = Path(__file__).resolve().parents[1] / ".claude-plugin" / "plugin.json"
PLUGIN_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
EVENTS = {"pre": "PreToolUse", "post": "PostToolUse"}
EDITS = frozenset({"Edit", "Write", "MultiEdit"})
CUT = 200  # the refused command, as the first line shows it
SHA = "<sha>"  # the lease's commit, which only the session knows: the remote branch it last fetched

# A Bash rule sees one process; Runner starts one and Context carries it, so a test counts them
Runner = Callable[[Sequence[str], Path], "subprocess.CompletedProcess[str]"]
ReadConfig = Callable[[Path], "str | None"]  # the config's text; None when there is no such file
# A Runner with a timeout in seconds, past which it raises subprocess.TimeoutExpired (spec 081)
TimedRunner = Callable[[Sequence[str], Path, float], "subprocess.CompletedProcess[str]"]


def run(cmd: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True, check=False)


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


class BadInput(ValueError):
    """The hook input isn't the JSON object Claude Code sends: exit 1"""


class ConfigError(ValueError):
    """The config doesn't parse, or a key the hooks read is malformed"""


class PluginError(ValueError):
    """The plugin's plugin.json is missing, isn't JSON, or holds no X.Y.Z version: exit 2"""


def shipmill(path: Path = PLUGIN_JSON) -> tuple[str, ...]:
    """`uvx shipmill==<version>`, the version in the plugin's plugin.json (spec 031)"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PluginError(f"{path} is missing: the plugin's version names the shipmill it runs") from None
    except json.JSONDecodeError as exc:
        raise PluginError(f"{path} is not JSON: {exc}") from None
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not PLUGIN_VERSION.match(version):
        raise PluginError(f"{path}: version is {version!r}, not X.Y.Z")
    return ("uvx", f"shipmill=={version}")


# --- The hook input --------------------------------------------------------------------------


@dataclass(frozen=True)
class HookInput:
    event: str
    tool: str
    tool_input: Mapping[str, object]
    cwd: Path
    session_id: object = None  # as the input gives it, any type; spec 118's rules read it
    agent_id: str | None = None  # set when a subagent makes the call (D-155)

    def text(self, key: str) -> str:
        value = self.tool_input.get(key)
        if not isinstance(value, str):
            what = "has no" if key not in self.tool_input else "has a non-string"
            raise BadInput(f"the {self.tool} input {what} tool_input.{key}")
        return value


def parse_input(text: str) -> HookInput:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BadInput(f"stdin is not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise BadInput("stdin is not a JSON object")
    for key in ("hook_event_name", "tool_name"):
        if key not in data:
            raise BadInput(f"the input has no {key}")
        if not isinstance(data[key], str):
            raise BadInput(f"the input's {key} is not a string")
    if "tool_input" not in data:
        raise BadInput("the input has no tool_input")
    tool_input = data["tool_input"]
    if not isinstance(tool_input, dict):
        raise BadInput("the input's tool_input is not an object")
    cwd = data.get("cwd")
    if cwd is not None and (not isinstance(cwd, str) or not os.path.isabs(cwd)):
        raise BadInput("the input's cwd is not an absolute path")
    where = Path(cwd) if cwd else Path.cwd()
    agent = data.get("agent_id")
    if agent is not None and (not isinstance(agent, str) or not agent):
        raise BadInput("the input's agent_id is not a non-empty string")
    return HookInput(data["hook_event_name"], data["tool_name"], tool_input, where, data.get("session_id"), agent)


# --- The config ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Config:
    """What the hooks read of a repo whose config has [agents]"""

    app_id: int | None = None
    default_branch: bool = True  # [hooks] default_branch
    private: tuple[str, ...] = ()  # [hooks] private
    uv_run: tuple[str, ...] = ()  # [hooks] uv_run: programs a gate session's uv run may start besides the built-in
    merge: str = "squash"  # [agents] merge: the method a pull request lands with, squash without the key (D-96)


MERGE_METHODS = ("squash", "merge")  # [agents] merge's values, as shipmill's AgentsConfig reads them (spec 072)
HOOKS_KEYS = frozenset({"default_branch", "private", "uv_run"})


def parse_config(text: str) -> Config | None:
    """The config, or None when it has no [agents] section and no rule applies; ConfigError
    names what is wrong, as the refusal's Rule line shows it"""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"the config doesn't parse: {exc}") from None
    if "agents" not in data:
        return None
    agents = data["agents"]
    if not isinstance(agents, dict):
        raise ConfigError("[agents] is not a table")
    app_id = agents.get("app_id")
    if app_id is not None and (not isinstance(app_id, int) or isinstance(app_id, bool) or app_id < 1):
        raise ConfigError(f"[agents] app_id must be an integer of 1 or more, got {app_id!r}")
    merge = agents.get("merge", "squash")
    if not isinstance(merge, str) or merge not in MERGE_METHODS:
        raise ConfigError(f'[agents] merge must be "squash" or "merge", got {merge!r}')
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ConfigError("[hooks] is not a table")
    unknown = sorted(set(hooks) - HOOKS_KEYS)
    if unknown:
        raise ConfigError(f"[hooks] has an unknown key: {unknown[0]}")
    default_branch = hooks.get("default_branch", True)
    if not isinstance(default_branch, bool):
        raise ConfigError(f"[hooks] default_branch must be true or false, got {default_branch!r}")
    private = hooks.get("private", [])
    if not isinstance(private, list) or not all(isinstance(glob, str) and glob for glob in private):
        raise ConfigError(f"[hooks] private must be a list of globs, got {private!r}")
    uv_run = hooks.get("uv_run", [])
    if not isinstance(uv_run, list) or not all(isinstance(name, str) and name for name in uv_run):
        raise ConfigError(f"[hooks] uv_run must be a list of program names, got {uv_run!r}")
    return Config(app_id, default_branch, tuple(private), tuple(uv_run), merge)


@dataclass(frozen=True)
class Broken:
    message: str


PYPROJECT = Path("pyproject.toml")


def parse_scripts(text: str) -> frozenset[str]:
    """pyproject.toml's [project.scripts] names; ConfigError when it doesn't parse or the
    table has the wrong shape"""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{PYPROJECT} doesn't parse: {exc}") from None
    project = data.get("project", {})
    if not isinstance(project, dict):
        raise ConfigError(f"{PYPROJECT}: [project] is not a table")
    scripts = project.get("scripts", {})
    if not isinstance(scripts, dict):
        raise ConfigError(f"{PYPROJECT}: [project.scripts] is not a table")
    return frozenset(scripts)


@dataclass
class Configs:
    """Each repo's config, and its pyproject.toml's [project.scripts], read at most once per call"""

    read: ReadConfig
    seen: dict[Path, Config | Broken | None] = field(default_factory=dict)
    scripts_seen: dict[Path, frozenset[str] | Broken] = field(default_factory=dict)

    def at(self, root: Path) -> Config | Broken | None:
        if root not in self.seen:
            self.seen[root] = self._load(root)
        return self.seen[root]

    def scripts(self, root: Path) -> frozenset[str] | Broken:
        """The checkout's [project.scripts] names; none without a pyproject.toml"""
        if root not in self.scripts_seen:
            self.scripts_seen[root] = self._scripts(root)
        return self.scripts_seen[root]

    def _scripts(self, root: Path) -> frozenset[str] | Broken:
        try:
            text = self.read(root / PYPROJECT)
        except (OSError, UnicodeDecodeError) as exc:
            return Broken(f"{PYPROJECT} can't be read: {exc}")
        if text is None:
            return frozenset()
        try:
            return parse_scripts(text)
        except ConfigError as exc:
            return Broken(str(exc))

    def _load(self, root: Path) -> Config | Broken | None:
        try:
            text = self.read(root / CONFIG)
        except (OSError, UnicodeDecodeError) as exc:
            return Broken(f"the config can't be read: {exc}")
        if text is None:
            return None
        try:
            return parse_config(text)
        except ConfigError as exc:
            return Broken(str(exc))


def repo_root(start: Path) -> Path | None:
    """The nearest folder holding a .git folder, or a worktree's .git file; no subprocess"""
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return None


# --- Reading a Bash command ------------------------------------------------------------------

PUNCTUATION = "();<>|&\n"
OPERATORS = sorted(
    ("&&", "||", ";;", "<<<", "<<-", "<<", ">>", "<&", ">&", "&>", "<>", ">|", "|&", "&", "|", ";", "\n")
    + ("(", ")", "<", ">"),
    key=len,
    reverse=True,
)
SEPARATORS = frozenset({"&&", "||", ";;", "&", "|", "|&", ";", "\n"})
PIPES = frozenset({"|", "|&"})
REDIRECTS = frozenset({"<<<", "<<-", "<<", ">>", "<&", ">&", "&>", "<>", ">|", "<", ">"})
KEYWORDS = frozenset({"!", "{", "if", "then", "elif", "else", "while", "until", "do", "time"})
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
WORD_START = " \t\n;&|()"


HERE_DOC = re.compile(r"<<-?[ \t]*(\S+)")


def _delimiter(word: str) -> str:
    return re.sub(r"[;&|()<>].*", "", word).replace("'", "").replace('"', "").replace("\\", "")


def _past_bodies(command: str, i: int, pending: list[str]) -> int:
    """The index past the here-document bodies that start after the newline at i"""
    lines = command[i + 1 :].split("\n")
    skipped = 0
    while pending and skipped < len(lines):
        if lines[skipped].strip() == pending[0]:
            pending.pop(0)
        skipped += 1
    pending.clear()
    return i + 1 + sum(len(line) + 1 for line in lines[:skipped])


def _substitution_end(command: str, i: int) -> int:
    """The index past the `)` closing a `$(` whose body starts at i, with its own quotes and
    here-documents, so a body's `"` doesn't end the double quotes around the `$(...)`"""
    depth = 1
    pending: list[str] = []
    quote = ""
    while i < len(command):
        ch = command[i]
        if quote == "'":
            quote = "" if ch == "'" else quote
        elif ch == "\\":
            i += 1
        elif quote == '"' and command.startswith("$(", i):
            i = _substitution_end(command, i + 2)
            continue
        elif quote == '"':
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            quote = ch
        elif not command.startswith("<<<", i) and (match := HERE_DOC.match(command, i)) is not None:
            pending.append(_delimiter(match.group(1)))
            i = match.end()
            continue
        elif ch == "\n" and pending:
            i = _past_bodies(command, i, pending)
            continue
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return i


def _strip(command: str) -> str:
    """The command without comments, line continuations, and here-document bodies, which the
    hooks don't read; quotes are kept for shlex"""
    out: list[str] = []
    pending: list[str] = []  # here-document delimiters whose bodies start at the next newline
    quote = ""
    i = 0
    while i < len(command):
        ch = command[i]
        if quote == "'":
            out.append(ch)
            quote = "" if ch == "'" else quote
        elif ch == "\\" and command[i + 1 : i + 2] == "\n":
            i += 1
        elif ch == "\\":
            out.append(command[i : i + 2])
            i += 1
        elif quote == '"' and command.startswith("$(", i):
            # "$(cat <<'EOF' ... EOF)": one word, kept as text with its own quotes escaped
            end = _substitution_end(command, i + 2)
            out.append(command[i:end].replace("\\", "\\\\").replace('"', '\\"'))
            i = end
            continue
        elif quote == '"':
            out.append(ch)
            quote = "" if ch == '"' else quote
        elif ch in "'\"":
            out.append(ch)
            quote = ch
        elif ch == "#" and (i == 0 or command[i - 1] in WORD_START):
            end = command.find("\n", i)
            i = len(command) if end < 0 else end
            continue
        elif command.startswith("<<", i) and not command.startswith("<<<", i):
            match = HERE_DOC.match(command, i)
            if match is None:
                out.append(ch)
            else:
                pending.append(_delimiter(match.group(1)))
                out.append(match.group(0))
                i = match.end()
                continue
        elif ch == "\n" and pending:
            out.append(ch)
            i = _past_bodies(command, i, pending)
            continue
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _units(token: str) -> list[str]:
    """A run of punctuation, such as `);` or `&&\\n`, as its operators"""
    units = []
    while token:
        op = next((o for o in OPERATORS if token.startswith(o)), token[0])
        units.append(op)
        token = token[len(op) :]
    return units


def _lex(command: str) -> list[tuple[str, bool]]:
    """Words and operators; ValueError when shlex can't split it"""
    lexer = shlex.shlex(_strip(command), posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    found: list[tuple[str, bool]] = []
    for token in lexer:
        if token and all(ch in PUNCTUATION for ch in token):
            found.extend((unit, True) for unit in _units(token))
        else:
            found.append((token, False))
    return found


@dataclass(frozen=True)
class Simple:
    """One simple command: its leading NAME=value assignments, its words, the program first,
    and the directory it runs in"""

    assignments: tuple[str, ...]
    words: tuple[str, ...]
    cwd: Path

    @property
    def program(self) -> str:
        return os.path.basename(self.words[0])

    def text(self) -> str:
        return shlex.join((*self.assignments, *self.words))


def _simple(words: list[str], cwd: Path) -> Simple | None:
    while words and words[0] in KEYWORDS:
        words = words[1:]
    head = 0
    while head < len(words) and ASSIGNMENT.match(words[head]):
        head += 1
    assignments, rest = words[:head], words[head:]
    if rest and os.path.basename(rest[0]) == "env":  # env NAME=value gh ...
        i = 1
        while i < len(rest) and (rest[i].startswith("-") or ASSIGNMENT.match(rest[i])):
            if rest[i] in ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"):
                i += 1
            elif ASSIGNMENT.match(rest[i]):
                assignments.append(rest[i])
            i += 1
        rest = rest[i:]
    return Simple(tuple(assignments), tuple(rest), cwd) if rest else None


def _cd(words: Sequence[str], cwd: Path) -> Path:
    args = [w for w in words[1:] if w not in ("-L", "-P", "-e", "-@")]
    if not args:
        return Path.home()
    if args[0] == "-":
        return cwd
    return Path(os.path.normpath(os.path.join(cwd, os.path.expanduser(args[0]))))


def commands(command: str, cwd: Path) -> list[Simple]:
    """The simple commands of a Bash command line, each with the directory a `cd` before it
    reached; ValueError when shlex can't split it"""
    tokens = _lex(command)
    found: list[Simple] = []
    dirs = [cwd]  # a subshell's cd ends with it
    words: list[str] = []

    def end(separator: str) -> None:
        nonlocal words
        simple = _simple(words, dirs[-1])
        words = []
        if simple is None:
            return
        found.append(simple)
        if simple.program == "cd" and separator not in PIPES:
            dirs[-1] = _cd(simple.words, dirs[-1])

    i = 0
    while i < len(tokens):
        token, operator = tokens[i]
        if not operator:
            words.append(token)
        elif token in SEPARATORS:
            end(token)
        elif token in REDIRECTS:
            if words and words[-1].isdigit():  # 2>&1: the descriptor isn't an argument
                words.pop()
            if i + 1 < len(tokens) and not tokens[i + 1][1]:
                i += 1  # the redirect's target
        elif token == "(" and words and words[-1].endswith("$"):
            depth = 1  # $(...): a substitution the hooks don't read; it stays an argument
            while depth and i + 1 < len(tokens):
                i += 1
                if tokens[i] == ("(", True):
                    depth += 1
                elif tokens[i] == (")", True):
                    depth -= 1
            words[-1] += "(...)"
        elif token == "(":
            end(token)
            dirs.append(dirs[-1])
        else:  # ")"
            end(token)
            if len(dirs) > 1:
                dirs.pop()
        i += 1
    end("\n")
    return found


# --- What a command is -----------------------------------------------------------------------

GIT_VALUE_OPTIONS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"})


@dataclass(frozen=True)
class GitCall:
    where: Path  # the directory git runs in, after any -C
    sub: int  # the subcommand's index in the words


def git_call(cmd: Simple) -> GitCall | None:
    if cmd.program != "git":
        return None
    where = cmd.cwd
    i = 1
    while i < len(cmd.words) and cmd.words[i].startswith("-"):
        if cmd.words[i] == "-C" and i + 1 < len(cmd.words):
            where = Path(os.path.normpath(os.path.join(where, os.path.expanduser(cmd.words[i + 1]))))
        if cmd.words[i] in GIT_VALUE_OPTIONS:
            i += 1
        i += 1
    return GitCall(where, i) if i < len(cmd.words) else None


def is_push(cmd: Simple) -> bool:
    call = git_call(cmd)
    return call is not None and cmd.words[call.sub] == "push"


@dataclass(frozen=True)
class GhCall:
    shipmill: bool  # through `shipmill gh`, directly or through uvx
    start: int  # the index in the words of gh's first argument

    def args(self, cmd: Simple) -> tuple[str, ...]:
        return cmd.words[self.start :]


def _shipmill_sub(words: Sequence[str], at: int, sub: Sequence[str] = ("gh",)) -> int | None:
    """The index after sub when words[at] is shipmill and its subcommand is sub, such as gh, or
    review record"""
    i = at + 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] == "--repo" else 1
    return i + len(sub) if tuple(words[i : i + len(sub)]) == tuple(sub) else None


def shipmill_call(cmd: Simple, sub: Sequence[str]) -> int | None:
    """The index after sub when cmd runs shipmill's sub: shipmill itself, `uvx
    shipmill==<version>`, or `uvx --from <spec> shipmill`; None for any other command"""
    if cmd.program == "shipmill":
        return _shipmill_sub(cmd.words, 0, sub)
    if cmd.program in ("uvx", "uv"):
        for at in range(1, len(cmd.words)):
            word = cmd.words[at]
            pinned = SHIPMILL_SPEC.match(word) is not None or os.path.basename(word) == "shipmill"
            start = _shipmill_sub(cmd.words, at, sub) if pinned else None
            if start is not None:
                return start
    return None


# The shipmill package as uvx runs it: bare, with extras, or with any version specifier, such as
# shipmill==0.57.0, shipmill@latest, shipmill>=0.57, or shipmill[x]==0.57.0; each runs shipmill
# from PyPI, so its gh is shipmill gh, which the rebase-merge rule still checks
SHIPMILL_SPEC = re.compile(r"^shipmill(?:\[[^\]]*\])?(?:\s*[=<>!~@].*)?$")


def gh_call(cmd: Simple) -> GhCall | None:
    if cmd.program == "gh":
        return GhCall(False, 1)
    start = shipmill_call(cmd, ("gh",))  # uvx shipmill==<version> gh ..., uvx --from <spec> shipmill gh ...
    return None if start is None else GhCall(True, start)


GH_VALUE_OPTIONS = frozenset({"-R", "--repo"})


GH_SWITCHES = frozenset({"--as-host"})  # the one flag of shipmill gh's own that takes no value


def _gh_words(args: Sequence[str]) -> list[str]:
    """The words gh finds its command by, the group first: as gh does, a flag written alone (-c,
    --codespace) takes the word after it as its value, and one with `=` or bundled takes none"""
    found: list[str] = []
    i = 0
    while i < len(args) and args[i] != "--":
        word = args[i]
        if not word.startswith("-"):
            found.append(word)
        elif "=" not in word and word not in GH_SWITCHES and (word.startswith("--") or len(word) == 2):
            i += 1
        i += 1
    return found


def gh_command(args: Sequence[str]) -> tuple[str, str]:
    """The command group and subcommand, such as ("pr", "merge"); "" when absent"""
    found = [*_gh_words(args)[:2], "", ""]
    return found[0], found[1]


def _syncs_a_repo(args: Sequence[str]) -> bool:
    """Whether `gh repo sync` names a repo; with none it moves the checkout's own branch"""
    words = list(args[args.index("sync") + 1 :])
    while words:
        word = words.pop(0)
        if not word.startswith("-") or word == "--":
            return bool(word != "--" or words)
        if word in SYNC_VALUE_OPTIONS:
            del words[:1]
    return False


# gh's own commands that write to GitHub, by group (2.108). One not listed passes (D-54): the hook
# catches an agent's mistake, and `shipmill gh` refuses what it doesn't know
GH_WRITES: Mapping[str, frozenset[str]] = {
    "issue": frozenset(
        {"create", "new", "comment", "edit", "close", "reopen", "delete", "lock", "unlock", "pin", "unpin"}
        | {"transfer", "develop"}
    ),
    "pr": frozenset(
        {"create", "new", "comment", "edit", "close", "reopen", "merge", "review", "ready", "lock", "unlock"}
        | {"update-branch", "revert"}
    ),
    "label": frozenset({"create", "edit", "delete", "clone"}),
    "release": frozenset({"create", "new", "edit", "delete", "delete-asset", "upload"}),
    "workflow": frozenset({"run", "enable", "disable"}),
    "run": frozenset({"rerun", "cancel", "delete"}),
    "repo": frozenset({"create", "new", "edit", "delete", "rename", "archive", "unarchive", "fork"}),
    "secret": frozenset({"set", "delete", "remove"}),
    "variable": frozenset({"set", "delete", "remove"}),
    "cache": frozenset({"delete"}),
    "discussion": frozenset({"create", "comment", "edit"}),
    "project": frozenset(
        {"close", "copy", "create", "delete", "edit", "field-create", "field-delete", "item-add", "item-archive"}
        | {"item-create", "item-delete", "item-edit", "link", "mark-template", "unlink"}
    ),
    "gist": frozenset({"create", "new", "delete", "edit", "rename"}),
    "agent-task": frozenset({"create"}),
    "codespace": frozenset({"create", "delete", "edit", "rebuild", "stop"}),
    "skill": frozenset({"publish"}),
    "ssh-key": frozenset({"add", "delete"}),
    "gpg-key": frozenset({"add", "delete"}),
}
GH_NESTED_WRITES: Mapping[tuple[str, str], frozenset[str]] = {  # a subcommand with its own
    ("event", "subscription"): frozenset({"create", "delete"}),
    ("issue", "artifact"): frozenset({"create", "new", "delete", "edit"}),
    ("repo", "autolink"): frozenset({"create", "new", "delete"}),
    ("repo", "deploy-key"): frozenset({"add", "delete"}),
    ("codespace", "ports"): frozenset({"visibility"}),
}
GH_GROUP_NAMES: Mapping[str, str] = {  # gh's other names for a group
    "agent": "agent-task",
    "agents": "agent-task",
    "agent-tasks": "agent-task",
    "cs": "codespace",
    "skills": "skill",
}
SYNC_VALUE_OPTIONS = frozenset({"-b", "--branch", "-s", "--source"})
API_FIELDS = ("-f", "-F", "--field", "--raw-field")
# `gh api`'s flags that take a value, as gh's own parser reads them; any other is a switch
API_LONG_VALUES = frozenset(
    {"--cache", "--field", "--header", "--hostname", "--input", "--jq", "--method", "--preview", "--raw-field"}
    | {"--template"}
)
API_SHORT_VALUES = "FHqXpft"
METHOD_HEADERS = frozenset({"x-http-method-override", "x-http-method", "x-method-override"})


@dataclass(frozen=True)
class ApiField:
    """One `gh api` field, `key=value`: its flag (-f, -F, --field, --raw-field), and the index of
    the word holding it in gh's arguments"""

    flag: str
    text: str  # key=value
    word: int

    @property
    def key(self) -> str:
        return self.text.partition("=")[0]

    @property
    def value(self) -> str:
        return self.text.partition("=")[2]

    @property
    def typed(self) -> bool:
        """-F and --field read `@file` as the file's contents; -f and --raw-field never do"""
        return self.flag in ("-F", "--field")


@dataclass(frozen=True)
class ApiCall:
    method: str | None  # -X's value
    fields: tuple[ApiField, ...]
    inputs: tuple[str, ...]  # each --input's value
    endpoint: str | None
    headers: tuple[str, ...] = ()  # each -H's value

    @property
    def graphql(self) -> bool:
        return self.endpoint is not None and (self.endpoint == "graphql" or self.endpoint.endswith("/graphql"))


def _api_flags(args: Sequence[str]) -> Iterator[tuple[str, str, int]]:
    """`gh api`'s flags as gh reads them, each with its value and the index of the word holding the
    value, and each positional argument under the name "". A value flag takes the next word, or
    its own word's rest: after `=`, or after its letter, last of any bundled with it. The word
    api itself is left out, wherever it stands"""
    i, named = 0, False
    while i < len(args):
        word = args[i]
        i += 1
        if word == "--":
            yield from (("", rest, k) for k, rest in enumerate(args[i:], start=i))
            return
        if not word.startswith("-") or word == "-":
            if named or word != "api":
                yield "", word, i - 1
            named = named or word == "api"
            continue
        if word.startswith("--"):
            name, attached, value = word.partition("=")
            takes = name in API_LONG_VALUES
        else:
            cut = next((k for k, letter in enumerate(word) if k and letter in API_SHORT_VALUES), None)
            takes = cut is not None
            name, value = (word, "") if cut is None else (f"-{word[cut]}", word[cut + 1 :].removeprefix("="))
            attached = value
        if takes and not attached and i < len(args):
            value, i = args[i], i + 1
        yield name, value, i - 1


def api_call(args: Sequence[str]) -> ApiCall:
    """`gh api`'s method, fields, --input files, headers and endpoint, from gh's arguments"""
    method: str | None = None
    fields: list[ApiField] = []
    inputs: list[str] = []
    headers: list[str] = []
    endpoint: str | None = None
    for name, value, at in _api_flags(args):
        if name in ("-X", "--method"):
            method = value
        elif name in API_FIELDS:
            fields.append(ApiField(name, value, at))
        elif name == "--input":
            inputs.append(value)
        elif name in ("-H", "--header"):
            headers.append(value)
        elif name == "" and endpoint is None:
            endpoint = value
    return ApiCall(method, tuple(fields), tuple(inputs), endpoint, tuple(headers))


def _api_write(args: Sequence[str]) -> bool:
    """`gh api`: -X other than GET, or a field or --input without -X GET; for graphql, a query
    that holds mutation. A query read from a file (`-F query=@file`) or --input counts as a
    write, since the hook reads no file to tell: `shipmill gh` runs a read as well. So does a
    method named in a header"""
    call = api_call(args)
    if any(header.partition(":")[0].strip().lower() in METHOD_HEADERS for header in call.headers):
        return True
    if call.endpoint == "graphql":
        queries = [f for f in call.fields if f.key == "query"]
        from_file = any(f.typed and f.value.startswith("@") for f in queries)
        return bool(call.inputs) or from_file or any("mutation" in f.value for f in queries)
    if call.method is not None:
        return call.method.upper() != "GET"
    return bool(call.fields) or bool(call.inputs)


def is_gh_write(args: Sequence[str]) -> bool:
    group, sub = gh_command(args)
    if group == "api":
        return _api_write(args)
    group = GH_GROUP_NAMES.get(group, group)
    if (group, sub) == ("repo", "sync"):
        return _syncs_a_repo(args)
    nested = GH_NESTED_WRITES.get((group, sub))
    if nested is not None:
        return any(word in nested for word in _gh_words(args)[2:3])
    return sub in GH_WRITES.get(group, frozenset())


# --- The rules -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Context:
    runner: Runner  # for the git push rules that read the remote's default branch, and the checks
    configs: Configs
    plugin: Path = PLUGIN_JSON  # the plugin.json whose version the CLI runs at (spec 031)
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)  # the hook's own environment (spec 033)
    timed: TimedRunner | None = None  # for the leak check, which has a timeout (spec 081); None: runner's
    session: object = None  # the hook input's session_id as given, read by session_id() (spec 118)
    agent: str | None = None  # the hook input's agent_id: a subagent's call (D-155)


APP_KEY = "SHIPMILL_APP_KEY"  # the gate sets it on every session it starts (spec 033)


def app_available(app_id: int, env: Mapping[str, str]) -> bool:
    """Spec 033, D-54: the App is available to the session when the hook's own environment has
    a non-empty SHIPMILL_APP_KEY, or when the App's key file is at
    $HOME/.config/shipmill/app-<app_id>.pem. One stat at most: the file is never opened, and
    no process starts. A HOME that is unset or not absolute counts only the variable, so no
    path in the repo can stand in for the host's"""
    if env.get(APP_KEY):
        return True
    home = env.get("HOME", "")
    if not os.path.isabs(home):
        return False
    return os.path.isfile(os.path.join(home, ".config", "shipmill", f"app-{app_id}.pem"))


@dataclass(frozen=True)
class Rule:
    name: str
    text: str  # the Rule line
    source: str  # where it is written
    guards: Callable[[Simple], bool]  # the rule judges this command, so a broken config refuses it
    # the command to run instead, or what to do when no command is left; None allows
    check: Callable[[Simple, Config, Context], Simple | str | None]
    gate: bool = False  # judged only in a headless session shipmill gate started (D-82)


def _with_args(cmd: Simple, call: GhCall, args: Sequence[str]) -> Simple:
    return replace(cmd, words=(*cmd.words[: call.start], *args))


MERGE_VALUE_OPTIONS = frozenset(
    {"-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email", "--match-head-commit"}
    | GH_VALUE_OPTIONS
)
MERGE_VALUE_SHORTS = "bFtAR"


def _merge_swap(args: Sequence[str], method: str, to: str) -> list[str] | None:
    """gh pr merge's arguments with --<to> for --<method> or its letter (-r, -s), bundled or
    not (as in -dr); None when no word names method. A flag given any value (--squash=1, -s=T,
    -ds=true, which gh's flag parser reads as true) names it too, so no spelling of a value
    gets past the rule"""
    letter = method[0]
    out: list[str] = []
    named = False
    i = 0
    while i < len(args):
        word = args[i]
        short = re.fullmatch(r"-([A-Za-z]+)(=.*)?", word, re.DOTALL)
        if word == f"--{method}" or word.startswith(f"--{method}="):
            named = True
        elif short is not None:  # -r, bundled as in -dr, or with a value as in -r=true
            letters, value = short.group(1), short.group(2) or ""
            cut = next((k for k, ch in enumerate(letters) if ch in MERGE_VALUE_SHORTS), len(letters))
            named = named or letter in letters[:cut]
            kept = letters[:cut].replace(letter, "") + letters[cut:]
            if value and (cut < len(letters) or not letters.endswith(letter)):  # the value isn't method's
                kept += value
            if kept:
                out.append(f"-{kept}")
            if cut == len(letters) - 1 and not value:  # a value option last: its value is the next word
                out.extend(args[i + 1 : i + 2])
                i += 1
        elif word in MERGE_VALUE_OPTIONS:
            out.extend(args[i : i + 2])
            i += 1
        else:
            out.append(word)
        i += 1
    return [*out, f"--{to}"] if named else None


# GraphQL's merge mutations (#1373): each takes mergeMethod, MERGE when omitted
GRAPHQL_MERGE = re.compile(r"\b(?:mergePullRequest|enablePullRequestAutoMerge)\s*\(")
# what the hook reads past in a query: a block string, a string, a comment
GRAPHQL_SKIP = re.compile(r'"""(?:\\"""|[^"]|"(?!""))*"""|"(?:\\.|[^"\\\n])*"|#[^\n\r]*')
GRAPHQL_METHOD = re.compile(r"\bmergeMethod\b(?:\s*:\s*(\$?[A-Za-z_]\w*))?")
GRAPHQL_INPUT = re.compile(r"\binput\s*:\s*\$([A-Za-z_]\w*)")
GRAPHQL_FIELD_KEY = re.compile(r"^([^\[\]]+)\[([^\[\]]+)\]$")  # gh's nested field, input[mergeMethod]
GRAPHQL_METHODS = frozenset({"MERGE", "SQUASH", "REBASE"})


@dataclass(frozen=True)
class Written:
    """A value as gh sends it, and where the command writes it: the index of the word in gh's
    arguments, or the file gh reads it from"""

    value: object
    word: int | None = None
    file: str | None = None
    literal: bool = False  # the word is a query that holds the value inline


@dataclass(frozen=True)
class Unread:
    """A variable's value from a file the hook can't read, such as stdin"""

    why: str


@dataclass(frozen=True)
class Merges:
    """A gh api graphql call's merge mutations: each method it names (MERGE for one it omits),
    upper-case, and why the hook can't tell one, or None when it can tell them all"""

    methods: tuple[Written, ...]
    unread: str | None


GRAPHQL_FILE_MAX = 1 << 20  # a query or body file past this is not read: it counts as unread


def _graphql_file(path: str, cwd: Path) -> str | None:
    """A file gh reads for `@path` or --input path; None for stdin, a file the hook can't read,
    one past GRAPHQL_FILE_MAX, or no regular file: a FIFO or a device such as /dev/zero or
    /dev/stdin would hang the hook, which opens without blocking and reads regular files only"""
    if path in ("", "-"):
        return None
    try:
        fd = os.open(Path(cwd, os.path.expanduser(path)), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                return None
            data = file.read(GRAPHQL_FILE_MAX + 1)
    except OSError:
        return None
    if len(data) > GRAPHQL_FILE_MAX:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _graphql_args(text: str, at: int) -> str | None:
    """The argument list of the call whose ( is at text[at - 1], to its ); None if unclosed"""
    depth = 1
    for i in range(at, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return text[at:i]
    return None


def graphql_merges(cmd: Simple, args: Sequence[str]) -> Merges | None:
    """A gh api graphql call's merge mutations, mergePullRequest and enablePullRequestAutoMerge:
    the query from -f/-F query= (an -F @file read), or from an --input file's JSON, and each
    mutation's mergeMethod from a literal, a variable a field or the --input's variables gives,
    or GitHub's default, MERGE. None when the call is no graphql call, or holds no merge
    mutation and its whole query is read"""
    api = api_call(args)
    if not api.graphql:
        return None
    unread: list[str] = []
    queries: list[Written] = []
    scalars: dict[str, list[Written]] = {}  # a variable gh sends: m from -f m=SQUASH
    objects: dict[str, dict[str, list[Written]]] = {}  # input from -f input[mergeMethod]=SQUASH

    def why(path: str) -> str:
        return f"{'stdin' if path in ('', '-') else path} cannot be read"

    def read(path: str) -> str | None:
        text = _graphql_file(path, cmd.cwd)
        if text is None:
            unread.append(why(path))
        return text

    for f in api.fields:
        if f.typed and f.value.startswith("@") and f.key == "query":
            text = read(f.value[1:])
            if text is None:
                continue
            written = Written(text, file=f.value[1:])
        elif f.typed and f.value.startswith("@"):  # a variable's file counts only if a merge reads it
            text = _graphql_file(f.value[1:], cmd.cwd)
            written = Written(Unread(why(f.value[1:])) if text is None else text.strip(), file=f.value[1:])
        else:
            written = Written(f.value, word=f.word, literal=f.key == "query")
        nested = GRAPHQL_FIELD_KEY.match(f.key)
        if f.key == "query":
            queries.append(written)
        elif nested is not None:
            objects.setdefault(nested.group(1), {}).setdefault(nested.group(2), []).append(written)
        elif f.key != "operationName":
            scalars.setdefault(f.key, []).append(written)
    for path in api.inputs:
        text = read(path)
        if text is None:
            continue
        try:
            body = json.loads(text)
        except json.JSONDecodeError:
            unread.append(f"{path} is not JSON")
            continue
        if not isinstance(body, dict):
            unread.append(f"{path} is not a JSON object")
            continue
        if isinstance(body.get("query"), str):
            queries.append(Written(body["query"], file=path))
        variables = body.get("variables")
        for name, value in (variables if isinstance(variables, dict) else {}).items():
            if isinstance(value, dict):
                for key, item in value.items():
                    objects.setdefault(name, {}).setdefault(key, []).append(Written(item, file=path))
            else:
                scalars.setdefault(name, []).append(Written(value, file=path))

    methods: list[Written] = []

    def method(found: Written) -> None:
        name = found.value.upper() if isinstance(found.value, str) else None
        if name in GRAPHQL_METHODS:
            methods.append(replace(found, value=name))
        elif isinstance(found.value, Unread):
            unread.append(found.value.why)
        else:
            unread.append(f"mergeMethod {found.value!r} names no merge method")

    for query in queries:
        assert isinstance(query.value, str)
        text = GRAPHQL_SKIP.sub(lambda m: '""' if m.group().startswith('"') else " ", query.value)
        for call in GRAPHQL_MERGE.finditer(text):
            inside = _graphql_args(text, call.end())
            if inside is None:
                unread.append("its arguments do not close")
                continue
            named = list(GRAPHQL_METHOD.finditer(inside))
            for found in named:
                value = found.group(1)
                if value is None:
                    unread.append("a mergeMethod holds no enum value")
                elif value.startswith("$"):
                    given = scalars.get(value[1:], [])
                    if not given:
                        unread.append(f"{value} is not given")
                    for written in given:
                        method(written)
                else:
                    method(replace(query, value=value))
            variable = GRAPHQL_INPUT.search(inside)
            if not named and variable is not None:
                name = variable.group(1)
                if name not in objects:
                    unread.append(f"${name} is not given")
                for written in objects.get(name, {}).get("mergeMethod", []):
                    method(written)
                if name in objects and "mergeMethod" not in objects[name]:
                    methods.append(Written("MERGE"))
            elif not named:
                methods.append(Written("MERGE"))
    if not methods and not unread:
        return None
    return Merges(tuple(methods), unread[0] if unread else None)


def _graphql_swapped(cmd: Simple, call: GhCall, merges: Merges, method: str, to: str) -> Simple | str | None:
    """The call with each mergeMethod that names method swapped for to: in the query, or in the
    field that gives its variable; what to change when a file names it; None when none does"""
    old, new = method.upper(), to.upper()
    hits = [w for w in merges.methods if w.value == old]
    if not hits:
        return None
    files = sorted({w.file for w in hits if w.file is not None})
    if files:
        return f"set mergeMethod to {new} in {', '.join(files)}, then run: {cmd.text()}"
    args = list(call.args(cmd))
    swap = re.compile(rf"(\bmergeMethod\s*:\s*){old}\b", re.IGNORECASE)
    for w in hits:
        assert w.word is not None
        word = args[w.word]
        if w.literal:
            args[w.word] = swap.sub(rf"\g<1>{new}", word)
        else:  # the field's value is the word's tail: key=SQUASH, -fkey=SQUASH, --field=key=SQUASH
            head, _, _ = word.rpartition("=")
            args[w.word] = f"{head}={new}"
    return _with_args(cmd, call, args)


def _merge_guards(method: str) -> Callable[[Simple], bool]:
    """A rule judging every gh pr merge, a gh api call whose merge_method is method, and a gh
    api graphql call with a merge mutation, or a query the hook can't read"""

    def guards(cmd: Simple) -> bool:
        call = gh_call(cmd)
        if call is None:
            return False
        args = call.args(cmd)
        if gh_command(args) == ("pr", "merge"):
            return True
        if gh_command(args)[0] != "api":
            return False
        return any(f"merge_method={method}" in word for word in args) or graphql_merges(cmd, args) is not None

    return guards


def _method_swapped(cmd: Simple, method: str, to: str) -> Simple | str | None:
    """The command with method swapped for to: gh pr merge's flag, a gh api call's
    merge_method, or a graphql merge mutation's mergeMethod; what to do when the hook can't
    read a mutation's method (fail closed, #1373); None when it names no method"""
    call = gh_call(cmd)
    if call is None:
        return None
    args = call.args(cmd)
    group, sub = gh_command(args)
    if (group, sub) == ("pr", "merge"):
        swapped = _merge_swap(args, method, to)
        return None if swapped is None else _with_args(cmd, call, swapped)
    if group != "api":
        return None
    merges = graphql_merges(cmd, args)
    if merges is not None:
        if merges.unread is not None:
            return (
                f"the hook cannot read the mergeMethod of a merge mutation ({merges.unread}); write it inline,"
                f" mergeMethod: {to.upper()}, in -f query=, or give its variable as a -f field, then run the call"
            )
        return _graphql_swapped(cmd, call, merges, method, to)
    field = f"merge_method={method}"
    if any(field in word for word in args):
        return _with_args(cmd, call, [word.replace(field, f"merge_method={to}") for word in args])
    return None


def _rebase_check(cmd: Simple, config: Config, ctx: Context) -> Simple | str | None:
    """No rebase merge (D-96); instead, the method [agents] merge names"""
    return _method_swapped(cmd, "rebase", config.merge)


def _method_check(cmd: Simple, config: Config, ctx: Context) -> Simple | str | None:
    """Spec 072: under [agents] merge = "merge", a squash merge; instead, a merge commit. Under
    "squash", or no key, both methods pass: --merge is how a stack's base lands, which the hook
    can't tell from another pull request (S-026-10)"""
    return _method_swapped(cmd, "squash", "merge") if config.merge == "merge" else None


PUSH_VALUE_OPTIONS = frozenset({"-o", "--push-option", "--receive-pack", "--exec", "--repo"})


def _lease_ref(refspec: str) -> str:
    src, colon, dst = refspec.partition(":")
    ref = dst if colon else src
    ref = ref.removeprefix("refs/heads/")
    return "<branch>" if ref in ("", "HEAD") else ref


def _force_check(cmd: Simple, config: Config, ctx: Context) -> Simple | None:
    """A force push without a lease pinned to a commit: --force, -f, a + refspec, a bare
    --force-with-lease, or --force-with-lease=<ref>; instead, a lease on each ref the push
    names, pinned to <sha>, with the + dropped"""
    call = git_call(cmd)
    if call is None or cmd.words[call.sub] != "push":
        return None
    words = cmd.words
    out = list(words[: call.sub + 1])
    positions: list[int] = []  # the positional arguments' indexes in out
    pinned: list[str] = []
    unpinned: list[str] = []
    forced = False
    options_end = False
    i = call.sub + 1
    while i < len(words):
        word = words[i]
        if options_end or not word.startswith("-") or word == "-":
            positions.append(len(out))
            out.append(word)
        elif word == "--":
            options_end = True
            out.append(word)
        elif word in PUSH_VALUE_OPTIONS:
            out.extend(words[i : i + 2])
            i += 1
        elif word in ("--force", "--force-with-lease"):
            forced = True
        elif word.startswith("--force-with-lease="):
            ref, colon, _ = word.partition("=")[2].partition(":")
            if colon:
                pinned.append(ref)
                out.append(word)
            else:
                forced = True
                unpinned.append(ref)
        elif re.fullmatch(r"-[A-Za-z]+", word):
            letters = word[1:]
            cut = letters.find("o")  # -o takes a value: the letters after it are the value
            head, tail = (letters, "") if cut < 0 else (letters[:cut], letters[cut:])
            forced = forced or "f" in head
            kept = head.replace("f", "") + tail
            if kept:
                out.append(f"-{kept}")
            if tail == "o" and i + 1 < len(words):
                out.append(words[i + 1])
                i += 1
        else:
            out.append(word)
        i += 1
    refspecs = positions[1:]  # the first positional is the remote
    for at in refspecs:
        if out[at].startswith("+"):
            forced = True
            out[at] = out[at][1:]
    if not forced:
        return None
    refs = [_lease_ref(ref) for ref in unpinned] + [_lease_ref(out[at]) for at in refspecs]
    if not refs:
        refs = ["<branch>"]
    leases = [f"--force-with-lease={ref}:{SHA}" for ref in dict.fromkeys(refs) if ref not in pinned]
    out[call.sub + 1 : call.sub + 1] = leases
    return replace(cmd, words=tuple(out))


ORIGIN_HEAD = "refs/remotes/origin/HEAD"
BRANCH = "<branch>"  # the work branch to push instead, which only the session knows


def _git_out(ctx: Context, where: Path, *args: str) -> str | None:
    """A git query's one line of output; None when it fails, which the rule reads as unknown"""
    try:
        result = ctx.runner(("git", *args), where)
    except OSError:
        return None
    out = result.stdout.strip()
    return out if result.returncode == 0 and out else None


def _push_positionals(words: Sequence[str], start: int) -> tuple[list[int], set[str]]:
    """The indexes of a git push's positional arguments (the remote, then the refspecs), and
    its options"""
    positionals: list[int] = []
    options: set[str] = set()
    options_end = False
    i = start
    while i < len(words):
        word = words[i]
        if options_end or not word.startswith("-") or word == "-":
            positionals.append(i)
        elif word == "--":
            options_end = True
        elif word in PUSH_VALUE_OPTIONS:
            i += 1
        elif re.fullmatch(r"-[A-Za-z]+", word):
            letters = word[1:]
            options.update(f"-{ch}" for ch in letters.partition("o")[0])
            if letters.endswith("o"):  # -o takes the next word as its value
                i += 1
        else:
            options.add(word.partition("=")[0])
        i += 1
    return positionals, options


def _destination(refspec: str) -> str:
    """The branch a refspec writes, without +, refs/heads/, and with HEAD left for the caller"""
    src, colon, dst = refspec.removeprefix("+").partition(":")
    ref = dst if colon and dst else src
    return ref.removeprefix("refs/heads/")


EVERY_BRANCH = frozenset({"--all", "--branches", "--mirror"})


def _lease_to_branch(words: Sequence[str], default: str) -> list[str]:
    """force-push's lease on the default branch, moved to <branch> with the push"""
    prefix = f"--force-with-lease={default}:"
    return [f"--force-with-lease={BRANCH}:{w.removeprefix(prefix)}" if w.startswith(prefix) else w for w in words]


def _default_check(cmd: Simple, config: Config, ctx: Context) -> Simple | None:
    """A push to the default branch, the target of origin/HEAD: a refspec naming it, a glob
    refspec matching it, --all, --branches, or --mirror, or no refspec while the current
    branch's push target is it; instead, the same push to <branch>. Unknown (origin/HEAD
    unset, no upstream) allows; doctor reports an unset origin/HEAD"""
    call = git_call(cmd)
    if not config.default_branch or call is None or cmd.words[call.sub] != "push":
        return None
    positionals, options = _push_positionals(cmd.words, call.sub + 1)
    refspecs = positionals[1:]
    if not refspecs and "--tags" in options and not options & EVERY_BRANCH:
        return None  # tags only: not the current branch's push
    target = _git_out(ctx, call.where, "symbolic-ref", "--quiet", ORIGIN_HEAD)
    if target is None or not target.startswith("refs/remotes/origin/"):
        return None
    default = target.removeprefix("refs/remotes/origin/")
    if not refspecs and options & EVERY_BRANCH:  # every branch, the default one too
        words = [w for w in cmd.words if w.partition("=")[0] not in EVERY_BRANCH]
        words += [] if positionals else ["origin"]
        return replace(cmd, words=(*words, f"HEAD:{BRANCH}"))
    if not refspecs:
        if _git_out(ctx, call.where, "rev-parse", "--symbolic-full-name", "@{push}") != target:
            return None
        words = [*cmd.words] if positionals else [*cmd.words, "origin"]
        return replace(cmd, words=(*words, f"HEAD:{BRANCH}"))
    head: str | None = None
    out = list(cmd.words)
    hit = False
    for at in refspecs:
        word = out[at]
        dst = _destination(word)
        if dst in ("HEAD", "@"):
            if head is None:
                head = _git_out(ctx, call.where, "rev-parse", "--symbolic-full-name", "HEAD") or ""
            dst = head.removeprefix("refs/heads/")
        if dst == default or ("*" in dst and fnmatch.fnmatchcase(default, dst)):
            hit = True
            plus = "+" if word.startswith("+") else ""
            src = word.removeprefix("+").partition(":")[0]
            out[at] = f"{plus}{src}:{BRANCH}"
    return replace(cmd, words=tuple(_lease_to_branch(out, default))) if hit else None


COPIES = frozenset({"cp", "mv", "rsync"})
CP_VALUE_OPTIONS = frozenset({"-S", "--suffix"})
RSYNC_VALUE_OPTIONS = frozenset(
    {"-e", "--rsh", "-f", "--filter", "--exclude", "--include", "--exclude-from", "--include-from"}
    | {"--files-from", "--rsync-path", "-B", "--block-size", "-T", "--temp-dir", "--partial-dir"}
    | {"--backup-dir", "--compare-dest", "--copy-dest", "--link-dest", "--timeout", "--contimeout", "--port"}
    | {"--bwlimit", "-M", "--remote-option", "--info", "--debug", "--max-size", "--min-size", "--suffix"}
    | {"--password-file", "--out-format", "--log-file", "--log-file-format", "--sockopts", "--iconv"}
    | {"--chmod", "--chown", "--usermap", "--groupmap", "--checksum-choice", "--compress-choice"}
    | {"--compress-level", "--skip-compress", "--protocol", "--modify-window", "--max-delete", "--outbuf"}
    | {"--stop-after", "--stop-at", "--max-alloc", "--address", "--write-batch", "--only-write-batch"}
    | {"--read-batch", "--early-input"}
)
RSYNC_VALUE_SHORTS = "efBTM"


def _copy_args(cmd: Simple) -> tuple[list[str], str | None, list[int]]:
    """A cp, mv, or rsync's sources, its destination, and the sources' indexes in the words"""
    rsync = cmd.program == "rsync"
    values = RSYNC_VALUE_OPTIONS if rsync else CP_VALUE_OPTIONS
    shorts = RSYNC_VALUE_SHORTS if rsync else "St"
    target: str | None = None
    at: list[int] = []
    words = cmd.words
    options_end = False
    i = 1
    while i < len(words):
        word = words[i]
        long, eq, attached = word.partition("=")
        if options_end or not word.startswith("-") or word == "-":
            at.append(i)
        elif word == "--":
            options_end = True
        elif not rsync and word in ("-t", "--target-directory"):
            target = words[i + 1] if i + 1 < len(words) else None
            i += 1
        elif not rsync and eq and long == "--target-directory":
            target = attached
        elif word in values:
            i += 1
        elif re.fullmatch(r"-[A-Za-z]+", word):
            letters = word[1:]
            cut = next((k for k, ch in enumerate(letters) if ch in shorts), len(letters))
            if cut < len(letters):
                value = letters[cut + 1 :] or (words[i + 1] if i + 1 < len(words) else "")
                if letters[cut] == "t" and not rsync:
                    target = value
                if not letters[cut + 1 :]:
                    i += 1
        i += 1
    if target is None and at:
        target, at = words[at[-1]], at[:-1]
    return [words[k] for k in at], target, at


def _remote(path: str) -> bool:
    """rsync's host:path, user@host:path, or rsync://"""
    head = path.split("/", 1)[0]
    return "://" in path or (":" in head and not path.startswith(("./", "/")))


def _local(path: str, cwd: Path) -> Path:
    return Path(os.path.realpath(os.path.join(cwd, os.path.expandvars(os.path.expanduser(path)))))


def _glob_regex(glob: str) -> re.Pattern[str]:
    """A [hooks] private glob, relative to the repo root: ** crosses folders, * and ? don't, and
    a glob ending in /** matches its folder too"""
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    pattern = "".join(out)
    if glob.endswith("/**"):
        pattern = f"{pattern[: -len('/.*')]}(?:/.*)?"
    return re.compile(pattern)


WILDCARDS = "*?["


def _may_hold(parts: Sequence[str], glob: str, folder: bool) -> bool:
    """A source at parts may be, or hold, a path matching glob: compared folder by folder, a
    source's own shell wildcard matches any name (the shell expands it, the hook doesn't), a
    glob's ** matches whatever is below, and a folder holds what the glob names deeper"""
    segments = glob.strip("/").split("/")
    wild = False
    for k, part in enumerate(parts):
        if k >= len(segments):
            return False
        if "**" in segments[k]:
            return folder or wild or any(c in part for c in WILDCARDS)
        if any(c in part for c in WILDCARDS):
            wild = True
            if not any(c in segments[k] for c in WILDCARDS) and not fnmatch.fnmatchcase(segments[k], part):
                return False
        elif not _glob_regex(segments[k]).fullmatch(part):
            return False
    return len(parts) < len(segments) and (folder or wild) or (wild and len(parts) == len(segments))


def _private(path: Path, root: Path, globs: Sequence[str]) -> bool:
    """path, inside root, matches a glob or may hold one's files; a folder holding the repo
    holds them all"""
    if path != root and path in root.parents:
        return True
    rel = path.relative_to(root)
    text = "" if rel.as_posix() == "." else rel.as_posix()
    parts = rel.parts if text else ()
    folder = os.path.isdir(path)
    return any(_glob_regex(glob.strip("/")).fullmatch(text) or _may_hold(parts, glob, folder) for glob in globs)


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _private_check(cmd: Simple, config: Config, ctx: Context) -> Simple | str | None:
    """A cp, mv, or rsync of a [hooks] private path to a destination outside the repo; instead,
    the same copy without the private sources, or, when every source is private, to leave them"""
    if not config.private or cmd.program not in COPIES:
        return None
    root_at = repo_root(cmd.cwd)
    if root_at is None:
        return None
    root = Path(os.path.realpath(root_at))
    sources, target, at = _copy_args(cmd)
    if target is None or not sources:
        return None
    rsync = cmd.program == "rsync"
    if not (rsync and _remote(target)) and _inside(_local(target, cmd.cwd), root):
        return None
    leaks: set[int] = set()
    for k, source in zip(at, sources, strict=True):
        if rsync and _remote(source):
            continue
        path = _local(source, cmd.cwd)
        if (_inside(path, root) or path in root.parents) and _private(path, root, config.private):
            leaks.add(k)
    if not leaks:
        return None
    if len(leaks) == len(sources):  # nothing is left to copy: no command to run instead
        return f"leave {shlex.join(cmd.words[k] for k in sorted(leaks))} in the repo"
    return replace(cmd, words=tuple(word for k, word in enumerate(cmd.words) if k not in leaks))


TOKEN_VARIABLES = frozenset({"GH_TOKEN", "GITHUB_TOKEN"})


def _app_guards(cmd: Simple) -> bool:
    call = gh_call(cmd)
    return call is not None and not call.shipmill and is_gh_write(call.args(cmd))


def app_writes_on(config: Config, ctx: Context) -> bool:
    """The app-writes rule's reading (spec 033, D-54): app_id set and the App available to the
    session, from the hook's own environment alone. session-trailer and review-writer are on
    exactly where it is (spec 118), so the three never disagree"""
    return config.app_id is not None and app_available(config.app_id, ctx.env)


def _app_check(cmd: Simple, config: Config, ctx: Context) -> Simple | None:
    """A gh write while app_id is set and the App is available to the session (spec 033);
    where it isn't, the person's own writes are theirs, and nothing is refused"""
    if not _app_guards(cmd) or not app_writes_on(config, ctx):
        return None
    call = gh_call(cmd)
    assert call is not None
    kept = tuple(a for a in cmd.assignments if a.partition("=")[0] not in TOKEN_VARIABLES)
    return Simple(kept, (*shipmill(ctx.plugin), "gh", *call.args(cmd)), cmd.cwd)


# --- Spec 118: each commit and each review record names its session (D-132) ------------------

SESSION_ID_MAX = 64  # a session id is letters, digits, and dashes, 1 to 64 characters
TRAILER_KEY = "Shipmill-Session"
# A --trailer value naming a session: git reads the token in any case, and : or = after it
SESSION_TRAILER = re.compile(rf"\s*{TRAILER_KEY}\s*[:=]\s*(\S*)\s*", re.IGNORECASE)
NO_SESSION = (
    "the hook input names no session (its session_id is missing, or not letters, digits, and dashes of 1 to"
    f" {SESSION_ID_MAX} characters), so nothing it writes can name its session"
)
NO_SESSION_INSTEAD = (
    "run it from a Claude Code session, whose hook input carries its session_id; otherwise stop, as for any"
    " denied tool call"
)
# git commit's options that take a value, the next word or after =; a short one also the rest of its word
COMMIT_VALUE_OPTIONS = frozenset(
    {"-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message", "--author", "--date"}
    | {"--fixup", "--squash", "--cleanup", "-t", "--template", "--pathspec-from-file", "--trailer"}
)
COMMIT_VALUE_SHORTS = "mFCct"
COMMIT_OPTIONAL_SHORTS = "Su"  # -S<keyid>, -u<mode>: a value only in the same word
REVIEW_RECORD = ("review", "record")
REVIEW_VALUE_OPTIONS = frozenset({"--repo", "--head", "--verdict", "--findings", "--body-file", "--writer"})
HELP_OPTIONS = frozenset({"--help", "-h"})


def session_id(value: object) -> str | None:
    """The hook input's session_id when it is a session id (spec 118), else None"""
    if not isinstance(value, str) or not 1 <= len(value) <= SESSION_ID_MAX or not SESSION_ID.fullmatch(value):
        return None
    return value


def is_commit(cmd: Simple) -> bool:
    call = git_call(cmd)
    return call is not None and cmd.words[call.sub] == "commit"


def is_review_record(cmd: Simple) -> bool:
    return shipmill_call(cmd, REVIEW_RECORD) is not None


@dataclass(frozen=True)
class Named:
    """An option naming a value in a command's words: the words it spans, [start, end), and its value"""

    start: int
    end: int
    value: str


def _commit_values(
    words: Sequence[str], start: int, long: str, short: str | None = None
) -> tuple[list[Named], int | None]:
    """A git commit's options named long (--trailer), or its letter short (m, alone, bundled
    as in -am, or with its value in the same word as in -mtext), from words[start], and the
    index of its `--`, if any"""
    found: list[Named] = []
    i = start
    while i < len(words):
        word = words[i]
        name, eq, attached = word.partition("=")
        if word == "--":
            return found, i
        if word == long:
            found.append(Named(i, i + 2, words[i + 1] if i + 1 < len(words) else ""))
            i += 1
        elif eq and name == long:
            found.append(Named(i, i + 1, attached))
        elif re.fullmatch(r"-[A-Za-z].*", word, re.DOTALL):
            letters = word[1:]
            for k, ch in enumerate(letters):
                if not ch.isascii() or not ch.isalpha() or ch in COMMIT_OPTIONAL_SHORTS:
                    break
                if ch in COMMIT_VALUE_SHORTS:
                    rest = letters[k + 1 :]
                    if ch == short:
                        value = rest or (words[i + 1] if i + 1 < len(words) else "")
                        found.append(Named(i, i + (1 if rest else 2), value))
                    i += 0 if rest else 1
                    break
        elif word in COMMIT_VALUE_OPTIONS:
            i += 1
        i += 1
    return found, None


def _commit_trailers(words: Sequence[str], start: int) -> tuple[list[Named], int | None]:
    """A git commit's --trailer options from words[start], and the index of its `--`, if any"""
    return _commit_values(words, start, "--trailer")


def _no_session(guards: Callable[[Simple], bool]) -> Callable[[Simple, Config, Context], str | None]:
    """S-118-3: where app-writes is on, a guarded command of a hook input with no session id is
    refused, whatever it names, since the hook can't tell its session"""

    def check(cmd: Simple, config: Config, ctx: Context) -> str | None:
        if not guards(cmd) or not app_writes_on(config, ctx) or session_id(ctx.session) is not None:
            return None
        return NO_SESSION_INSTEAD

    return check


def _session_check(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """S-118-1: a git commit whose --trailer options name no Shipmill-Session, or one naming
    another id than the hook input's session_id; instead, the same commit with
    --trailer "Shipmill-Session: <id>" in place of each Shipmill-Session trailer"""
    call = git_call(cmd)
    session = session_id(ctx.session)
    if call is None or cmd.words[call.sub] != "commit" or session is None or not app_writes_on(config, ctx):
        return None
    trailers, dashes = _commit_trailers(cmd.words, call.sub + 1)
    matched = [(t, m) for t in trailers if (m := SESSION_TRAILER.fullmatch(t.value)) is not None]
    named = [t for t, _ in matched]
    if {m.group(1).lower() for _, m in matched} == {session.lower()}:
        return None
    dropped = {k for t in named for k in range(t.start, t.end)}
    at = named[0].start if named else len(cmd.words) if dashes is None else dashes
    trailer = f'--trailer "{TRAILER_KEY}: {session}"'  # an id needs no quoting inside double quotes
    head = [shlex.quote(w) for k, w in enumerate(cmd.words[:at]) if k not in dropped]
    tail = [shlex.quote(w) for k, w in enumerate(cmd.words) if k >= at and k not in dropped]
    return " ".join([*map(shlex.quote, cmd.assignments), *head, trailer, *tail])


# Issue 3928: a line of a -m message that starts with #, after any leading whitespace, which a
# headless session's Claude Code denies with nothing but "Permission to use Bash has been denied"
HASH_LINE = re.compile(r"[ \t]*#")


def _message_hash_check(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """A git commit whose -m or --message value, any of them, has a line starting with # (issue
    3928); instead, reword that line and run the commit again, with the trailer session-trailer
    would add. Its -F file and --trailer values are not read"""
    call = git_call(cmd)
    if call is None or cmd.words[call.sub] != "commit":
        return None
    messages, _ = _commit_values(cmd.words, call.sub + 1, "--message", "m")
    line = next((ln for m in messages for ln in m.value.splitlines() if HASH_LINE.match(ln)), None)
    if line is None:
        return None
    run = _session_check(cmd, config, ctx) or cmd.text()
    return (
        f"no line of the -m message may start with #, as the line {shlex.quote(line)} does: rewrap it, or write"
        f" issue N there for #N, then run the reworded commit: {run}"
    )


def _review_writers(words: Sequence[str], start: int) -> tuple[list[Named], int | None]:
    """shipmill review record's --writer options from words[start], and the index of its `--`"""
    found: list[Named] = []
    i = start
    while i < len(words):
        word = words[i]
        name, eq, attached = word.partition("=")
        if word == "--":
            return found, i
        if word == "--writer":
            found.append(Named(i, i + 2, words[i + 1] if i + 1 < len(words) else ""))
            i += 1
        elif eq and name == "--writer":
            found.append(Named(i, i + 1, attached))
        elif word in REVIEW_VALUE_OPTIONS:
            i += 1
        i += 1
    return found, None


def _asks_help(words: Sequence[str], start: int) -> bool:
    """Whether shipmill review record's words from words[start], before any `--`, hold --help or
    -h as an option of their own, not as a value option's value (#2876)"""
    i = start
    while i < len(words):
        word = words[i]
        if word == "--":
            return False
        if word in HELP_OPTIONS:
            return True
        if word in REVIEW_VALUE_OPTIONS:
            i += 1
        i += 1
    return False


def _writer_check(cmd: Simple, config: Config, ctx: Context) -> Simple | None:
    """S-118-5: shipmill review record whose --writer is missing or names another id than the
    hook input's session_id; instead, the same command with --writer <id> in place of each.
    A call asking for its help reads alone and passes (#2876)"""
    start = shipmill_call(cmd, REVIEW_RECORD)
    session = session_id(ctx.session)
    if start is None or session is None or not app_writes_on(config, ctx) or _asks_help(cmd.words, start):
        return None
    writers, dashes = _review_writers(cmd.words, start)
    if writers and {w.value.lower() for w in writers} == {session.lower()}:
        return None
    dropped = {k for w in writers for k in range(w.start, w.end)}
    at = writers[0].start if writers else len(cmd.words) if dashes is None else dashes
    words = [w for k, w in enumerate(cmd.words[:at]) if k not in dropped]
    words += ["--writer", session, *(w for k, w in enumerate(cmd.words) if k >= at and k not in dropped)]
    return replace(cmd, words=tuple(words))


# --- D-150: a conflict resolution is committed as the session's own ------------------------------

REBASE_DIRS = ("rebase-merge", "rebase-apply")  # git's state folder of a stopped rebase, by backend
# What git leaves in the git folder while each operation whose --continue commits a hand
# resolution has stopped (#2405); a linked worktree's own folder holds its own
STOPPED = {"rebase": REBASE_DIRS, "merge": ("MERGE_HEAD",), "cherry-pick": ("CHERRY_PICK_HEAD",)}
SEQUENCER = "sequencer"  # a cherry-pick of several commits, with more to pick after this one
GITDIR_PREFIX = "gitdir:"
GIT_DIR_VARIABLE = "GIT_DIR"


def _git_dir_option(options: Sequence[str]) -> str | None:
    """The --git-dir git's options before the subcommand give; None when they give none"""
    for i, word in enumerate(options):
        if word == "--git-dir" and i + 1 < len(options):
            return options[i + 1]
        if word.startswith("--git-dir="):
            return word.partition("=")[2]
    return None


def _git_dir_assigned(cmd: Simple) -> str | None:
    """The last non-empty GIT_DIR= assignment before the command, as the shell passes it"""
    given = [value for name, _, value in (a.partition("=") for a in cmd.assignments) if name == GIT_DIR_VARIABLE]
    return given[-1] if given and given[-1] else None


def _given_git_dir(cmd: Simple, call: GitCall) -> str | None:
    """The git folder the command names: its --git-dir, which git reads over the environment,
    else its GIT_DIR= assignment; None when it names none"""
    option = _git_dir_option(cmd.words[: call.sub])
    return option if option is not None else _git_dir_assigned(cmd)


def _git_dir(cmd: Simple, call: GitCall) -> Path | None:
    """The git folder the call works in, read from the files alone: its --git-dir or GIT_DIR=,
    else the nearest .git folder, or the folder a linked worktree's .git file names; None when
    unknown"""
    given = _given_git_dir(cmd, call)
    if given is not None:
        return Path(os.path.normpath(os.path.join(call.where, os.path.expanduser(given))))
    root = repo_root(call.where)
    if root is None:
        return None
    dot = root / ".git"
    if dot.is_dir():
        return dot
    try:
        line = dot.read_bytes().decode("utf-8", errors="replace").strip()
    except OSError:
        return None
    if not line.startswith(GITDIR_PREFIX):
        return None
    return Path(os.path.normpath(os.path.join(root, line.removeprefix(GITDIR_PREFIX).strip())))


@dataclass(frozen=True)
class Stop:
    folder: Path  # the git folder that holds the state
    state: str  # STOPPED's entry found there


def stopped(cmd: Simple) -> Stop | None:
    """The stop a `git rebase --continue`, `git merge --continue`, or `git cherry-pick --continue`
    goes on from, where it runs; None for another command, or none of its kind in progress. A
    stat or two, and no process"""
    call = git_call(cmd)
    if call is None or "--continue" not in cmd.words[call.sub + 1 :]:
        return None
    states = STOPPED.get(cmd.words[call.sub], ())
    folder = _git_dir(cmd, call) if states else None
    if folder is None:
        return None
    state = next((name for name in states if (folder / name).exists()), None)
    return None if state is None else Stop(folder, state)


def _uncommitted(cmd: Simple, ctx: Context) -> bool:
    """The index differs from HEAD, or git can't say: a resolution, or a conflict, not yet
    committed. Run with the command's own git options, so -C, -c, --git-dir, and a GIT_DIR=
    assignment read alike"""
    call = git_call(cmd)
    assert call is not None
    options = cmd.words[1 : call.sub]
    assigned = None if _git_dir_option(options) is not None else _git_dir_assigned(cmd)
    if assigned is not None:
        options = (*options, f"--git-dir={assigned}")
    try:
        result = ctx.runner(("git", *options, "diff", "--cached", "--quiet", "HEAD"), cmd.cwd)
    except OSError:
        return True
    return result.returncode != 0


def _resolution_no_session(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """S-118-3's reading for D-150: with no session id, a change left to commit can't be named"""
    if not app_writes_on(config, ctx) or session_id(ctx.session) is not None or not _uncommitted(cmd, ctx):
        return None
    return NO_SESSION_INSTEAD


def _resolution_check(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """D-150: `git rebase --continue`, `git merge --continue`, or `git cherry-pick --continue`
    while it stopped with a change the index holds and HEAD doesn't, such as a resolved conflict
    (#2405); instead, commit it with the session's trailer, then resume. A rebase commits with
    the original commit's message and author and resumes with --continue on the merge backend,
    --skip on the apply backend, whose --continue finds nothing left to apply. A merge or a
    cherry-pick commits with git's prepared message (the picked commit's author), which ends
    it, and a cherry-pick of several commits resumes with --continue. A stop with nothing
    staged, or none in progress, passes"""
    stop = stopped(cmd)
    session = session_id(ctx.session)
    if stop is None or session is None or not app_writes_on(config, ctx) or not _uncommitted(cmd, ctx):
        return None
    call = git_call(cmd)
    assert call is not None
    head = [*map(shlex.quote, cmd.assignments), *map(shlex.quote, cmd.words[: call.sub])]
    trailer = f'--trailer "{TRAILER_KEY}: {session}"'
    if stop.state in REBASE_DIRS:
        commit = " ".join([*head, "commit", "-C", "REBASE_HEAD", trailer])
        skip = replace(cmd, words=(*cmd.words[: call.sub], "rebase", "--skip"))
        resume = cmd.text() if stop.state == "rebase-merge" else skip.text()
        return f"{commit}, then {resume}"
    commit = " ".join([*head, "commit", "--no-edit", "--cleanup=strip", trailer])
    if stop.state == "CHERRY_PICK_HEAD" and (stop.folder / SEQUENCER).is_dir():
        return f"{commit}, then {cmd.text()}"
    return commit


# --- D-155: a subagent never writes with git in the gate session's own checkout ----------------

# git's subcommands that move HEAD, change the working tree or index, make commits, or push
CHECKOUT_WRITES = frozenset(
    {"switch", "checkout", "commit", "cherry-pick", "push", "reset", "rebase", "merge", "pull", "revert", "am"}
    | {"restore"}
)
PROJECT_DIR = "CLAUDE_PROJECT_DIR"  # the session's own checkout, which Claude Code gives each hook


def is_checkout_write(cmd: Simple) -> bool:
    call = git_call(cmd)
    return call is not None and cmd.words[call.sub] in CHECKOUT_WRITES


def _work_tree(cmd: Simple, call: GitCall) -> Path:
    """The working tree a git call writes in: its last --work-tree, else where it runs (its -C)"""
    found = call.where
    words = cmd.words[: call.sub]
    for i, word in enumerate(words):
        if word == "--work-tree" and i + 1 < len(words):
            given = words[i + 1]
        elif word.startswith("--work-tree="):
            given = word.partition("=")[2]
        else:
            continue
        found = Path(os.path.normpath(os.path.join(call.where, os.path.expanduser(given))))
    return found


def _checkout_of(path: Path) -> Path:
    """path's checkout, its nearest folder with a .git, as a resolved real path; path itself without one"""
    real = Path(os.path.realpath(path))
    return repo_root(real) or real


def _gate_checkout_check(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """D-155: in a gate session, a subagent's git write whose working tree is the session's own
    checkout, CLAUDE_PROJECT_DIR, compared as resolved real paths; a subagent's own worktree,
    a folder with its own .git file, is another checkout and passes"""
    project = ctx.env.get(PROJECT_DIR, "")
    call = git_call(cmd)
    if ctx.agent is None or call is None or not os.path.isabs(project):
        return None
    gate = _checkout_of(Path(project))
    if _checkout_of(_work_tree(cmd, call)) != gate:
        return None
    return (
        f"leave the gate checkout {gate} as it is and stop here: report back, so the session that started"
        " you briefs a fresh agent to do this work in its own worktree"
    )


# --- D-264: the gate session itself never branches or commits in its own checkout -------------

SWITCH_FLAGS = "fqmd"  # git switch's short flags that take no value; -c, -C, -t take the branch
# A revision that reads as a commit, not a local branch: a hex id, HEAD and its kin, or a name
# under origin/, refs/remotes/ or refs/tags/, each with an optional ~ or ^ suffix (#3955)
COMMIT_LIKE = re.compile(
    r"(?:[0-9a-fA-F]{7,64}|HEAD|@|FETCH_HEAD|ORIG_HEAD|(?:origin|refs/remotes|refs/tags)/[^~^\s]+)(?:[~^]\S*)?"
)
CHECKOUT_BRANCHING = frozenset({"-b", "-B", "--orphan", "-t", "--track"})
CHECKOUT_SHORT_BRANCHING = "bBt"  # in a bundle such as -qb


def _asks_git_help(args: Sequence[str]) -> bool:
    return "-h" in args or "--help" in args


def _switch_detaches(args: Sequence[str]) -> bool:
    """git switch's arguments ask for --detach: the long form, or -d alone or bundled with
    other flags (as in -qd); a value letter before it (as in -cd) takes the rest as its value"""
    for word in args:
        if word == "--":
            break
        if word == "--detach" or (
            re.fullmatch(r"-[a-zA-Z]+", word) and set(word[1:]) <= set(SWITCH_FLAGS) and "d" in word
        ):
            return True
    return False


def _checkout_branches(args: Sequence[str]) -> bool:
    """git checkout's arguments put HEAD on a branch: a -b, -B, --orphan, -t, or --track
    (bundled too, as in -qb), or, with no --detach, no --, and one word that isn't an option,
    that word when it doesn't read as a commit (COMMIT_LIKE). A lone path reads as a branch
    too, since the hook can't tell them apart without git; `git checkout -- <paths>` restores it.
    A -- with no path after it names no paths, so `git checkout main --` still switches"""
    dashes = False
    if "--" in args:
        dashes = args.index("--") + 1 < len(args)  # paths follow the --
        args = args[: args.index("--")]
    for word in args:
        if word in CHECKOUT_BRANCHING or word.startswith(("--orphan=", "--track=")):
            return True
        if re.fullmatch(r"-[a-zA-Z]+", word) and set(word[1:]) & set(CHECKOUT_SHORT_BRANCHING):
            return True
    if dashes or "--detach" in args:
        return False
    words = [w for w in args if w == "-" or not w.startswith("-")]  # a lone - is the previous branch
    return len(words) == 1 and COMMIT_LIKE.fullmatch(words[0]) is None


def is_own_checkout_branching(cmd: Simple) -> bool:
    """A git commit, a git switch without --detach, or a git checkout that puts HEAD on a
    branch (D-264); a call asking for its help reads alone"""
    call = git_call(cmd)
    if call is None:
        return False
    sub, args = cmd.words[call.sub], cmd.words[call.sub + 1 :]
    if sub not in {"commit", "switch", "checkout"} or _asks_git_help(args):
        return False
    if sub == "switch":
        return not _switch_detaches(args)
    return sub == "commit" or _checkout_branches(args)


def _gate_own_checkout_check(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """D-264: in a gate session, the session's own (no agent_id) commit or switch to a branch
    whose working tree is its own checkout, CLAUDE_PROJECT_DIR, compared as D-155 compares it;
    instead, the same work in a worktree of its own"""
    project = ctx.env.get(PROJECT_DIR, "")
    call = git_call(cmd)
    if ctx.agent is not None or call is None or not os.path.isabs(project):
        return None
    gate = _checkout_of(Path(project))
    if _checkout_of(_work_tree(cmd, call)) != gate:
        return None
    return (
        f"leave the gate checkout {gate} detached, as the next tick needs it: from it, run git worktree add"
        " tmp/<name> origin/main, then branch and commit in tmp/<name>, a worktree of your own"
    )


# A session shipmill gate starts headless carries this in its --settings env (D-82); read from
# the hook's own environment only, never from a command's NAME=value words
GATE_SESSION = "SHIPMILL_GATE"


def gate_session(env: Mapping[str, str]) -> bool:
    return env.get(GATE_SESSION) == "1"


# What a gate session's `uv run` may start (D-82), besides [hooks] uv_run, the checkout's
# [project.scripts], and a path to a .py file
UV_RUN_PROGRAMS = frozenset({"python", "python3", "pytest", "ruff", "mypy"})
# uv's options, global and `uv run`'s, as uv 0.9 documents them: a flag, or one that takes the
# next word (or its own `=value`) as its value. An option not listed is refused, never guessed at,
# since a value option read as a flag would make its value the program
UV_FLAGS = frozenset(
    {"--quiet", "--verbose", "--native-tls", "--offline", "--no-cache", "--no-progress", "--no-config"}
    | {"--no-python-downloads", "--managed-python", "--no-managed-python", "--preview", "--no-preview"}
    | {"--show-settings", "--help", "--version", "--no-project", "--locked", "--frozen", "--no-sync"}
    | {"--isolated", "--active", "--no-active", "--all-extras", "--all-groups", "--no-dev", "--dev"}
    | {"--only-dev", "--no-default-groups", "--all-packages", "--no-editable", "--exact", "--no-env-file"}
    | {"--upgrade", "--reinstall", "--refresh", "--no-build-isolation", "--no-build", "--no-binary"}
    | {"--no-sources", "--compile-bytecode", "--no-index", "--script", "--gui-script", "--module"}
    | {"--system-certs"}
)
UV_VALUE_OPTIONS = frozenset(
    {"--cache-dir", "--color", "--config-file", "--directory", "--project", "--allow-insecure-host"}
    | {"--python-preference", "--extra", "--no-extra", "--group", "--no-group", "--only-group", "--with"}
    | {"--with-editable", "--with-requirements", "--env-file", "--package", "--python", "--index"}
    | {"--default-index", "--index-url", "--extra-index-url", "--find-links", "--index-strategy"}
    | {"--keyring-provider", "--resolution", "--prerelease", "--fork-strategy", "--exclude-newer"}
    | {"--exclude-newer-package", "--no-binary-package", "--no-build-package", "--reinstall-package"}
    | {"--refresh-package", "--upgrade-package", "--link-mode", "--config-setting", "--config-settings-package"}
    | {"--no-build-isolation-package", "--python-platform", "--no-editable-package", "--upgrade-group"}
    | {"--prerelease-package", "--no-sources-package"}
)
UV_SHORT_FLAGS = "qvnUsmhV"  # -q, -v, -n, -U, -s, -m, -h, -V; bundled as in -qq
UV_SHORT_VALUES = "pifPCw"  # -p, -i, -f, -P, -C, -w: the rest of the word, or the next word, is the value


def _uv_option(words: Sequence[str], i: int) -> int | None:
    """The index past the option at words[i] and its value; None when the hook doesn't know it"""
    word = words[i]
    name, eq, _ = word.partition("=")
    if word.startswith("--"):
        if eq:
            return i + 1 if name in UV_VALUE_OPTIONS else None
        if word in UV_FLAGS:
            return i + 1
        return i + 2 if word in UV_VALUE_OPTIONS else None
    letters = word[1:]
    for k, ch in enumerate(letters):
        if ch in UV_SHORT_VALUES:
            return i + 1 if letters[k + 1 :] else i + 2
        if ch not in UV_SHORT_FLAGS:
            return None
    return i + 1


def _is_option(word: str) -> bool:
    return word.startswith("-") and word != "-"


@dataclass(frozen=True)
class UvRun:
    """What a `uv run` starts: its program, None when it names none (uv run --help); or the
    first option the hook doesn't know"""

    program: str | None
    unknown: str | None
    at: int | None = None  # the program's index in the command's words


def uv_run(cmd: Simple) -> UvRun | None:
    """The `uv run` cmd is, with uv's options before the program skipped; None for any other
    uv command (uv sync, uv lock, uv pip) or another program"""
    if cmd.program != "uv":
        return None
    words = cmd.words
    unknown: str | None = None
    i = 1
    while i < len(words) and _is_option(words[i]):
        after = _uv_option(words, i)
        unknown = unknown or (words[i] if after is None else None)
        i = i + 1 if after is None else after
    if unknown is not None:  # its value may be the word read as the subcommand: refused wherever run follows
        return UvRun(None, unknown) if "run" in words[i:] else None
    if i >= len(words) or words[i] != "run":
        return None
    i += 1
    while i < len(words) and _is_option(words[i]):
        if words[i] == "--":
            i += 1
            break
        after = _uv_option(words, i)
        if after is None:
            return UvRun(None, words[i])
        i = after
    return UvRun(words[i], None, i) if i < len(words) else UvRun(None, None)


# A call to test_proof.py starts the command after its `--` (spec 076), so a gate session judges
# that command as a call of its own (S-076-11)
TEST_PROOF = "test_proof.py"
SHIPMILL_PROOF = ("script", "test-proof")  # test_proof.py as a command of the CLI (spec 148)
PYTHONS = frozenset({"python", "python3"})
PYTHON_CODE_OPTIONS = "cm"  # -c and -m: no script; the rest is the program's arguments
PYTHON_SHORT_VALUES = "XW"  # -X and -W: the rest of the word, or the next word, is the value
PYTHON_LONG_VALUES = frozenset({"--check-hash-based-pycs"})


def _python_option(words: Sequence[str], i: int) -> int | None:
    """The index past python's option at words[i] and its value, short options bundled as in
    -IX dev; None for -c or -m"""
    word = words[i]
    if word.startswith("--"):
        return i + 2 if word in PYTHON_LONG_VALUES else i + 1
    letters = word[1:]
    for k, ch in enumerate(letters):
        if ch in PYTHON_CODE_OPTIONS:
            return None
        if ch in PYTHON_SHORT_VALUES:
            return i + 1 if letters[k + 1 :] else i + 2
    return i + 1


def _python_script(words: Sequence[str], at: int) -> int | None:
    """The index of the script `python ... <script>` at words[at] runs, past python's options and
    a `--`; None for -c, -m, or no script"""
    i = at + 1
    while i < len(words) and _is_option(words[i]):
        if words[i] == "--":
            i += 1
            break
        after = _python_option(words, i)
        if after is None:
            return None
        i = after
    return i if i < len(words) else None


def _proof_words(cmd: Simple) -> list[str] | None:
    """The words after a test_proof.py call's first `--`, as the call wrote them: run directly,
    through python or python3, through uv run either way, or as `shipmill script test-proof`. None
    for any other command, and for a call with no `--`, which test_proof.py refuses running nothing"""
    words = cmd.words
    after = shipmill_call(cmd, SHIPMILL_PROOF)  # spec 148: shipmill, uvx or uv run with any shipmill spec
    if after is not None:
        rest = words[after:]
        return list(rest[rest.index("--") + 1 :]) if "--" in rest else None
    at: int | None = 0
    found = uv_run(cmd)
    if found is not None:
        at = found.at
    if at is None:
        return None
    if os.path.basename(words[at]) in PYTHONS:
        at = _python_script(words, at)
    if at is None or os.path.basename(words[at]) != TEST_PROOF or "--" not in words[at + 1 :]:
        return None
    rest = words[at + 1 :]
    return list(rest[rest.index("--") + 1 :])


def proof_command(cmd: Simple) -> Simple | None:
    """The command a call to test_proof.py runs, the words after its first `--`, read as a call of
    its own; None for any other command and for a call with no `--` (_proof_words)"""
    words = _proof_words(cmd)
    return None if words is None else _simple(words, cmd.cwd)


# The programs a headless gate session's allowlist runs as a Bash call of their own: the
# Bash(<program> *) rules of HEADLESS_TOOLS in src/shipmill/domain/gate/session_launch.py, which the hook can't import;
# a test keeps the two equal (#1406). Matched against the word as written, as the allowlist
# matches it, so /bin/sh, ./git, env, and NAME=value are none of them
HEADLESS_PROGRAMS = frozenset({"gh", "git", "uv", "uvx"})

UV_RUN_INSTEAD = (
    "run the program itself when the allowlist has it; otherwise stop, as for any denied tool call:"
    " the needs-decision protocol asks the maintainer, who may add the program to [hooks] uv_run in"
    f" {CONFIG} through a pull request"
)
PROOF_INSTEAD = (
    "give test_proof.py a command after -- that the allowlist runs as a call of its own (gh, git, uv,"
    " or uvx; such as uv run pytest); otherwise stop, as for any denied tool call: the needs-decision"
    " protocol asks the maintainer, who may add the program to [hooks] uv_run in"
    f" {CONFIG} through a pull request, so -- uv run <program> passes"
)


def _uv_run_check(cmd: Simple, config: Config, ctx: Context) -> str | None:
    """D-82: in a gate session, a uv run of anything but python, pytest, ruff, mypy, a [hooks]
    uv_run program, a path to a .py file, or the checkout's [project.scripts] entry; a NAME=value
    word where the program goes is refused too. pyproject.toml is read only when the program is
    none of the others. A call to test_proof.py is refused when the command after its `--` is,
    or when its program, as written, is none the headless allowlist runs (S-076-11, #1406)"""
    inner = proof_command(cmd)
    if inner is not None:
        words = _proof_words(cmd)
        if not words or words[0] not in HEADLESS_PROGRAMS:
            return PROOF_INSTEAD
        refused = _uv_run_check(inner, config, ctx)
        if refused is not None:
            return refused
    found = uv_run(cmd)
    if found is None:
        return None
    program = found.program
    if found.unknown is not None or program is None:
        return None if found.unknown is None else UV_RUN_INSTEAD
    if ASSIGNMENT.match(program):
        return UV_RUN_INSTEAD
    if program in UV_RUN_PROGRAMS or program in config.uv_run or program.endswith(".py"):
        return None
    root = repo_root(cmd.cwd)
    if "/" in program or root is None:
        return UV_RUN_INSTEAD
    scripts = ctx.configs.scripts(root)
    if isinstance(scripts, Broken):
        return f"fix {PYPROJECT} ({scripts.message}), then run: {cmd.text()}"
    return None if program in scripts else UV_RUN_INSTEAD


# In order: a refusal names the first rule that refuses, and its Instead line takes every rule's fix
RULES = (
    # first: its fix is another agent, not another command, so no later rule's fix applies
    Rule(
        "gate-checkout",
        "a subagent writes with git only in its own worktree, never in the gate session's own checkout",
        "D-155",
        is_checkout_write,
        _gate_checkout_check,
        gate=True,
    ),
    # second, for the session's own call: its fix is a worktree of its own, not another command
    Rule(
        "gate-checkout",
        "a gate session never puts its own checkout on a branch or commits in it; it works in a worktree of its own",
        "D-264",
        is_own_checkout_branching,
        _gate_own_checkout_check,
        gate=True,
    ),
    Rule(
        "rebase-merge",
        "land with a squash, or a merge commit for a stack's base; never rebase-merge",
        "D-96",
        _merge_guards("rebase"),
        _rebase_check,
    ),
    # after rebase-merge, whose fix under "merge" is --merge, which this rule then passes
    Rule(
        "merge-method",
        "merge-method",
        '[agents] merge = "merge", D-96',
        _merge_guards("squash"),
        _method_check,
    ),
    # force-push before default-branch-push: a force push to main names force-push, which has
    # no switch (S-026-6, the maintainer's answer on #470)
    Rule(
        "force-push",
        f"force-push only with a lease pinned to a commit, --force-with-lease=<ref>:{SHA}, where {SHA}"
        " is the remote branch's commit you last fetched (git rev-parse origin/<ref>)",
        "D-36",
        is_push,
        _force_check,
    ),
    Rule(
        "default-branch-push",
        "work lands on the default branch through a pull request; push a work branch and open one",
        "D-36",
        is_push,
        _default_check,
    ),
    Rule(
        "app-writes",
        "with [agents] app_id set and the App available here (its key on this host, or SHIPMILL_APP_KEY),"
        " every GitHub write goes as the App through shipmill gh, never plain gh or an inline GH_TOKEN",
        "D-14",
        _app_guards,
        _app_check,
    ),
    # spec 118, on exactly where app-writes is: an input with no session id first, whose Rule
    # line says so (S-118-3); then the session's own id, which the Instead line names
    Rule("session-trailer", NO_SESSION, "D-132", is_commit, _no_session(is_commit)),
    # before session-trailer, whose fix is text that ends the rules: its Instead line runs the
    # commit with the trailer session-trailer would add (issue 3928)
    Rule(
        "commit-message",
        "in a headless session shipmill gate starts, no line of a git commit's -m message starts with #, which Claude"
        " Code denies with no reason given",
        "D-82",
        is_commit,
        _message_hash_check,
        gate=True,
    ),
    Rule(
        "session-trailer",
        f'with app-writes on, each git commit names its session: --trailer "{TRAILER_KEY}: <id>", the id the'
        " hook input's session_id gives",
        "D-132",
        is_commit,
        _session_check,
    ),
    Rule("review-writer", NO_SESSION, "D-132", is_review_record, _no_session(is_review_record)),
    Rule(
        "review-writer",
        "with app-writes on, shipmill review record names its writer: --writer <id>, the id the hook input's"
        " session_id gives, so pr_gate.py can tell the review from the commits' sessions",
        "D-132",
        is_review_record,
        _writer_check,
    ),
    # D-150: guarded only while a rebase, merge, or cherry-pick stopped, so a --continue with none in
    # progress reads no config
    Rule(
        "session-trailer",
        NO_SESSION,
        "D-150",
        lambda cmd: stopped(cmd) is not None,
        _resolution_no_session,
    ),
    Rule(
        "session-trailer",
        "with app-writes on, a rebase, merge, or cherry-pick stopped on a conflict goes on only once the resolution"
        f' is committed as the session\'s own: --trailer "{TRAILER_KEY}: <id>", so pr_gate.py reads that session as'
        " a writer of the head",
        "D-150",
        lambda cmd: stopped(cmd) is not None,
        _resolution_check,
    ),
    Rule(
        "private-paths",
        "a file matching a [hooks] private glob never leaves the repo",
        "D-36",
        lambda cmd: cmd.program in COPIES,
        _private_check,
    ),
    Rule(
        "uv-run",
        "in a headless session shipmill gate starts, uv run starts only python, pytest, ruff, mypy, a [project.scripts]"
        " entry, a .py file, or a [hooks] uv_run program; never env, sh, another program, or a NAME=value word",
        "D-82",
        lambda cmd: uv_run(cmd) is not None or proof_command(cmd) is not None,
        _uv_run_check,
        gate=True,
    ),
)


@dataclass(frozen=True)
class Refusal:
    rule: str
    command: str
    text: str
    source: str
    instead: str
    details: tuple[str, ...] = ()  # lines after the three, such as the leak check's findings

    def lines(self) -> list[str]:
        def one(line: str) -> str:
            return line.replace("\r", "\\r").replace("\n", "\\n")

        return [
            f"shipmill hook {self.rule}: {one(self.command)[:CUT]}",
            f"Rule: {one(self.text)} ({self.source})",
            f"Instead: {one(self.instead)}",
            *(one(line) for line in self.details),
        ]


# The bare-shipmill rule (#2498, D-160): a command whose program is shipmill, by name or a path
# ending in /shipmill, runs whatever release is on PATH, so it is refused in every repo, with or
# without a config, and outside any repo, with the same words after `uvx shipmill==<version>`,
# the plugin's own. `uvx shipmill==...`, `uvx --from <spec> shipmill` and `uv run shipmill`
# (shipmill's own checkout) name their release and pass. It comes last in the rule order: a
# refusal names the first rule that refuses, and its Instead line takes this rule's fix too
BARE = "bare-shipmill"
BARE_TEXT = (
    "a session runs shipmill at the plugin's version, uvx shipmill==<version>, never a bare shipmill from PATH,"
    " in every repo"
)
BARE_SOURCE = "D-160"


def is_bare(cmd: Simple) -> bool:
    return cmd.program == "shipmill"


def pinned(cmd: Simple, ctx: Context) -> Simple:
    """cmd's words after shipmill, run as `uvx shipmill==<version>`, the plugin's own (spec 031)"""
    return replace(cmd, words=(*shipmill(ctx.plugin), *cmd.words[1:]))


def judge(cmd: Simple, ctx: Context) -> Refusal | None:
    rules = [rule for rule in RULES if rule.guards(cmd) and (not rule.gate or gate_session(ctx.env))]
    bare = is_bare(cmd)
    if not rules and not bare:
        return None
    first: tuple[str, str, str] | None = None  # the first refusing rule's name, Rule line, and source
    instead: Simple | str = cmd
    if rules:
        git = git_call(cmd)
        root = repo_root(git.where if git is not None else cmd.cwd)
        config = None if root is None else ctx.configs.at(root)
        if isinstance(config, Broken):
            fix = f"fix {CONFIG}, then run: {(pinned(cmd, ctx) if bare else cmd).text()}"
            return Refusal("config", cmd.text(), config.message, str(CONFIG), fix)
        for rule in rules:
            if config is None or isinstance(instead, str):  # no config, or no command left to fix
                break
            fixed = rule.check(instead, config, ctx)
            if fixed is not None:
                first = first or (rule.name, rule.text, rule.source)
                instead = fixed
    if isinstance(instead, Simple) and is_bare(instead):
        first = first or (BARE, BARE_TEXT, BARE_SOURCE)
        instead = pinned(instead, ctx)
    if first is None:
        return None
    text = instead if isinstance(instead, str) else instead.text()
    return Refusal(first[0], cmd.text(), first[1], first[2], text)


# --- The leaks rule (spec 081, D-94) ---------------------------------------------------------

LEAKS = "leaks"
LEAKS_TEXT = (
    "a push sends no listed private term to a public repo, and no secret's value or known token format to any repo"
)
LEAKS_SOURCE = "D-94"
LEAKS_TIMEOUT = 45  # seconds `shipmill leaks push` may take; past them the push is refused
LEAKS_FLAGS = ("--all", "--branches", "--tags", "--mirror")  # the push's flags that pick its refs
LEAKS_WARNING = "shipmill leaks: warning:"
# How the check's exit 2 says why (#1542), as the pinned CLI writes it; a test keeps each equal to
# the package's: findings open with the refusal line of shipmill.domain.leaks.refusal for
# `leaks push`, and a source ref that names no commit says
# shipmill.host.push.MISSING_REF. Any other exit 2 is a check that couldn't read the push
LEAKS_FOUND = "shipmill leaks push: refused, nothing was sent ("
LEAKS_MISSING_REF = "doesn't exist in this checkout yet"
LEAKS_ERROR = "shipmill: "  # the CLI's prefix for an error that isn't a finding
LEAKS_LISTED = 10  # the findings printed before `and N more`
LEAKS_WARNED = 5  # the warnings printed before `and N more`


def run_timed(cmd: Sequence[str], cwd: Path, timeout: float) -> subprocess.CompletedProcess[str]:
    """cmd run as `run` runs it, raising subprocess.TimeoutExpired past timeout seconds"""
    return subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True, check=False, timeout=timeout)


def leaks_args(cmd: Simple, call: GitCall) -> list[str]:
    """`shipmill leaks push`'s arguments for a git push: its --all, --branches, --tags, or
    --mirror, then its remote and refspecs; a --delete push's refspecs as `:<ref>`, which send
    no commit; with no remote given, --repo's, as git reads it"""
    positionals, options = _push_positionals(cmd.words, call.sub + 1)
    words = [cmd.words[at] for at in positionals]
    if not words:
        given = cmd.words[call.sub + 1 :]
        for at, word in enumerate(given):  # the last --repo wins, as for every git option
            if word == "--":
                break
            if word == "--repo" and at + 1 < len(given):
                words = [given[at + 1]]
            elif word.startswith("--repo="):
                words = [word.removeprefix("--repo=")]
    if words[1:] and options & {"-d", "--delete"}:
        words = [words[0], *(f":{word.removeprefix('+')}" for word in words[1:])]
    flags = [flag for flag in LEAKS_FLAGS if flag in options]
    return [*flags, "--", *words] if words else flags


def said_of(rows: object, listed: int, prefix: str) -> list[str]:
    """`leaks push`'s rows of findings or warnings, each one's `said` after prefix: at most
    listed, then `and N more`"""
    said = [str(row.get("said")) for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    lines = [f"{prefix}{line}" for line in said[:listed]]
    return [*lines, f"{prefix}and {len(said) - listed} more"] if len(said) > listed else lines


def leaks_said(result: subprocess.CompletedProcess[str]) -> list[str]:
    """What `shipmill leaks push` said, as lines: its stderr's, then its JSON's. `ok` true is a
    check that ran: its findings under LEAKS_FOUND with the fix, or its warnings; `ok` false is
    one that couldn't, each refusal after LEAKS_ERROR (spec 169 section 3). A stdout that isn't
    that object is kept as it is: the exit code alone decides whether the push goes"""
    lines = result.stderr.strip().splitlines()
    try:
        answer = json.loads(result.stdout)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not isinstance(answer.get("ok"), bool):
        return [*lines, *result.stdout.strip().splitlines()]
    if not answer["ok"]:
        refusals = answer.get("refusals")
        for row in refusals if isinstance(refusals, list) else []:
            if isinstance(row, dict):
                lines += f"{LEAKS_ERROR}{row.get('message')}".splitlines()
        return lines
    if answer.get("outcome") == "found":
        lines.append(f"{LEAKS_FOUND}{answer.get('destination')})")
        lines += said_of(answer.get("findings"), LEAKS_LISTED, "  ")
        lines += str(answer.get("fix")).splitlines()
    return [*lines, *said_of(answer.get("warnings"), LEAKS_WARNED, f"{LEAKS_WARNING} ")]


def leaks_refusal(cmd: Simple, ctx: Context, stderr: TextIO) -> Refusal | None:
    """S-081-11: a git push in a repo with [agents] runs `uvx shipmill==<pinned> leaks push`
    with the push's remote and refspecs, and is refused with the command's findings when it
    exits 2, and when it can't start, exits otherwise, or doesn't finish in 45 seconds: no
    push goes unchecked. No other command starts it. A push that goes on passes on its
    high-entropy warnings. Only a refusal with findings says to rewrite commits (#1542)"""
    call = git_call(cmd)
    if call is None or cmd.words[call.sub] != "push":
        return None
    root = repo_root(call.where)
    config = None if root is None else ctx.configs.at(root)
    if config is None or isinstance(config, Broken):  # a broken config: judge refused the push already
        return None
    argv = (*shipmill(ctx.plugin), "leaks", "push", "--repo", str(call.where), *leaks_args(cmd, call))
    shown = shlex.join(argv)
    try:
        timed = ctx.timed
        result = ctx.runner(argv, call.where) if timed is None else timed(argv, call.where, LEAKS_TIMEOUT)
    except subprocess.TimeoutExpired:
        why = f"`{shown}` didn't finish in {LEAKS_TIMEOUT} s"
        details: tuple[str, ...] = ()
    except OSError as exc:
        why = f"`{shown}` didn't start: {exc}"
        details = ()
    else:
        said = leaks_said(result)
        if result.returncode == 0:
            stderr.write("".join(f"{line}\n" for line in said if line.startswith(LEAKS_WARNING)))
            return None
        if result.returncode == 2:
            return Refusal(LEAKS, cmd.text(), LEAKS_TEXT, LEAKS_SOURCE, leaks_instead(said, shown, cmd), tuple(said))
        why = f"`{shown}` exited {result.returncode}"
        details = tuple(said)
    instead = f"the leak check couldn't run ({why}); fix what stops it, then run: {cmd.text()}"
    return Refusal(LEAKS, cmd.text(), LEAKS_TEXT, LEAKS_SOURCE, instead, details)


def leaks_instead(said: Sequence[str], shown: str, cmd: Simple) -> str:
    """The Instead line of a push `leaks push` refused with exit 2 (#1542): the rewrite advice
    only for findings; for a source ref that doesn't exist yet, to run the push as its own
    command once it does; for any other exit 2, that the check couldn't read the push and why"""
    if any(line.startswith(LEAKS_FOUND) for line in said):
        return (
            "rewrite the unpushed commits without what the check names below (amend or rebase them,"
            f" never a pushed one), then run: {cmd.text()}"
        )
    if any(LEAKS_MISSING_REF in line for line in said):
        return (
            "a ref the push sends doesn't exist yet when this hook runs (the hook checks the whole"
            " command before any part of it runs, so a ref an earlier part creates isn't there);"
            f" run the commands before the push on their own first, then run: {cmd.text()}"
        )
    errors = [line.removeprefix(LEAKS_ERROR) for line in said if line.startswith(LEAKS_ERROR)]
    why = errors[0] if errors else f"`{shown}` exited 2"
    return f"the leak check couldn't read the push ({why}); fix what stops it, then run: {cmd.text()}"


# --- The SessionStart notice (#2498) ---------------------------------------------------------

START_TIMEOUT = 0.9  # seconds `shipmill --version` may take; past them the notice says nothing
PATH_VERSION = re.compile(r"^shipmill (\S+)$")  # what `shipmill --version` prints (S-031-25)
# what the notice says nothing on: no start, a timeout, and a ValueError (PluginError, bad UTF-8)
START_FAILURES = (OSError, subprocess.SubprocessError, ValueError)


def version_said(program: str, timeout: float) -> tuple[int, str]:
    """`program --version`'s exit code and stdout, run in its own process group, which is killed
    whole past timeout seconds (subprocess.TimeoutExpired), so a wrapper script's children
    holding its stdout can't keep a session start waiting"""
    with subprocess.Popen(
        [program, "--version"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        cwd=tempfile.gettempdir(),
        start_new_session=True,
    ) as proc:
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            raise
    return proc.returncode, out


def start(stdout: TextIO, plugin: Path, env: Mapping[str, str]) -> int:
    """A session start on a host whose PATH holds a shipmill of another version than the
    plugin's prints both and the command to run instead; with no shipmill on PATH, the same
    version, or anything it can't read (no plugin version, a shipmill that fails, prints
    something else, or takes over START_TIMEOUT), it says nothing. It installs nothing, reads
    no network, starts one process at most, and always exits 0, so a start never waits on it"""
    found = shutil.which("shipmill", path=env.get("PATH", ""))
    if found is None:
        return 0
    try:
        version = shipmill(plugin)[1].removeprefix("shipmill==")
        code, out = version_said(found, START_TIMEOUT)
    except START_FAILURES:  # a tuple name, so the hook stays Python 3.11 under ruff's 3.14 formatter
        return 0
    said = PATH_VERSION.match(out.strip())
    if code != 0 or said is None or said.group(1) == version:
        return 0
    stdout.write(
        f"shipmill: the shipmill on PATH ({found}) is {said.group(1)}, while this session's plugin pins"
        f" {version}; in this session run the CLI as `uvx shipmill=={version} <command>`, never a bare shipmill"
        " (the delivery hook refuses one)\n"
    )
    return 0


# --- The modes -------------------------------------------------------------------------------


def pre(hook: HookInput, stderr: TextIO, ctx: Context) -> int:
    if hook.tool != "Bash":
        return 0
    command = hook.text("command")
    try:
        found = commands(command, hook.cwd)
    except ValueError:  # shlex can't split it: allowed (D-16)
        return 0
    for cmd in found:
        refusal = judge(cmd, ctx)
        if refusal is None:  # spec 081: a push the other rules allow is checked for leaks
            refusal = leaks_refusal(cmd, ctx, stderr)
        if refusal is not None:
            stderr.write("".join(f"{line}\n" for line in refusal.lines()))
            return 2
    return 0


DIRECTION = "docs/product.md"
DIRECTION_DIR = "docs/product/"
RUBRIC = "REVIEW.md"


def check_for(path: Path) -> tuple[Path, str] | None:
    """The repo root and the check (product or review) an edit of path calls for; no subprocess"""
    root = repo_root(path.parent)
    if root is None:
        return None
    rel = path.relative_to(root).as_posix()
    if rel == DIRECTION or rel.startswith(DIRECTION_DIR):
        return root, "product"
    if path.name == RUBRIC:
        return root, "review"
    return None


def problems_of(printed: str) -> list[str]:
    """The problems the JSON a check prints names; none when it is a refusal (`ok` false), a crash's,
    or no answer of a check at all"""
    try:
        answer = json.loads(printed)
    except ValueError:
        return []
    if not isinstance(answer, dict) or answer.get("ok") is not True:
        return []
    problems = answer.get("problems")
    return [str(problem) for problem in problems] if isinstance(problems, list) else []


def post(hook: HookInput, stderr: TextIO, ctx: Context) -> int:
    """After an Edit, Write, or MultiEdit of the direction or a REVIEW.md in a repo with
    [agents]: its check exiting 1 with problems gives exit 2 with a line for each, so the model
    fixes them (S-175-3); a check that refused, crashed, or can't start gives exit 1, a
    non-blocking error"""
    if hook.tool not in EDITS:
        return 0
    path = Path(os.path.normpath(os.path.join(hook.cwd, hook.text("file_path"))))
    found = check_for(path)
    if found is None:
        return 0
    root, check = found
    config = ctx.configs.at(root)
    if config is None:
        return 0
    if isinstance(config, Broken):
        stderr.write(f"shipmill hook: {check} check didn't run: {config.message} ({CONFIG})\n")
        return 1
    # S-071-13: the direction's check reads only this checkout, never the product home's over the network
    local = ("--local",) if check == "product" else ()
    command = (*shipmill(ctx.plugin), check, "check", *local, "--repo", str(root))
    try:
        result = ctx.runner(command, root)
    except OSError as exc:
        stderr.write(f"shipmill hook: {shlex.join(command)} didn't start: {exc}\n")
        return 1
    if result.returncode == 0:
        return 0
    # uvx that can't fetch shipmill (offline) and a crash exit 1 too, the crash with its refusal's
    # JSON on stdout, so only an answer that names problems is a finding
    problems = problems_of(result.stdout) if result.returncode == 1 else []
    if problems:
        stderr.write("".join(f"{problem}\n" for problem in problems))
        return 2
    output = f"{result.stdout}{result.stderr}"
    stderr.write(output if not output or output.endswith("\n") else f"{output}\n")
    stderr.write(f"shipmill hook: {shlex.join(command)} exited {result.returncode}\n")
    return 1


# --- The Stop hook (spec 062) ----------------------------------------------------------------

MAINTAINER = "SHIPMILL_MAINTAINER"  # the login the headless paragraph names, set by the gate
SESSION_ID = re.compile(r"[A-Za-z0-9-]+")
LOGIN = re.compile(r"[A-Za-z0-9-]+")
# A line that starts, past this markup, with one of ADDRESSES addresses the maintainer
ADDRESSES = (
    "For you",
    "For the maintainer",
    "For @",
    "Decision needed",
    "Needs your decision",
    "Action needed",
    "Your turn",
)
LINE_MARKUP = re.compile(r"^(?:[\s#>*_-]|\d+\.)*")
NEEDS_DECISION = "needs-decision"
RECORD = "shipmill-stop-{}"  # the refusal record, in the system's temporary directory
STOP_REFUSAL = Refusal(
    "request-on-github",
    "your final message asks @{login} for something, and this session filed no issue and labelled nothing"
    " needs-decision",
    "a headless session's request to the maintainer is on GitHub before it ends",
    "needs-decision.md, Gate sessions",
    "post each request as a needs-decision question on its item, or file an issue for one with no item;"
    " if each is already on GitHub, end with a line naming it as owner/repo#N. You can end after this.",
)


class Unreadable(ValueError):
    """What the Stop hook can't read: exit 1, and the session ends unchecked"""


@dataclass(frozen=True)
class StopInput:
    session_id: object
    transcript_path: object
    cwd: Path
    active: bool  # stop_hook_active: the session already continues after a refusal
    last_message: str | None  # last_assistant_message, when the input carries it as a string


def parse_stop(data: Mapping[str, object]) -> StopInput:
    cwd = data.get("cwd")
    if cwd is not None and (not isinstance(cwd, str) or not os.path.isabs(cwd)):
        raise BadInput("the input's cwd is not an absolute path")
    active = data.get("stop_hook_active", False)
    if not isinstance(active, bool):
        raise BadInput("the input's stop_hook_active is not true or false")
    last = data.get("last_assistant_message")
    return StopInput(
        data.get("session_id"),
        data.get("transcript_path"),
        Path(cwd) if cwd else Path.cwd(),
        active,
        last if isinstance(last, str) else None,
    )


def addresses(text: str, login: str) -> bool:
    """The final text names @<login>, in any case and not followed by another login character,
    or starts a line, past the listed markup, with one of ADDRESSES as whole words: an email
    address such as dev@<login>.io names no login, and a line starting For your starts no phrase"""
    if re.search(rf"(?<![A-Za-z0-9_.+-])@{re.escape(login)}(?![A-Za-z0-9-])", text, re.IGNORECASE):
        return True
    phrases = [phrase.casefold() for phrase in ADDRESSES]

    def starts(line: str, phrase: str) -> bool:
        rest = line[len(phrase) :]
        return line.startswith(phrase) and (phrase.endswith("@") or not rest[:1].isalnum())

    lines = [LINE_MARKUP.sub("", line).casefold() for line in text.splitlines()]
    return any(starts(line, phrase) for line in lines for phrase in phrases)


def read_transcript(path: object) -> list[Mapping[str, object]]:
    """The transcript's entries; Unreadable when it is missing or a line isn't a JSON object"""
    if not isinstance(path, str) or not path:
        raise Unreadable("the input has no transcript_path")
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unreadable(f"the transcript can't be read: {exc}") from None
    entries: list[Mapping[str, object]] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as exc:
            raise Unreadable(f"the transcript's line {number} is not JSON: {exc}") from None
        if not isinstance(entry, dict):
            raise Unreadable(f"the transcript's line {number} is not a JSON object")
        entries.append(entry)
    return entries


def _blocks(entry: Mapping[str, object], role: str) -> list[Mapping[str, object]]:
    """The content blocks of a main-session entry of role; none for a subagent's (sidechain)"""
    message = entry.get("message")
    if entry.get("type") != role or entry.get("isSidechain") is True or not isinstance(message, dict):
        return []
    content = message.get("content")
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def final_text(entries: Sequence[Mapping[str, object]]) -> str:
    """The text blocks of the last assistant entry; Claude Code writes one entry per block, so
    the entries before it that share its message id are the same message"""
    found = [entry for entry in entries if _blocks(entry, "assistant")]
    if not found:
        raise Unreadable("the transcript has no assistant entry")
    last = found[-1]
    message = last.get("message")
    last_id = message.get("id") if isinstance(message, dict) else None
    same: list[Mapping[str, object]] = [last]
    if last_id is not None:
        for entry in reversed(found[:-1]):
            other = entry.get("message")
            if not isinstance(other, dict) or other.get("id") != last_id:
                break
            same.insert(0, entry)
    texts: list[str] = []
    for entry in same:
        for block in _blocks(entry, "assistant"):
            value = block.get("text")
            if block.get("type") == "text" and isinstance(value, str):
                texts.append(value)
    text = "\n".join(texts)
    if not text.strip():
        raise Unreadable("the transcript's last assistant entry holds no text")
    return text


def _labels(args: Sequence[str]) -> list[str]:
    """The labels each --add-label of gh's arguments names, a comma-separated list split"""
    found: list[str] = []
    for i, word in enumerate(args):
        if word == "--add-label" and i + 1 < len(args):
            found += args[i + 1].split(",")
        elif word.startswith("--add-label="):
            found += word.partition("=")[2].split(",")
    return [label.strip() for label in found]


def is_request(command: str, cwd: Path) -> bool:
    """A gh write, plain or through shipmill gh, that puts a request on GitHub: an issue created,
    or an issue or pull request labelled needs-decision"""
    try:
        found = commands(command, cwd)
    except ValueError:  # shlex can't split it: no request the hook can read
        return False
    for cmd in found:
        call = gh_call(cmd)
        if call is None:
            continue
        args = call.args(cmd)
        group, sub = gh_command(args)
        if (group, sub) in (("issue", "create"), ("issue", "new")):  # new is gh's alias of create
            return True
        if (group, sub) in (("issue", "edit"), ("pr", "edit")) and NEEDS_DECISION in _labels(args):
            return True
    return False


def requested(entries: Sequence[Mapping[str, object]], cwd: Path) -> bool:
    """The session's transcript holds a request on GitHub whose tool result isn't an error"""
    calls: dict[str, str] = {}  # a Bash tool_use's id: its command
    succeeded: set[str] = set()
    for entry in entries:
        for block in _blocks(entry, "assistant"):
            tool_input = block.get("input")
            if block.get("type") != "tool_use" or block.get("name") != "Bash" or not isinstance(tool_input, dict):
                continue
            command = tool_input.get("command")
            if isinstance(command, str):
                calls[str(block.get("id"))] = command
        for block in _blocks(entry, "user"):
            if block.get("type") == "tool_result" and block.get("is_error") is not True:
                succeeded.add(str(block.get("tool_use_id")))
    return any(is_request(command, cwd) for use, command in calls.items() if use in succeeded)


def record(folder: Path, session_id: str) -> bool:
    """Create the refusal record exclusively; False when it exists or can't be created"""
    try:
        fd = os.open(folder / RECORD.format(session_id), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError:
        return False
    os.close(fd)
    return True


def stop(data: Mapping[str, object], stderr: TextIO, ctx: Context, temp: Path) -> int:
    """Spec 062: in a headless gate session of a repo with [agents], refuse once a stop whose
    final text addresses the maintainer while the session put no request on GitHub"""
    if data["hook_event_name"] != "Stop" or not gate_session(ctx.env):
        return 0
    hook = parse_stop(data)
    root = repo_root(hook.cwd)
    config = None if root is None else ctx.configs.at(root)
    if config is None or hook.active:
        return 0
    if isinstance(config, Broken):
        raise Unreadable(f"{config.message} ({CONFIG})")
    session = hook.session_id
    if not isinstance(session, str) or not SESSION_ID.fullmatch(session):
        raise Unreadable("the input's session_id is not letters, digits, and dashes")
    login = ctx.env.get(MAINTAINER, "")
    if not LOGIN.fullmatch(login):
        raise Unreadable(f"{MAINTAINER} is not set to a GitHub login")
    entries: list[Mapping[str, object]] | None = None
    text = hook.last_message
    if text is None:
        entries = read_transcript(hook.transcript_path)
        text = final_text(entries)
    if not addresses(text, login):
        return 0
    if entries is None:
        entries = read_transcript(hook.transcript_path)
    if requested(entries, hook.cwd) or not record(temp, session):
        return 0
    refusal = replace(STOP_REFUSAL, command=STOP_REFUSAL.command.format(login=login))
    stderr.write("".join(f"{line}\n" for line in refusal.lines()))
    return 2


def stop_input(text: str) -> Mapping[str, object]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BadInput(f"stdin is not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise BadInput("stdin is not a JSON object")
    if not isinstance(data.get("hook_event_name"), str):
        raise BadInput("the input has no hook_event_name string")
    return data


def main(
    argv: Sequence[str],
    stdin: TextIO,
    stderr: TextIO,
    runner: Runner = run,
    read_config: ReadConfig = read_text,
    plugin: Path = PLUGIN_JSON,
    env: Mapping[str, str] | None = None,
    temp: Path | None = None,
    timed: TimedRunner | None = None,
    stdout: TextIO | None = None,
) -> int:
    """env is the hook's own environment, os.environ unless a test passes one (spec 033); temp
    is where the Stop hook keeps its refusal records, the system's temporary directory unless a
    test passes one (spec 062); timed runs the leak check with its timeout (spec 081), run_timed
    unless a test passes one, or runner when a test passes only that, so it sees every process;
    stdout is where the SessionStart notice goes, sys.stdout unless a test passes one (#2498)"""
    if timed is None and runner is run:
        timed = run_timed
    if len(argv) != 1 or argv[0] not in (*EVENTS, "stop", "start"):
        stderr.write(
            "usage: delivery.py pre|post|stop|start, with Claude Code's hook input on stdin (specs 026, 062)\n"
        )
        return 1
    if argv[0] == "start":  # the input isn't read: the notice is the host's, whatever the session
        environ = os.environ if env is None else env
        return start(sys.stdout if stdout is None else stdout, plugin, environ)
    if argv[0] == "stop":  # exits 0, 1, or its own refusal's 2; never 2 for what it can't read
        try:
            ctx = Context(runner, Configs(read_config), plugin, os.environ if env is None else env)
            return stop(stop_input(stdin.read()), stderr, ctx, Path(tempfile.gettempdir()) if temp is None else temp)
        except (BadInput, Unreadable) as exc:
            one = str(exc).replace("\r", "\\r").replace("\n", "\\n")
            stderr.write(f"shipmill hook: {one}; this session ends unchecked\n")
            return 1
    try:
        hook = parse_input(stdin.read())
        if hook.event != EVENTS[argv[0]]:
            raise BadInput(f"`{argv[0]}` reads a {EVENTS[argv[0]]} input, got {hook.event}")
        environ = os.environ if env is None else env
        ctx = Context(runner, Configs(read_config), plugin, environ, timed, hook.session_id, hook.agent_id)
        if argv[0] == "post":
            return post(hook, stderr, ctx)
        return pre(hook, stderr, ctx)
    except BadInput as exc:
        stderr.write(f"shipmill hook: {exc}\n")
        return 1
    except PluginError as exc:  # read only when the CLI runs or a refusal names it (spec 031)
        stderr.write(f"shipmill hook: {exc}\n")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8"), sys.stderr))
