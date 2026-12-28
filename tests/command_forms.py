"""Spec 132: every command form a skill prescribes to a headless gate session passes the gate's
allowlist and the delivery hook.

A form is a line of a `bash` or `sh` fenced block, or a code span whose first word is gh, git,
uv, uvx, or shipmill, in a Markdown file under skills/ (but skills/shipmill-setup/, which a
person runs). Each form, made runnable (placeholders become `x`, a `...` word is dropped, a
bare shipmill runs as `uvx shipmill==<version>`), goes through steps 1 and 2 of spec 064's check
(src/shipmill/host/verify.py) and is never run:

1. Each part matches an allow rule of HEADLESS_TOOLS, the baseline every headless gate has
2. The repository's own delivery hook, hooks/hooks.json run through a shell, lets each part run
   with SHIPMILL_GATE=1 (D-82), in a temporary git checkout whose config sets [agents] app_id,
   with SHIPMILL_APP_KEY set (D-14), so a form passes under the strictest gate. A refusal by the
   hook's leaks rule (spec 081, D-94) passes: it judges the commits a push sends, and a form
   names none

skills/command-forms.toml lists the forms exempt from the check, each with its file and reason.
"""

import json
import os
import re
import subprocess
import tempfile
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.command_rules import Allowlist, Hook, every_part, rules, substitutions
from shipmill.domain.gate.session_launch import HEADLESS_DENIED, HEADLESS_TOOLS
from shipmill.domain.items.origin import GATE_ENV as GATE_SESSION
from shipmill.host.hook_test import HookRun, run_hook
from shipmill.host.verify import DeliveryHook

SKILLS = Path("skills")
EXEMPT = SKILLS / "command-forms.toml"
PERSON_RUN = SKILLS / "shipmill-setup"  # the setup skill, which a person runs, not a gate session
PROGRAMS = frozenset({"gh", "git", "uv", "uvx", "shipmill"})  # a code span starting with one is a form
SHELLS = frozenset({"bash", "sh"})  # a fenced block with this info word holds forms
PLACEHOLDER = "x"  # what each <...> and {...} placeholder becomes
# The hook input's session_id: the word a `<session id>` or `<id>` placeholder became, so a commit's
# Shipmill-Session trailer and a review record's --writer name the session judging them (spec 118)
SESSION = PLACEHOLDER
APP_KEY = "SHIPMILL_APP_KEY"  # set, the hook reads the App as available (spec 033)
LEAKS = "leaks"  # the delivery hook's leaks rule (spec 081), whose refusal alone passes
# The temporary checkout's config: [agents] with app_id, under which the hook applies its App rules
CONFIG = '[agents]\nprompt = "/t"\napp_id = 1\n'
EXEMPT_KEYS = ("file", "form", "reason")
PINNED = "uvx shipmill==<version>"  # how an exempt entry may write the pin a release rewrites

_PIN = re.compile(r"uvx shipmill==\S+")
_FENCE = re.compile(r"^\s*(?P<fence>`{3,}|~{3,})\s*(?P<info>[^\s`]*)")
_CLOSE = re.compile(r"^\s*(?P<fence>`{3,}|~{3,})\s*$")
_PLACEHOLDERS = re.compile(r"<[^\s<>][^<>]*>|\{[^{}]*\}")
_ELLIPSIS = re.compile(r"\s*(?<!\S)\.\.\.(?!\S)")


@dataclass(frozen=True, slots=True)
class Form:
    """A command form as a skill writes it, with its file (relative to the repo) and line"""

    file: str
    line: int
    text: str

    def runnable(self, version: str) -> str:
        """The form as the check judges it: each <...> and {...} placeholder the word x, each
        `...` word dropped, and a bare shipmill as `uvx shipmill==<version>` (S-132-2)"""
        text = _ELLIPSIS.sub("", _PLACEHOLDERS.sub(PLACEHOLDER, self.text)).strip()
        program, _, rest = text.partition(" ")
        if program == "shipmill":
            return f"uvx shipmill=={version} {rest}".rstrip()
        return text


@dataclass(frozen=True, slots=True)
class Failure:
    """A form the check refuses, or an exempt entry it can't take: its file, the form's line
    (None for an entry), the form as written, and why"""

    file: str
    line: int | None
    form: str
    detail: str

    def __str__(self) -> str:
        where = self.file if self.line is None else f"{self.file}:{self.line}"
        return f"{where}: `{self.form}`: {self.detail}"


@dataclass(frozen=True, slots=True)
class Exempt:
    """An entry of skills/command-forms.toml: a form its file writes that the check skips"""

    file: str
    form: str
    reason: str


# --- The prescribed forms (S-132-1) --------------------------------------------------------------


def _shell_lines(lines: Sequence[tuple[int, str]], file: str) -> list[Form]:
    """The forms of a bash or sh block's lines: past a leading `$ `, blank and # lines skipped, a
    line ending in a backslash joined with the next; a # line ending in one continues nothing, as
    in the shell"""
    found: list[Form] = []
    held: tuple[int, str] | None = None
    for number, raw in lines:
        line = raw.strip()
        if held is not None:
            number, line = held[0], f"{held[1]} {line}".strip()
            held = None
        elif line.startswith("$ "):
            line = line[2:].strip()
        if line.startswith("#"):
            continue
        if line.endswith("\\"):
            held = (number, line[:-1].rstrip())
            continue
        if line and not line.startswith("#"):
            found.append(Form(file, number, line))
    if held is not None and held[1]:
        found.append(Form(file, held[0], held[1]))
    return found


def _run_at(text: str, i: int, char: str) -> int:
    """The length of the run of char starting at i"""
    end = i
    while end < len(text) and text[end] == char:
        end += 1
    return end - i


def _spans(text: str) -> Iterator[tuple[int, str]]:
    """Each code span of a paragraph, as CommonMark reads it: its offset and its content, line
    endings as spaces and one space stripped from each end when both ends have one"""
    i = 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] == "`":
            i += 2
            continue
        if text[i] != "`":
            i += 1
            continue
        n = _run_at(text, i, "`")
        j = i + n
        close = None
        while j < len(text):
            if text[j] == "`":
                m = _run_at(text, j, "`")
                if m == n:
                    close = j
                    break
                j += m
            else:
                j += 1
        if close is None:  # no closing run: the backticks are literal
            i += n
            continue
        body = text[i + n : close].replace("\n", " ")
        if len(body) > 2 and body.startswith(" ") and body.endswith(" ") and body.strip():
            body = body[1:-1]
        yield i, body
        i = close + n


def _span_forms(block: Sequence[tuple[int, str]], file: str) -> list[Form]:
    """The forms of a paragraph's code spans: a first word in PROGRAMS and one more word at least"""
    text = "\n".join(line for _, line in block)
    found: list[Form] = []
    for at, body in _spans(text):
        words = body.split()
        if len(words) >= 2 and words[0] in PROGRAMS:
            found.append(Form(file, block[text.count("\n", 0, at)][0], " ".join(body.split())))
    return found


def read(text: str, file: str) -> list[Form]:
    """The forms a Markdown file's text prescribes, in the order it writes them"""
    found: list[Form] = []
    fence: tuple[str, int] | None = None  # the open fence's character and length
    shell: list[tuple[int, str]] | None = None  # an open bash or sh block's lines
    block: list[tuple[int, str]] = []  # the paragraph read so far

    def flush() -> None:
        if block:
            found.extend(_span_forms(block, file))
            block.clear()

    for number, line in enumerate(text.splitlines(), start=1):
        opened = _FENCE.match(line)
        if fence is not None:
            closing = _CLOSE.match(line)
            if closing is not None and closing["fence"][0] == fence[0] and len(closing["fence"]) >= fence[1]:
                if shell is not None:
                    found.extend(_shell_lines(shell, file))
                fence, shell = None, None
            elif shell is not None:
                shell.append((number, line))
            continue
        if opened is not None and not (opened["fence"][0] == "`" and "`" in line[opened.end() :]):
            flush()
            fence = (opened["fence"][0], len(opened["fence"]))
            shell = [] if opened["info"].lower() in SHELLS else None
            continue
        if line.strip():
            block.append((number, line))
        else:
            flush()
    flush()
    if shell is not None:  # an unclosed fence runs to the end of the file
        found.extend(_shell_lines(shell, file))
    return found


def skill_files(root: Path) -> list[Path]:
    """Each Markdown file under root's skills/ a headless gate session reads, sorted"""
    person = root / PERSON_RUN
    return sorted(p for p in (root / SKILLS).rglob("*.md") if not p.is_relative_to(person))


def forms(root: Path) -> list[Form]:
    """The forms every skill file under root prescribes, each with its file and line"""
    found: list[Form] = []
    for path in skill_files(root):
        found.extend(read(path.read_text(encoding="utf-8"), path.relative_to(root).as_posix()))
    return found


# --- Exempt forms (S-132-6) ----------------------------------------------------------------------


def exemptions(root: Path) -> tuple[list[Exempt], list[Failure]]:
    """skills/command-forms.toml's entries, and a failure for each entry missing a key, holding
    another, or giving a value that isn't a non-empty string; none without the file"""
    path = root / EXEMPT
    if not path.is_file():
        return [], []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ShipmillError(f"{EXEMPT} doesn't parse: {exc}") from None
    if set(data) - {"exempt"}:
        raise ShipmillError(f"{EXEMPT} holds only [[exempt]] tables, not {sorted(set(data) - {'exempt'})[0]}")
    entries = data.get("exempt", [])
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ShipmillError(f"{EXEMPT}: exempt must be an array of tables, [[exempt]]")
    found: list[Exempt] = []
    failures: list[Failure] = []
    for k, entry in enumerate(entries, start=1):
        form = entry.get("form")
        shown = form if isinstance(form, str) else ""
        missing = [key for key in EXEMPT_KEYS if not isinstance(entry.get(key), str) or not entry[key].strip()]
        unknown = sorted(set(entry) - set(EXEMPT_KEYS))
        if missing:
            detail = f"entry {k} has no {missing[0]}: each [[exempt]] names its file, form, and reason"
            failures.append(Failure(EXEMPT.as_posix(), None, shown, detail))
        elif unknown:
            detail = f"entry {k} holds {unknown[0]}: an [[exempt]] holds only file, form, and reason"
            failures.append(Failure(EXEMPT.as_posix(), None, shown, detail))
        else:
            found.append(Exempt(entry["file"], entry["form"], entry["reason"]))
    return found, failures


# --- The check (S-132-3, S-132-4, S-132-5, S-132-8) ----------------------------------------------


def session_runner(argv: list[str], stdin: str, cwd: Path, env: Mapping[str, str], timeout: float) -> HookRun:
    """run_hook with the hook input's session_id set to SESSION, the id the forms' placeholders
    name, and its description naming this check"""
    data = json.loads(stdin)
    data["session_id"] = SESSION
    data["tool_input"]["description"] = "shipmill's check of a skill's command form (spec 132)"
    return run_hook(argv, json.dumps(data), cwd, env, timeout)


@contextmanager
def checkout() -> Iterator[Path]:
    """A temporary git checkout whose .github/shipmill.toml sets [agents] app_id, gone when the
    block ends; never the repository's own"""
    with tempfile.TemporaryDirectory(prefix="shipmill-forms-") as folder:
        where = Path(folder).resolve()
        done = subprocess.run(
            ["git", "init", "-q", "-b", "main", str(where)], capture_output=True, text=True, check=False
        )
        if done.returncode != 0:
            raise ShipmillError(f"git init failed in {where}: {done.stderr.strip()}")
        (where / ".github").mkdir()
        (where / ".github" / "shipmill.toml").write_text(CONFIG, encoding="utf-8")
        yield where


def gate_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The hook's environment: a gate session's (SHIPMILL_GATE=1) with the App's key set"""
    return {**environ, GATE_SESSION: "1", APP_KEY: "shipmill's command-form check: the hook only reads that it is set"}


def judge(text: str, where: Path, allowlist: Allowlist, hook: Hook, env: Mapping[str, str]) -> str | None:
    """Why a runnable form fails steps 1 and 2 of spec 064's check, None when it passes; it is
    never run. The allowlist judges its substitutions' parts too; a leaks refusal passes"""
    parts = hook.parts(text, where)
    try:
        inner = [p for body in substitutions(text) for p in every_part(body, where, hook)]
    except ValueError:
        if "$(" in text or "`" in text:
            return f"can't read the command substitution in `{text}`, so no rule can allow it"
        inner = []
    for part in (*parts, *inner):
        if (denied := allowlist.denial(part)) is not None:
            return denied
    for part in parts:
        refused = hook.refusal(part, where, env)
        if refused is not None and refused.rule != LEAKS:
            return refused.detail(part.text)
    return None


def check_forms(found: Sequence[Form], version: str, plugin: Path, environ: Mapping[str, str]) -> list[Failure]:
    """The failures of the forms, each judged once per runnable text, by the delivery hook of the
    plugin at plugin (its hooks/ and .claude-plugin/), in a temporary checkout"""
    allowlist = Allowlist(rules(HEADLESS_TOOLS), rules(HEADLESS_DENIED))
    hook = DeliveryHook(plugin, run=session_runner)
    env = gate_env(environ)
    texts = sorted({form.runnable(version) for form in found})
    with checkout() as where, ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        verdicts = dict(zip(texts, pool.map(lambda t: judge(t, where, allowlist, hook, env), texts), strict=True))
    return [
        Failure(form.file, form.line, form.text, detail)
        for form in found
        if (detail := verdicts[form.runnable(version)]) is not None
    ]


def version(root: Path) -> str:
    """The package's version in root's pyproject.toml"""
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project = data.get("project")
    found = project.get("version") if isinstance(project, dict) else None
    if not isinstance(found, str) or not found:
        raise ShipmillError(f"{root / 'pyproject.toml'} names no [project] version")
    return found


def check(root: Path, plugin: Path | None = None, environ: Mapping[str, str] = os.environ) -> list[Failure]:
    """Every failure of root's skills: each prescribed form but the exempt ones that fails the
    allowlist or the delivery hook of plugin (root's own when None), and each exempt entry
    malformed or whose file no longer holds its form"""
    found = forms(root)
    exempt, failures = exemptions(root)
    written = {(form.file, unpinned(form.text)) for form in found}
    skipped = {(entry.file, unpinned(entry.form)) for entry in exempt}
    for k, entry in enumerate(exempt, start=1):
        if (entry.file, unpinned(entry.form)) not in written:
            detail = f"entry {k}: {entry.file} no longer holds this form, so drop the entry"
            failures.append(Failure(EXEMPT.as_posix(), None, entry.form, detail))
    checked = [form for form in found if (form.file, unpinned(form.text)) not in skipped]
    return failures + check_forms(checked, version(root), plugin or root, environ)


def unpinned(text: str) -> str:
    """A form with each pinned `uvx shipmill==<version>` written so, whatever version it names, so
    an exempt entry matches its form across the releases that rewrite the pin (version_lines)"""
    return _PIN.sub(PINNED, text)
