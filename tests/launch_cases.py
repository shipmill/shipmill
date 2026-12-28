"""The launch cases of S-173-10 and S-173-11 as plain JSON: what a session starts with (its command, folder,
settings and process environment, and its prompt), and which sessions live, died or stalled. Every path of the
run is a placeholder, and a token or key is its variable's name and whose it is, never a value.
`tests/fixtures/launch/release.json` holds the answers of the last release's published wheel, whose modules
`released` names, and `tests/test_s173_launch.py` puts the same cases to v2's. Recorded again by

    uvx --from shipmill==0.417.0 python tests/launch_cases.py > tests/fixtures/launch/release.json
"""

import datetime as dt
import importlib
import json
import os
import sys
import tempfile
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.claim import Holder
from shipmill.domain.gate.gate_records import Head
from shipmill.domain.gate.launch import Claimed, Launch, Launches, Process
from shipmill.domain.gate.live_sessions import StallStop
from shipmill.domain.gate.walk_records import Questions
from shipmill.domain.gate.watch_row import WatchRow
from shipmill.ops.session_stop import stop_stalled
from shipmill.policy.agents import AgentsConfig, Mode, RolesConfig
from shipmill.policy.autonomy import Autonomy, AutonomyPolicy, Hold
from shipmill.policy.roles import resolve as resolve_roles
from shipmill.store.launches import save_launches
from shipmill.store.session_log import SessionLog

REPO = "acme/demo"
SESSION = uuid.UUID("0b8f3c52-6a3e-4d55-9a8e-6d1f3f0b2a11")
NOW = dt.datetime(2026, 12, 20, 9, 30, tzinfo=dt.UTC)
STARTED = "Sun Dec 20 09:00:00 2026"
REUSED = "Sun Dec 20 09:20:00 2026"
OAUTH, KEY = "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"
HELD = {"file": "<the file's>", "theirs": "<the person's>", "gate": "<the gate's>"}
"""Whose credential a start got, by the made-up value each source has: the record never holds a value"""
GATE_ENV = {"PATH": "/usr/bin", "HOME": "/h", "LANG": "C"}
HOOKS = {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "refuse"}]}]}
USER: dict[str, object] = {
    "hooks": HOOKS,
    "permissions": {"allow": ["Bash(rm *)"], "deny": ["Read(~/.ssh/**)"], "defaultMode": "acceptEdits"},
    "model": "opus",
    "env": {
        "CLAUDE_CODE_SHELL": "/bin/bash",
        "SHIPMILL_GATE": "0",
        "SHIPMILL_SESSION": "someone's",
        "SHIPMILL_MAINTAINER": "someone",
    },
    "enabledPlugins": {"shipmill@shipmill": True, "other@market": True},
    "theme": "light",
}
ROLES = {"security": ["bea", "@acme/sec"]}
CEILING = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"


class Commands:
    """Stands in for the processes a launch starts, and keeps each with its folder and environment"""

    def __init__(self, said: str = "") -> None:
        self.ran: list[dict[str, object]] = []
        self._said = said

    def run(self, cmd: list[str], cwd: Path) -> str:
        self.ran.append({"command": shown(cmd), "folder": str(cwd), "environment": "the gate's own"})
        return self._said

    def run_in(self, cmd: list[str], cwd: Path, env: Mapping[str, str]) -> str:
        self.ran.append({"command": shown(cmd), "folder": str(cwd), "environment": environment(env)})
        return self._said

    def spawn(self, cmd: list[str], cwd: Path, log: Path, env: Mapping[str, str]) -> int:
        kept: dict[str, object] = {
            "command": shown(cmd),
            "folder": str(cwd),
            "log": str(log),
            "environment": environment(env),
        }
        self.ran.append(kept)
        return 4242


def shown(cmd: Sequence[str]) -> list[object]:
    """The command's words, its `--settings` JSON as an object with its keys in order"""
    return [json.loads(word) if before == "--settings" else word for before, word in zip(["", *cmd], cmd, strict=False)]


def environment(env: Mapping[str, str]) -> dict[str, str]:
    return {name: HELD[value] if name in (OAUTH, KEY) else value for name, value in sorted(env.items())}


def tried(answer: Callable[[], object]) -> object:
    """What answer gives, or the refusal's words and fix"""
    try:
        return answer()
    except ShipmillError as exc:
        return {"refused": str(exc), "fix": exc.fix}


def homes(root: Path) -> dict[str, Path | None]:
    """A home folder for each settings file a person may have"""
    files: dict[str, object] = {
        "every key": USER,
        "nothing carried": {"theme": "light"},
        "a ceiling of its own": {"env": {CEILING: "60000"}},
        "a token of its own": {"env": {OAUTH: "theirs", KEY: "theirs"}},
        "not an object": [],
        "hooks": {"hooks": []},
        "model": {"model": 5},
        "plugins": {"enabledPlugins": []},
        "permissions": {"permissions": []},
        "deny": {"permissions": {"deny": "Bash"}},
        "env": {"env": {"A": 1}},
    }
    found: dict[str, Path | None] = {"no home": None, "no settings": root / "bare"}
    (root / "bare").mkdir()
    for name, held in files.items():
        folder = root / name.replace(" ", "-")
        (folder / ".claude").mkdir(parents=True)
        (folder / ".claude" / "settings.json").write_text(json.dumps(held), encoding="utf-8")
        found[name] = folder
    broken = root / "broken"
    (broken / ".claude").mkdir(parents=True)
    (broken / ".claude" / "settings.json").write_text("{", encoding="utf-8")
    return {**found, "not JSON": broken}


def credentials(m: SimpleNamespace, root: Path) -> dict[str, Any]:
    """No credential, a token file, a key file, and each through a link"""
    held: dict[str, Any] = {"login": None}
    for name, kind in (("token", m.Token), ("key", m.ApiKey)):
        path, link = root / f"{name}.txt", root / f"{name}-link"
        path.write_text("file", encoding="utf-8")
        link.symlink_to(path)
        held[name] = kind(path, "file", NOW)
        held[f"{name} by a link"] = kind(link, "file", NOW)
    return held


def sandboxes(m: SimpleNamespace, root: Path) -> dict[str, Any]:
    box = {"enabled": True, "filesystem": {"denyRead": [str(root / "state")], "allowRead": [str(root)]}}
    settings = {"sandbox": box, "permissions": {"deny": ["Read(//state)"], "allow": ["Read(//ok)"]}}
    env = {"UV_CACHE_DIR": str(root / "uv"), "K": "the sandbox's", "SHIPMILL_GATE": "0"}
    return {
        "off": None,
        "on": m.Sandbox(env, settings, (root / "work", root / "more")),
        "deny of a wrong type": m.Sandbox(env, {"permissions": {"deny": "x"}}, (root / "work",)),
        "permissions of a wrong type": m.Sandbox(env, {"permissions": []}, (root / "work",)),
    }


def headless(m: SimpleNamespace, root: Path) -> dict[str, object]:
    """Each headless start: every home, credential and sandbox on its own, then the ones that meet"""
    home, held, boxes = homes(root), credentials(m, root), sandboxes(m, root)
    environs = {
        "bare": GATE_ENV,
        "with credentials": {**GATE_ENV, OAUTH: "gate", KEY: "gate", "ANTHROPIC_BASE_URL": "u"},
        "with a ceiling": {**GATE_ENV, CEILING: "5"},
    }

    def start(
        person: str = "every key",
        credential: str = "login",
        box: str = "off",
        environ: str = "bare",
        env: Mapping[str, str] | None = None,
        args: Sequence[str] = (),
    ) -> object:
        ran = Commands()
        cli = m.ClaudeCli(args, run=ran.run, spawn=ran.spawn, environ=environs[environ], home=home[person])
        given = (root / "work", "shipmill acme/demo", "go\n--now", SESSION, root / "log", env, held[credential])
        pid = tried(lambda: cli.start(*given, maintainer="amy", sandbox=boxes[box]))
        return {"pid": pid, "ran": ran.ran}

    return {
        **{f"home: {name}": start(name) for name in home},
        **{f"credential: {name}": start(credential=name) for name in held},
        **{f"credential: {name}, sandboxed": start(credential=name, box="on") for name in held},
        **{f"sandbox: {name}": start(box=name) for name in boxes},
        **{f"sandbox: {name}, no home": start("no home", box=name) for name in boxes},
        **{f"environment: {name}, {c}": start(environ=name, credential=c) for name in environs for c in held},
        "a ceiling in both": start("a ceiling of its own", environ="with a ceiling"),
        "a person's own token beside a token": start("a token of its own", "token"),
        "a person's own token beside a key": start("a token of its own", "key"),
        "a session's env": start(env={"K": "v", "SHIPMILL_GATE": "0"}),
        "a session's env, sandboxed": start(env={"K": "v"}, box="on"),
        "arguments": start(args=["--model", "opus", "--allowedTools", "Bash(make *)"]),
    }


def interactive(m: SimpleNamespace, root: Path) -> dict[str, object]:
    held = credentials(m, root)

    def launch(credential: str, env: Mapping[str, str] | None = None, said: str = "claude attach ab12\n") -> object:
        ran = Commands(said)
        cli = m.ClaudeCli(["--model", "opus"], run=ran.run, run_in=ran.run_in, environ={**GATE_ENV, KEY: "gate"})
        got = tried(lambda: cli.launch(root, "shipmill acme/demo", "go", env, held[credential]))
        return {"session": got, "ran": ran.ran}

    ran = Commands(json.dumps(ROWS))
    m.ClaudeCli([], run=ran.run).sessions(root, REPO)
    return {
        **{name: launch(name) for name in held},
        "with an env": launch("login", {"K": "v"}),
        "with an env and a token": launch("token", {"K": "v"}),
        "no session id": launch("login", said="nothing\n"),
        "the sessions' command": ran.ran,
    }


ROWS: list[dict[str, Any]] = [
    {"kind": "background", "id": "a", "name": "shipmill acme/demo", "status": "busy", "state": "working"},
    {"kind": "background", "id": "b", "name": "shipmill acme/demo 2026", "status": "idle", "state": "done"},
    {"kind": "background", "id": "c", "name": "shipmill acme/demo2", "status": "busy"},
    {"kind": "background", "id": "d", "name": "shipmill acme/demo x", "state": "blocked"},
    {"kind": "background", "id": "e", "name": "shipmill acme/demo x", "state": "failed", "status": None},
    {"kind": "interactive", "id": "f", "name": "shipmill acme/demo", "status": "busy"},
    {"kind": "background", "id": "g", "name": None},
]
FLAGS = (
    *("--permission-mode", "--permission-prompts", "--dangerously-skip-permissions", "--session-id"),
    *("--allow-dangerously-skip-permissions", "--bg", "--background", "--settings", "--add-dir", "--model"),
)


def words(m: SimpleNamespace) -> dict[str, object]:
    """The flags a headless gate refuses, and what it reads of claude's own output"""

    def sessions(text: str) -> object:
        return [
            [s.id, s.name, s.status, s.state, s.running, s.blocked, s.finished] for s in m.parse_sessions(text, REPO)
        ]

    def refused(flag: str, boxed: bool) -> object:
        return tried(lambda: m.refuse_headless_args(["--ok", flag], boxed))

    def read(mode: Mode, boxed: bool) -> object:
        read_config = config(mode)
        return tried(lambda: str(m.checked(lambda: read_config, ["--settings"], boxed)().mode))

    return {
        **{
            f"{flag}{value}, {'sandboxed' if boxed else 'open'}": refused(f"{flag}{value}", boxed)
            for flag in FLAGS
            for value in ("", "=x")
            for boxed in (False, True)
        },
        **{f"config read, {mode}, {boxed}": read(mode, boxed) for mode in Mode for boxed in (False, True)},
        "sessions": sessions(json.dumps(ROWS)),
        "sessions, not JSON": tried(lambda: sessions("nothing")),
        "sessions, not a list": tried(lambda: sessions("{}")),
    }


def config(mode: Mode, cap: int = 1) -> AgentsConfig:
    return AgentsConfig(prompt="/t", prs=False, retry_hours=24, mode=mode, max_sessions=cap)


def row(state: str, detail: str, subject: str = REPO, **parts: Any) -> WatchRow:
    return WatchRow(state, subject, detail, True, **parts)


def prompts(m: SimpleNamespace, root: Path) -> dict[str, object]:
    """The whole prompt, interactive and headless, for each part it may carry"""
    issues = row("ISSUES", "NEW #7 #9")
    build = row("ISSUES", "NEEDS_PR #12", fix="/shipmill:github-issue-triage #12", impact=((12, 3),))
    landing = row("LAND_DUE", "a title of its own", "#31", fix="/shipmill:github-pr-triage #31")
    failed = row("RELEASE_FAILED", "a run's own words", "release.yml", fix="gh run rerun 5")
    roles = resolve_roles(RolesConfig.parse(ROLES), lambda: "amy")
    lowered = AutonomyPolicy(triage=Autonomy.ACT, fix=Autonomy.PROPOSE, land=Autonomy.ACT)
    skill, plain = "/shipmill:github-ship-watch {repo}", "look at {repo}"
    cases: dict[str, tuple[str, list[WatchRow], dict[str, Any]]] = {
        "bare": (skill, [issues], {}),
        "a prompt that starts no skill": (plain, [landing], {}),
        "another skill's row": (skill, [landing], {}),
        "rows of two skills": (skill, [landing, build], {}),
        "a row with a command": (skill, [failed], {}),
        "impact": (skill, [build], {}),
        "a bot": (skill, [issues], {"bot": "acme-bot[bot]"}),
        "roles": (skill, [issues], {"roles": roles}),
        "levels": (skill, [issues], {"levels": m.Levels(lowered)}),
        "levels under a hold": (skill, [issues], {"levels": m.Levels(lowered, Hold(("#88 stop",)))}),
        "a cut item": (skill, [issues], {"subjects": (9,)}),
        "idle hands": (skill, [issues], {"idle": ((7, 5),)}),
        "a snapshot": (skill, [issues], {"snapshot": root / "s.json", "flags": ("--bot-login", "acme-bot[bot]")}),
        "the questions limit": (skill, [issues], {"questions": Questions(2, (3, 4), (5,))}),
        "the wip limit": (skill, [build], {"wip": m.Room(1, (3,))}),
        "a stack": (skill, [build], {"stacks": ((31, "fix/a"),)}),
        "a stack on a malformed branch": (skill, [build], {"stacks": ((31, "a b"),)}),
    }
    found: dict[str, object] = {}
    for name, (template, work, parts) in cases.items():
        found[f"{name}, headless"] = tried(lambda t=template, w=work, p=parts: m.headless(t, w, **p))  # type: ignore[misc]
        found[f"{name}, interactive"] = tried(lambda t=template, w=work, p=parts: m.interactive(t, w, **p))  # type: ignore[misc]
    found["a product's repo"] = m.headless(skill, [issues], product_gh="uvx shipmill==1.0 gh --product")
    pull = m.Pull(Head("a" * 40, None), NOW, branch="fix/a")
    stack = row("ISSUES", "NEEDS_PR #12 stack on #31")
    for name, item, pulls in (
        ("the stack's branches", stack, {31: pull}),
        ("no stack", build, {31: pull}),
        ("a base the change check didn't read", stack, {}),
        ("a base without a branch", stack, {31: replace(pull, branch=None)}),
    ):
        found[name] = tried(lambda i=item, p=pulls: list(m.stacked(i, p)))  # type: ignore[misc]
    return found


def live(m: SimpleNamespace, root: Path) -> dict[str, object]:
    """Which sessions run, stalled or ended, told by the pid and its start time"""
    state = root / "state"
    ids = [str(uuid.UUID(int=n)) for n in range(1, 5)]

    def log(session: str, silent: int) -> None:
        path = state / "sessions" / f"{session}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"type": "system"}\n', encoding="utf-8")
        at = (NOW - dt.timedelta(minutes=silent)).timestamp()
        os.utime(path, (at, at))

    def launch(n: int, process: Process | None, stopped: dt.datetime | None = None, claims: bool = False) -> Launch:
        until = NOW + dt.timedelta(minutes=30)
        return Launch(
            *(f"ISSUES #{n}", ids[n - 1], NOW - dt.timedelta(minutes=30 + n), process, None, f"NEW #{n}"),
            stopped=stopped,
            claims=Claimed(Holder(f"gate {ids[n - 1]}"), (n,), until) if claims else None,
            worktree=root / f"tree-{n}" if n > 2 else None,
        )

    def answers(*found: str | None) -> tuple[Callable[[int], str | None], list[int]]:
        """A read of a pid's start time that gives each of found in turn, then the last"""
        asked: list[int] = []

        def started(pid: int) -> str | None:
            asked.append(pid)
            return found[min(len(asked), len(found)) - 1]

        return started, asked

    def works(last: Launch | None, limit: int | None, *found: str | None) -> object:
        started, _ = answers(*found)
        return m.works(last, state, started, NOW, None if limit is None else (lambda: limit))

    log(ids[0], 10)
    log(ids[1], 90)
    known = launch(1, Process(41, STARTED))
    silent = launch(2, Process(42, STARTED))
    unlogged = launch(3, Process(43, STARTED))
    result: dict[str, object] = {
        "no launch": works(None, None, STARTED),
        "an interactive launch": works(launch(1, None), None, STARTED),
        "no start time recorded": works(launch(1, Process(41, None)), None, STARTED),
        "running": works(known, 60, STARTED),
        "running, no limit": works(silent, None, STARTED),
        "running, a limit of 0": works(silent, 0, STARTED),
        "gone": works(known, 60, None),
        "another process took the pid": works(known, 60, REUSED),
        "silent under the limit": works(silent, 91, STARTED),
        "silent at the limit": works(silent, 90, STARTED),
        "silent past the limit": works(silent, 60, STARTED),
        "no log": works(unlogged, 60, STARTED),
        "no log, past the limit": works(unlogged, 33, STARTED),
    }

    def stops(last: Launch, dry_run: bool, there: bool | None, *found: str | None) -> object:
        started, asked = answers(*found)
        sent: list[int] = []

        def stop(pid: int) -> bool:
            sent.append(pid)
            return there is True

        given = None if there is None else stop
        said = tried(lambda: m.stops(last, state, started, given, NOW, lambda: 60, dry_run))
        return {"said": said, "asked": asked, "signalled": sent}

    earlier = launch(2, Process(42, STARTED), NOW - dt.timedelta(minutes=5))
    result |= {
        "stopped": stops(silent, False, True, STARTED),
        "stopped again": stops(earlier, False, True, STARTED),
        "no such group": stops(silent, False, False, STARTED),
        "ended before the stop": stops(silent, False, True, STARTED, None),
        "its pid taken before the stop": stops(silent, False, True, STARTED, REUSED),
        "a dry run": stops(silent, True, True, STARTED),
        "no way to stop": stops(silent, False, None, STARTED),
    }

    now_of = {41: STARTED, 42: STARTED, 43: None, 44: REUSED}
    four = [launch(n, Process(40 + n, STARTED), claims=True) for n in range(1, 5)]
    every = Launches(four[0], tuple(four[1:]))
    signalled: list[int] = []

    def group(pid: int) -> bool:
        signalled.append(pid)
        return True

    result["several"] = {
        "checked": m.several(four, state, now_of.get, group, NOW, lambda: 60),
        "signalled": signalled,
    }
    listed = m.parse_sessions(json.dumps([*ROWS, {**ROWS[0], "id": ids[0]}]), REPO)
    unblocked = [s for s in listed if not s.blocked]
    for cap in (1, 2, 3, 4):
        agents = config(Mode.HEADLESS, cap)
        result[f"counted at {cap}"] = {
            "count": m.counted(every, unblocked, now_of.get, cap, NOW),
            "cap": m.sessions_cap(agents),
            "holds": {
                name: m.sessions_held(every, agents, sessions, now_of.get, one)
                for name, sessions, one in (
                    ("one", unblocked, True),
                    ("none", unblocked, False),
                    ("waits on the user", listed, False),
                )
            },
        }
    result["counted with no launch"] = m.counted(None, [], now_of.get, 2, NOW)
    result["cap of an interactive gate"] = m.sessions_cap(config(Mode.INTERACTIVE, 3))
    record = root / "kept"
    record.mkdir()
    save_launches(record / "gate.json", every)
    kept = m.live_record(record, now_of.get, NOW, lambda: 3)
    result["the live record"] = None if kept is None else [s.record() for s in kept.sessions]
    save_launches(record / "gate.json", Launches(four[0]))
    result["no live key"] = m.live_record(record, now_of.get, NOW, lambda: 3)
    return result


def current() -> SimpleNamespace:
    """The names a case calls, where v2 has them"""
    launch, claude, prompt, live, credential, checks, start, policy, autonomy, sandbox = (
        importlib.import_module(f"shipmill.{m}")
        for m in (
            *("domain.gate.session_launch", "host.claude_session", "domain.gate.prompt"),
            *("store.live_sessions", "domain.gate.credential", "domain.gate.change_check", "domain.gate.start"),
            *("policy.agents", "policy.autonomy", "host.sandbox"),
        )
    )
    levels = autonomy.Levels(AutonomyPolicy())

    def stopping(state: Path, started: Any, stop: Any, now: Any, dry_run: bool) -> Callable[[Launch], StallStop]:
        return lambda last: stop_stalled(last, SessionLog.of(state, last.session).path, started, stop, now, dry_run)

    def checked_live(live_now: Any, state: Path, started: Any, stop: Any, now: Any, stall: Any, dry_run: bool) -> Any:
        return live.checked_live(live_now, state, started, stopping(state, started, stop, now, dry_run), now, stall)

    def found(answer: Any) -> object:
        if answer is None:
            return None
        return [f"Action.{'STALLED' if answer.stalled else 'RUNNING'}", answer.reason, answer.running.record()]

    def stops(last: Any, state: Path, started: Any, stop: Any, now: Any, stall: Any, dry_run: bool) -> object:
        first = live.still_running(last, state, started, now, stall)
        tried_to = stopping(state, started, stop, now, dry_run)(last)
        said = replace(first, reason=f"{first.reason}; {tried_to.said}")
        return [
            found(said),
            None if (kept := tried_to.first) is None or kept.stopped is None else kept.stopped.isoformat(),
        ]

    def told(kind: str) -> Callable[..., str]:
        def text(template: str, work: Sequence[WatchRow], **parts: Any) -> str:
            given = {"levels": levels, "scripts": prompt.StateScripts("1.0"), **parts}
            made: str = getattr(prompt, f"{kind}_prompt")(template, REPO, work, NOW, "amy", **given)
            return made

        return text

    return SimpleNamespace(
        **{name: getattr(live, name) for name in ("sessions_held", "live_record")},
        **{name: getattr(credential, name) for name in ("Token", "ApiKey")},
        ClaudeCli=claude.ClaudeCli,
        parse_sessions=claude.parse_sessions,
        refuse_headless_args=launch.refuse_headless_args,
        checked=policy.checked,
        sessions_cap=policy.sessions_cap,
        Levels=autonomy.Levels,
        stacked=prompt.stacked,
        Pull=checks.Pull,
        Room=start.Room,
        Sandbox=sandbox.Sandbox,
        works=lambda *given: found(live.still_running(*given)),
        stops=stops,
        several=_several(checked_live, found),
        counted=_counted(live.live_sessions),
        headless=told("headless"),
        interactive=told("interactive"),
    )


def released() -> SimpleNamespace:
    """The same names where the last release keeps them"""
    gate, token, sandbox, walk = (
        importlib.import_module(f"shipmill.{m}") for m in ("gate", "claude_token", "sandbox", "walk")
    )

    def found(decision: Any) -> object:
        return None if decision is None else [str(decision.action), decision.reason, decision.running.record()]

    def stops(last: Any, state: Path, started: Any, stop: Any, now: Any, stall: Any, dry_run: bool) -> object:
        first = gate.still_working(last, state, started, now, stall)
        decision, kept = gate.stalled(first, last, state, started, stop, now, dry_run)
        return [found(decision), None if kept is None else kept.stopped.isoformat()]

    def told(kind: str) -> Callable[..., str]:
        def text(template: str, work: Sequence[WatchRow], **parts: Any) -> str:
            given = {"scripts": gate.StateScripts("1.0"), **parts}
            made: str = getattr(gate, f"{kind}_prompt")(template, REPO, work, NOW, "amy", **given)
            return made

        return text

    return SimpleNamespace(
        **{name: getattr(gate, name) for name in ("ClaudeCli", "Levels", "stacked", "refuse_headless_args", "checked")},
        **{name: getattr(gate, name) for name in ("parse_sessions", "sessions_cap", "sessions_held", "live_record")},
        **{name: getattr(token, name) for name in ("Token", "ApiKey")},
        **{name: getattr(walk, name) for name in ("Pull", "Room")},
        Sandbox=sandbox.Sandbox,
        works=lambda *given: found(gate.still_working(*given)),
        stops=stops,
        several=_several(gate.checked_live, found),
        counted=_counted(gate.live_sessions),
        headless=told("headless"),
        interactive=told("interactive"),
    )


def _several(check: Callable[..., Any], found: Callable[[Any], object]) -> Callable[..., object]:
    def several(live: Any, state: Path, started: Any, stop: Any, now: Any, stall: Any) -> object:
        got = check(live, state, started, stop, now, stall, False)
        return checked(got, found(got.held))

    return several


def _counted(count: Callable[..., Any]) -> Callable[..., object]:
    def counted(launches: Any, sessions: Any, started: Any, cap: int, now: Any) -> object:
        got = count(launches, sessions, started, cap)
        return numbers(got, got.live(), now)

    return counted


def checked(got: Any, held: object) -> dict[str, object]:
    return {
        "live": [[o.session, None if o.stopped is None else o.stopped.isoformat()] for o in got.live],
        "held": held,
        "ended": [[o.session, str(end)] for o, end in got.ended],
        "working": list(got.working),
    }


def numbers(got: Any, walked: Any, now: dt.datetime) -> dict[str, object]:
    return {
        "own": [o.session for o in got.own],
        "others": list(got.others),
        "room": got.room,
        "line": got.line(now),
        "walk": [sorted(walked.at), dict(walked.items), {str(n): s for n, s in walked.numbers.items()}],
    }


def cases(m: SimpleNamespace, folder: Path) -> dict[str, dict[str, object]]:
    """Each group's answers, every path of the run written as a placeholder"""
    root = folder.resolve()
    found = {}
    for name, group in (("headless", headless), ("interactive", interactive), ("prompts", prompts), ("live", live)):
        (root / name).mkdir()
        found[name] = group(m, root / name)
    found["words"] = words(m)
    answers: dict[str, dict[str, object]] = json.loads(json.dumps(found).replace(str(root), "<root>"))
    return answers


def written(found: Mapping[str, Mapping[str, object]]) -> str:
    """The answers as JSON, one case a line"""
    groups = (
        f"{json.dumps(group)}: {{\n"
        + ",\n".join(f"{json.dumps(n)}: {json.dumps(a)}" for n, a in answers.items())
        + "\n}"
        for group, answers in found.items()
    )
    return "{\n" + ",\n".join(groups) + "\n}\n"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        sys.stdout.write(written(cases(released(), Path(folder))))
