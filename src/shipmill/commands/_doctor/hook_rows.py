"""The rows of the delivery hooks: each rule, on or off and why, and the self-test of the install a session here
would load"""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from shipmill.commands._doctor.reads import Git
from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.gate.app_identity import default_key
from shipmill.policy.agents import MergeMethod
from shipmill.policy.settings import Settings


class Tested(Protocol):
    """The self-test's verdict, as `host.hook_test.self_test` gives it (spec 026)"""

    @property
    def ok(self) -> bool: ...

    @property
    def failed(self) -> bool: ...

    def line(self) -> str: ...


def app_key_case(app_id: int | None, home: Path) -> tuple[bool | None, Path | None]:
    """S-033-12's reading, which app-writes and spec 118's two rules share: (None, None) off
    without app_id; (True, key) on where the App's key is at its default path; (False, key) on
    in gate sessions only (which carry SHIPMILL_APP_KEY) where it isn't. The key is only looked
    for, never read"""
    if app_id is None:
        return None, None
    path = default_key(app_id, home)
    return path.is_file(), path


def app_writes(app_id: int | None, home: Path) -> str:
    """S-033-12: which case the host is in for the app-writes rule (app_key_case)"""
    on, path = app_key_case(app_id, home)
    if on is None:
        return "app-writes: off (no [agents] app_id), so gh writes go as your own login"
    if on:
        return (
            f"app-writes: on (the App's key is at {path}), so a gh write must go as the App through shipmill gh"
            " (D-14, D-54)"
        )
    return (
        f"app-writes: on in gate sessions only (no key at {path} on this host; in your own sessions shipmill's"
        " skills draft and you post, or set SHIPMILL_APP_KEY)"
    )


def session_rules(app_id: int | None, home: Path) -> list[str]:
    """S-118-16: the session-trailer and review-writer lines, on or off by app_writes's reading
    (app_key_case), since the hook holds them exactly where it holds app-writes (D-132)"""
    rules = (
        ("session-trailer", 'a git commit needs --trailer "Shipmill-Session: <session id>"'),
        ("review-writer", "shipmill review record needs --writer <session id>"),
    )
    on, path = app_key_case(app_id, home)
    if on is None:
        return [f"{name} off: no [agents] app_id, as app-writes" for name, _ in rules]
    if on:
        return [f"{name} on: the App's key is at {path}, so {needs} (D-132)" for name, needs in rules]
    return [
        f"{name} on in gate sessions only: no key at {path} on this host, so in a session with SHIPMILL_APP_KEY"
        f" {needs} (D-132)"
        for name, needs in rules
    ]


def hook_rows(settings: Settings, git: Git, test: Callable[[], Tested] | None, home: Path) -> list[Row]:
    """S-026-15: the delivery hooks' block, for a repo with [agents]: one line per rule the hook
    holds, on or off and why (app-writes by where the App's key is, S-033-12); the self-test
    against the install a session would load, a FAIL naming the fix when it fails (a WARN when
    nothing here runs a session, or when the test couldn't read what a session loads); and a
    WARN when origin/HEAD is unset, as a hook can't tell the default branch then"""
    agents = settings.agents
    if agents is None:
        return []
    hooks = settings.hooks
    default_branch = (
        "on: [hooks] default_branch is not false, so work reaches the default branch through a pull request"
        if hooks.default_branch
        else "off: [hooks] default_branch = false, so a push to the default branch goes through"
    )
    private = (
        f"on: [hooks] private holds {', '.join(hooks.private)},"
        " so a cp, mv, or rsync of those out of the repo is refused"
        if hooks.private
        else "off: no [hooks] private globs"
    )
    widened = f", and [hooks] uv_run's {', '.join(hooks.uv_run)}" if hooks.uv_run else ""
    uv_run = (
        "on: in a headless gate session, uv run starts only python, pytest, ruff, mypy, the checkout's"
        f" [project.scripts], a .py file{widened} (D-82)"
    )
    if agents.merge_method is MergeMethod.MERGE:
        refuses = '[agents] merge = "merge", so a squash merge (--squash, merge_method=squash) is refused'
    else:
        refuses = f"[agents] merge is squash ({'[agents] merge' if agents.merge else 'default'}), so it refuses none:"
        refuses += " --squash lands a pull request, --merge a stack's base"
    rows = [
        Row(Status.PASS, "hooks", app_writes(agents.app_id, home)),
        Row(Status.PASS, "hooks", f"default-branch-push {default_branch}"),
        Row(
            Status.PASS,
            "hooks",
            f"rebase-merge on: always, a pull request lands with the [agents] merge method ({agents.merge_method}),"
            " or a merge commit for a stack's base (D-96)",
        ),
        Row(Status.PASS, "hooks", f"merge-method on: always, {refuses} (D-96)"),
        Row(Status.PASS, "hooks", "force-push on: always, a force push needs a lease pinned to a commit"),
        Row(Status.PASS, "hooks", f"private-paths {private}"),
        Row(Status.PASS, "hooks", f"uv-run {uv_run}"),
        *(Row(Status.PASS, "hooks", line) for line in session_rules(agents.app_id, home)),
    ]
    if test is not None:
        found = test()
        status = Status.PASS if found.ok else (Status.FAIL if found.failed else Status.WARN)
        rows.append(Row(status, "hooks", found.line()))
    if not git.ok("symbolic-ref", "-q", "refs/remotes/origin/HEAD"):
        detail = "origin/HEAD is unset, so a hook can't tell the default branch: git remote set-head origin --auto"
        rows.append(Row(Status.WARN, "hooks", detail))
    return rows
