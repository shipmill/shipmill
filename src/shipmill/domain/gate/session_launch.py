"""What a Claude Code session of the gate starts with: the tools it may use, the flags a headless gate
refuses, its command and its process environment (specs 005, 087 and 139). `host.claude_session` reads the
person's settings, writes the `--settings` JSON and starts the process. Lifted from `gate.py` (spec 173,
slice 8)"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.watch_host import GATES

# The tools a headless session may use without a prompt (spec 005): the file tools, skills and
# subagents, peer messages, and gh, git, and uv. Not a sandbox: the trust filter is (D-16)
# An allow list only: the deny rules on these tools' arguments (a plain gh write, a push to the
# default branch, a rebase merge, a force push) live in hooks/delivery.py alone (spec 026), as
# does what Bash(uv *)'s `uv run` may start, which the hook judges where GATE_ENV is set (D-82)
# #2221: the installed shipmill plugin's files are read-only outside the working directories
# (a skill's references and scripts, with Read or a shell read), in the form #2236's probe
# verified; no Edit or Write rule reaches them. The gate's own checkout is gate_read's, per launch
HEADLESS_TOOLS = (
    "Read Edit Write Glob Grep Skill Agent SendMessage ListAgents TodoWrite"
    " Read(~/.claude/plugins/cache/shipmill/**)"
    " Bash(gh *) Bash(git *) Bash(uv *) Bash(uvx *)"
)
# The --disallowedTools argument of every headless session, sandboxed or not (#2496): the tools
# an unattended session must never call, which a user scope's allow rules could otherwise grant.
# AskUserQuestion waits on nobody (spec 005); the rest outlive the session or reach outside it
# (a cron, a wakeup, a remote trigger, a push notification, a workflow). A name a Claude Code
# build doesn't ship matches no tool. SendMessage and ListAgents stay allowed (#2496's answer)
HEADLESS_DENIED = "AskUserQuestion CronCreate CronDelete ScheduleWakeup RemoteTrigger PushNotification Workflow"
# Spec 139 (D-176): a headless session reads the project's and the checkout's settings alone, so
# no thread loads the person's own skills, CLAUDE.md, or memory; the gate carries what the
# session still needs from the user's settings file (UserCarried) into its own --settings, and
# the user's env into the session's process environment, never an argument `ps` shows
SETTING_SOURCES = ("--setting-sources", "project,local")
# --claude-arg flags a headless gate refuses, alone or as --flag=value: each brings prompts
# back, drops the allowlist, or breaks how the gate tracks the session
HEADLESS_REFUSED = (
    "--permission-mode",
    "--permission-prompts",
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
    "--bg",
    "--background",
    "--session-id",
)
# --claude-arg flags a sandboxed headless gate refuses too, alone or as --flag=value (spec 087):
# the first could turn the sandbox off or widen it, the second widens the write scope
SANDBOX_REFUSED = ("--settings", "--add-dir")
# Claude Code stops a `claude -p` session's background subagents this long after its last
# turn; "0" waits for them however long they run (#246)
BG_WAIT_CEILING = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"
# the letters of an owner or a repo name as GitHub spells one
GATE_PART = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-")


@dataclass(frozen=True, slots=True)
class Session:
    """One Claude Code session, as `claude agents --json` lists it"""

    id: str
    name: str
    status: str | None  # busy | idle | waiting; None once the process ended
    state: str | None  # background only: working | blocked | done | failed

    @property
    def running(self) -> bool:
        return self.state == "working" or self.status == "busy"

    @property
    def blocked(self) -> bool:
        return self.state == "blocked"

    @property
    def finished(self) -> bool:
        return self.state in ("done", "failed") and self.status != "busy"


def session_name(repo: str) -> str:
    return f"shipmill {repo}"


def gate_read(owner: str, name: str) -> str | None:
    """#2221: the read-only rule for one gate's checkout where shipmill-setup puts it,
    `~/<GATES>/<owner>/<name>`, which a session in its own spec 116 worktree is outside of; the
    launch adds it for the launching gate's repo alone (D-14), never `gates/**`, which reaches
    every gate's checkout on the host. None for a part an allow rule can't carry as a name"""
    if not all(part and set(part) <= GATE_PART and part not in (".", "..") for part in (owner, name)):
        return None
    return f"Read(~/{GATES.as_posix()}/{owner}/{name}/**)"


def refuse_headless_args(args: Sequence[str], sandboxed: bool = False) -> None:
    """Spec 005: a headless gate refuses HEADLESS_REFUSED's flags, alone or as --flag=value;
    with the sandbox on (spec 087, S-087-12), SANDBOX_REFUSED's too"""
    for arg in args:
        flag = arg.split("=", 1)[0]
        if flag in HEADLESS_REFUSED:
            raise ShipmillError(
                f'--claude-arg {flag} is refused with [agents] mode = "headless": it would bring prompts back,'
                " drop the tool allowlist, or break how the gate tracks the session"
            )
        if sandboxed and flag in SANDBOX_REFUSED:
            raise ShipmillError(
                f"--claude-arg {flag} is refused with --sandbox: it would turn a headless session's sandbox off"
                " or widen it",
                "declare what the session needs in [agents.sandbox] of .github/shipmill.toml, and drop the flag",
            )


def headless_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The headless session's process env: the gate's own, with no ceiling on how long `claude
    -p` waits for its background subagents unless the gate's env sets one. Never `--settings`:
    that env is for the session's tools, and Claude Code reads this variable from its own"""
    return {**environ, BG_WAIT_CEILING: environ.get(BG_WAIT_CEILING, "0")}


def background_command(name: str, settings: str | None, args: Sequence[str], text: str) -> list[str]:
    """An interactive session's `claude --bg`; settings, its `--settings` JSON when it has one, follows
    the name, and args are the --claude-arg flags"""
    return ["claude", "--bg", "-n", name, *([] if settings is None else ["--settings", settings]), *args, text]


def headless_command(
    session: uuid.UUID, name: str, allowed: str, settings: str, args: Sequence[str], text: str
) -> list[str]:
    """A headless session's `claude -p` (spec 005): no prompt can block it and HEADLESS_DENIED's tools,
    AskUserQuestion among them, are gone (#2496); the tool lists come before --session-id, and `--` ends the
    options before the prompt, so a --claude-arg tool list that widens the allowlist never reads the prompt
    as a tool name. Its output is stream-json (S-048-17), so its log grows with each message it sends or
    receives, not only at its end"""
    tools = ["--allowedTools", allowed, "--disallowedTools", HEADLESS_DENIED]
    stream = ["--output-format", "stream-json", "--verbose"]
    head = ["claude", "-p", "--permission-prompts", "none", *stream, *tools, "--session-id", str(session)]
    return [*head, *SETTING_SOURCES, "--settings", settings, "-n", name, *args, "--", text]
