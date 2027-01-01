"""Spec 169 slice 19 (S-169-30): the watch's rows of the gate's own place on this host: the Claude Code
sessions working the repo, the gate's launchd job and the last word of its log, a gate job whose checkout
is gone, and a gate with no GitHub App. Lifted from `state/watch.py`;
`store.watch_host` reads the jobs and the log.
"""

import datetime as dt
import json
import shlex
from collections.abc import Callable, Sequence
from pathlib import Path

from shipmill.domain.gate.credential import AUTH_FIX
from shipmill.domain.gate.gate_records import age
from shipmill.domain.gate.watch_facts import WatchRefused
from shipmill.domain.gate.watch_row import AGENT_SESSION, GATE_HOLDER, WatchRow, made
from shipmill.domain.grammar import (
    GATE_DECISION,
    GATE_JOB_REPO,
    GATE_STAMP,
    KEY_REJECTED,
    LABEL_UNSAFE,
    LAST_EXIT,
    LAUNCHD_STATE,
    LOG_PATH,
    SESSION_LOG_FIX,
    TOKEN_REJECTED,
)

GATE_SESSION = "shipmill "  # shipmill gate names its sessions "shipmill <owner/repo> ..."
SESSION_DEAD = "SESSION_DEAD: "  # the gate's last session ended dead and it starts another (#500)
# shipmill's gate.no_github_fix: a dead session's fix when it never reached GitHub (S-095-9)
NO_GITHUB_WORDS = (
    "allow gh and uvx shipmill gh in the gate's allowlist and [agents.sandbox], or fix the GitHub token"
    " its sessions get; its calls are in "
)
GATE_CHECKOUT = Path("tmp/shipmill-gate")  # where shipmill-setup put the gate's checkout before #1156
# #1156: where shipmill-setup puts it now, under the home folder, as <GATES>/<owner>/<name>:
# outside the repo, so a cleanup of the repo's tmp/ no longer deletes it
GATES = Path(".local/share/shipmill/gates")
# D-98, #3979: what clears a gate prompt under identity = "none", said alike by the watch, setup,
# status and factory
NO_WRITE_FIX = (
    'remove the [agents] prompt, or choose an App (shipmill-setup\'s step 3, app-create) or identity = "host"'
)


def gate_app_rows(table: dict[str, str] | None) -> list[WatchRow]:
    """D-98 (superseding D-19): the [agents] table (agents_table's) configures a gate without an
    App, which only a person connects, unless identity records the owner's choice: "host" reads
    no row, and "none" says the gate's sessions stop at their first write, as setup's
    AGENTS_NO_WRITE. Never an agent's row, or every tick on an app-less repo would start a session"""
    if table is None or "prompt" not in table or "app_id" in table:
        return []
    raw = table.get("identity", '"app"')
    identity = json.loads(raw) if raw.startswith('"') else None  # shipmill validates it, not the watch
    if identity == "host":
        return []
    if identity == "none":
        detail = f'identity = "none": the gate\'s sessions stop at their first write; {NO_WRITE_FIX}'
        return [made("GATE_NO_APP", "[agents]", detail, NO_WRITE_FIX)]
    fix = "run shipmill-setup's step 3 (app-create), then set app_id in [agents]"
    return [made("GATE_NO_APP", "[agents]", f"no app connected: sessions write as the host's gh login; {fix}", fix)]


def session_rows(text: str, repo: str, repo_dir: Path, now: dt.datetime) -> list[WatchRow]:
    """`claude agents --json`'s sessions working the repo: the gate's, by name, and any whose
    folder is in the checkout"""
    try:
        sessions = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WatchRefused(f"claude agents --json printed no JSON: {exc}") from None
    if not isinstance(sessions, list):
        raise WatchRefused("claude agents --json: expected a JSON array")
    rows = []
    for s in sessions:
        if not isinstance(s, dict) or not isinstance(s.get("startedAt"), int):
            raise WatchRefused(f"claude agents --json printed a session without startedAt: {s!r}")
        name, cwd = str(s.get("name") or ""), Path(str(s.get("cwd") or "/"))
        gate = name == GATE_SESSION + repo or name.startswith(f"{GATE_SESSION}{repo} ")
        if not gate and cwd != repo_dir and repo_dir not in cwd.parents:
            continue
        started = dt.datetime.fromtimestamp(s["startedAt"] / 1000, tz=dt.UTC)
        status = "/".join(str(s[k]) for k in ("status", "state") if s.get(k))
        who = GATE_HOLDER if gate else str(s.get("kind") or "session")
        detail = f"{who} {status}, started {age(now - started)} ago: {name or s.get('sessionId', '')}"
        # #3818: whose session it is and what it does, which status and its sessions check read
        rows.append(made(AGENT_SESSION, str(s.get("id") or s.get("pid") or ""), detail, who=who, doing=status))
    return rows


def gate_label(repo: str) -> str:
    """The gate's launchd label, as shipmill's launchd.label builds it"""
    owner, _, name = repo.partition("/")
    return "dev.shipmill.gate." + LABEL_UNSAFE.sub("-", f"{owner}.{name}".lower())


def loop_row(
    label: str, plist: dict[str, object] | None, printed: str | None, log: str | None, now: dt.datetime
) -> WatchRow:
    """The gate's launchd job: from its plist, `launchctl print` (None when not loaded), and
    its log's text (None without a log)"""
    if plist is None:
        return made("LOOP", "none", "no launchd job runs shipmill gate for this repo (shipmill launchd)")
    interval = plist.get("StartInterval")
    parts = [f"launchd every {age(dt.timedelta(seconds=interval))}" if isinstance(interval, int) else "launchd"]
    if printed is None:
        parts.append("installed but not loaded")
    else:
        state = LAUNCHD_STATE.search(printed)
        code = LAST_EXIT.search(printed)
        parts.append(state.group(1) if state else "state unknown")
        if code:
            parts.append(f"last exit {code.group(1)}")
    if log is not None:
        decisions = gate_decisions(log)
        if decisions:
            parts.append(f"last: {decisions[-1]}")
    return made("LOOP", label, "; ".join(parts))


def gate_decisions(log: str) -> list[str]:
    """The gate log's decision lines, each without the UTC time a gate since spec 113 starts it with"""
    lines = (GATE_STAMP.sub("", line, count=1) for line in log.splitlines())
    return [line for line in lines if GATE_DECISION.match(line)]


def dead_rows(label: str, log: str | None, log_path: str | None, uid: int) -> list[WatchRow]:
    """#500: GATE_SESSIONS_DEAD when the gate log's last decision is SESSION_DEAD, the gate's
    sessions ending right after they start (a run of them in a row when it says so). The fix is
    the one the gate wrote last on the line when it is `claude auth login`, a token file's
    `claude setup-token` fix (spec 035), a key file's Console API key fix (spec 100), a `tail` of the
    session's log, or an interactive session's `claude logs <id>`, else a tail of the gate's
    own log"""
    decisions = gate_decisions(log or "")
    if not decisions or not decisions[-1].startswith(SESSION_DEAD):
        return []
    line = decisions[-1]
    named = line.rpartition("; fix: ")[2]  # the gate writes its fix last, after the session log's line
    # claude logs <id>: an interactive session's, which leaves no log of the gate's
    if (
        named == AUTH_FIX
        or TOKEN_REJECTED.fullmatch(named)
        or KEY_REJECTED.fullmatch(named)
        or SESSION_LOG_FIX.fullmatch(named)
        or (named.startswith(NO_GITHUB_WORDS) and LOG_PATH.fullmatch(named.removeprefix(NO_GITHUB_WORDS)))
    ):
        fix = named
    elif log_path is not None:
        fix = f"tail -n 50 {shlex.quote(log_path)}"
    else:
        fix = f"launchctl print gui/{uid}/{label}"
    return [made("GATE_SESSIONS_DEAD", label, line[len(SESSION_DEAD) :], fix)]


GATE_PREFIX = "dev.shipmill.gate."  # shipmill's launchd.LABEL_PREFIX: each gate job's label and plist name
GATE_OPTIONS = ("--repo", "--from")  # shipmill's launchd.OPTIONS: options before gate whose value could read "gate"
DEFAULT_CHECK_EVERY = 5  # shipmill's launchd.DEFAULT_CHECK_EVERY: the minutes `shipmill launchd` runs the gate every
SOME_CHECKOUT = "<its checkout>"  # the checkout a person clones, named in the fix unquoted


def gate_job(path: Path, job: object) -> tuple[str, dict[str, object], list[str]]:
    """A gate job's plist: its repo, the owner/name after `gate` in its ProgramArguments as
    shipmill's launchd.gate_repos reads it, the job, and its arguments. One that isn't a job,
    names no one repo, or another repo's job, is refused, as factory refuses it"""
    if not isinstance(job, dict):
        raise WatchRefused(f"{path} is not a launchd job")
    args = job.get("ProgramArguments")
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise WatchRefused(f"{path} has no ProgramArguments list of strings")
    named = [args[i + 1] for i in range(1, len(args) - 1) if args[i] == "gate" and args[i - 1] not in GATE_OPTIONS]
    if len(named) != 1 or GATE_JOB_REPO.fullmatch(named[0]) is None:
        raise WatchRefused(f"{path} names no one repo after gate in its ProgramArguments")
    if f"{gate_label(named[0])}.plist" != path.name:
        raise WatchRefused(f"{path} runs the gate for {named[0]}, whose job is {gate_label(named[0])}")
    return named[0], job, args


def relaunch_fix(repo: str, job: dict[str, object], args: list[str], cli: Sequence[str]) -> str:
    """The job written again from a checkout a person clones, as shipmill's launchd.cli_fix
    writes it: its interval, App key, Claude token file, and Claude Code flags kept. Spec 138
    (S-138-15): the job keeps its StartInterval as --interval (#2571; --check-every before it),
    named only when it isn't the default, and is written without --every, which its gate no
    longer reads, whether or not it had one"""
    command = [*cli, "--repo", SOME_CHECKOUT, "launchd", repo]
    interval = job.get("StartInterval")
    minutes = interval // 60 if isinstance(interval, int) and not isinstance(interval, bool) else None
    if minutes is not None and minutes != DEFAULT_CHECK_EVERY:
        command += ["--interval", str(minutes)]
    for option in ("--app-key", "--claude-token"):
        if option in args[:-1]:
            command += [option, args[args.index(option) + 1]]
    command += [a for a in args if a.startswith("--claude-arg=")]
    shown = " ".join(word if word == SOME_CHECKOUT else shlex.quote(word) for word in command)
    return f"clone {repo}, then write its job again from that checkout: {shown}"


def checkout_missing_row(
    path: Path,
    job: tuple[str, dict[str, object], list[str]],
    uid: int,
    printed: str | None,
    is_checkout: Callable[[Path], bool],
    cli: Callable[[], Sequence[str]],
) -> WatchRow:
    """#1155: GATE_CHECKOUT_MISSING for the gate job of the plist at path (gate_job), whose
    WorkingDirectory is not a folder: launchd exits 78 before shipmill gate runs, so the gate never
    reports it. printed is `launchctl print` of its label (None when not loaded). The fix adds the
    gate's checkout back as a worktree of its main checkout when that is still a git checkout; for
    a folder where shipmill-setup puts it outside the repo (#1156), whose path names no main
    checkout, the same from the person's checkout of the repo; else writes the job again, with
    cli's shipmill, from a fresh clone"""
    repo, plist, args = job
    folder = str(plist["WorkingDirectory"])
    label = path.stem
    detail = f"{repo}: its WorkingDirectory {folder} is missing, so launchd stops it before shipmill gate runs"
    code = LAST_EXIT.search(printed or "")
    if code:
        detail += f"; last exit {code.group(1)}"
    gone = Path(folder)
    main = gone.parent.parent
    kickstart = f"launchctl kickstart gui/{uid}/{label}"
    if gone.parts[-2:] == GATE_CHECKOUT.parts and is_checkout(main):
        where, checkout = shlex.quote(str(main)), shlex.quote(folder)
        fix = (
            f"git -C {where} worktree prune && git -C {where} worktree add --detach {checkout} origin/HEAD"
            f" && {kickstart}"
        )
    elif gone.parts[-len(GATES.parts) - 2 :] == (*GATES.parts, *repo.split("/")):
        checkout = shlex.quote(folder)
        fix = (
            f"from your checkout of {repo}: git -C {SOME_CHECKOUT} worktree prune"
            f" && git -C {SOME_CHECKOUT} worktree add --detach {checkout} origin/HEAD && {kickstart}"
        )
    else:
        fix = relaunch_fix(repo, plist, args, cli())
    return made("GATE_CHECKOUT_MISSING", label, detail, fix)
