"""The rows of what a gate's session runs on: its credential, the pauses that hold it, its verify commands and
its sandbox"""

import datetime as dt
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from shipmill.commands._doctor.row import Row, Status
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.credential import (
    KEY_FLAG,
    LIFETIME,
    MAX_AGE,
    SETUP,
    TOKEN_FLAG,
    ClaudeAuth,
    Credential,
    KeySource,
    Token,
)
from shipmill.domain.gate.credential import CredentialKind as Kind
from shipmill.domain.gate.credential_pause import LOGIN as LOGIN_CREDENTIAL
from shipmill.domain.gate.credential_pause import CredentialPause
from shipmill.domain.gate.launch import Launch
from shipmill.domain.gate.preflight_pause import PreflightPause
from shipmill.domain.gate.verified import Result, Verified
from shipmill.domain.gate.verified import fix as verify_fix
from shipmill.domain.grammar import CREDENTIAL_NAME as NAMED
from shipmill.policy.sandbox import GrantKind, SandboxConfig, Tunnel

type Fingerprint = Callable[[Token], str]  # the credential's id, which names its pause record


@dataclass(frozen=True, slots=True)
class Records:
    """The gate's records of a credential, each read when a row asks: the pause record of a fingerprint, and
    the gate's last launch"""

    pause: Callable[[str], CredentialPause | None]
    last: Callable[[], Launch | None]


SANDBOX_ROW = "sandbox"  # doctor's row for a headless gate's sandbox (spec 087)


SANDBOX_OFF = "off: headless sessions run unconfined; pass --sandbox"


def sandbox_summary(declared: SandboxConfig, defaults: int) -> str:
    """What a sandboxed session may reach beyond the strict sandbox, and what a grant may add"""
    opened = [
        f"{defaults} default domains",
        *(str(d) for d in declared.domains),
        f"{len(declared.read)} read and {len(declared.write)} write exceptions",
        f"{len(declared.tunnels)} tunnels",
        f"local ports {'on' if declared.local_ports else 'off'}",
    ]
    return f"on: {', '.join(opened)}; grants: {grant_summary(declared.grant)}"


def grant_summary(grant: SandboxConfig | None) -> str:
    """Each kind [agents.sandbox.grant] declares, with its entries; none without the table"""
    if grant is None:
        return "none"

    def tunnel(t: Tunnel) -> str:
        return f"{t.ssh} {int(t.local)}:{t.remote}"

    entries: dict[GrantKind, list[str]] = {
        GrantKind.DOMAINS: [str(d) for d in grant.domains],
        GrantKind.READ: [str(p) for p in grant.read],
        GrantKind.WRITE: [str(p) for p in grant.write],
        GrantKind.TUNNELS: [tunnel(t) for t in grant.tunnels],
    }
    kinds = []
    for kind in GrantKind:
        if kind is GrantKind.LOCAL_PORTS:
            kinds += [kind.value] if grant.local_ports else []
        elif entries[kind]:
            kinds.append(f"{kind.value} ({', '.join(entries[kind])})")
    return ", ".join(kinds) or "none"


VERIFY_ROW = "verify command"  # doctor's row for each [agents] verify command (spec 064)


def verify_rows(commands: tuple[str, ...], read: Callable[[], Verified | None]) -> list[Row]:
    """S-064-9: one row per [agents] verify command from the gate's verify.json: PASS for ok, FAIL
    with the result, its detail, and its fix, and WARN for each command when the file holds no
    result for the current list (none, or one checked for another list); no row without a list
    (D-9). A malformed verify.json is one FAIL naming the file and its fix, as the gate refuses it"""
    if not commands:
        return []
    try:
        found = read()
    except ShipmillError as exc:
        return [Row(Status.FAIL, VERIFY_ROW, str(exc))]
    if found is None or tuple(e.command for e in found.entries) != commands:
        later = "not checked yet: the gate checks it before its next headless session"
        return [Row(Status.WARN, VERIFY_ROW, f"{command}: {later}") for command in commands]
    at = found.at.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    return [
        Row(Status.PASS, VERIFY_ROW, f"{e.command}: ok at {at}")
        if e.result is Result.OK
        else Row(Status.FAIL, VERIFY_ROW, f"{e.command}: {e.result}: {e.detail}; {verify_fix(e)}")
        for e in found.entries
    ]


def auth_row(found: ClaudeAuth) -> Row:
    """#500: the gate starts no session while Claude Code can't authenticate here, so that is a
    FAIL with its fix; a WARN when claude isn't on PATH, as nothing here runs a session then"""
    status = Status.PASS if found.ok else (Status.WARN if found.missing else Status.FAIL)
    return Row(status, "claude auth", found.line())


def token_row(
    found: Credential, launchd_job: bool, now: dt.datetime, fingerprint: Fingerprint, records: Records | None = None
) -> Row:
    """Spec 035: the kind the gate's sessions authenticate with, never the token. A file the
    gate refuses is a FAIL with its reason and fix; the login is a WARN on a host with a launchd
    job, where an unattended gate leans on it; a token whose file is older than MAX_AGE is a
    WARN, and one older than LIFETIME a FAIL, as a setup-token token lasts a year. A token
    file's row names its fingerprint, the name of its pause record (spec 089), the date the
    file was written and its expiry; with records, whether a pause
    record holds for that fingerprint, and one that still
    holds for the fingerprint the gate's last launch ran with, which the file no longer holds, as
    stale (#1725). It reads the records and writes none; one it can't read is a FAIL.

    S-100-18: a key file --anthropic-api-key names is a PASS naming it, its fingerprint, and
    with records whether a pause record holds for it, or a FAIL with the refusal the gate gives
    (an interactive gate's included, for_mode); never the login's or an age WARN, as a Console
    API key has no setup-token lifetime"""
    path = found.source.path
    if isinstance(found.source, KeySource):
        return key_row(found, fingerprint, records)
    if found.refused is not None:
        return Row(Status.FAIL, "claude auth", f"token file: {found.refused.reason}; fix: {found.refused.fix}")
    if found.token is None:
        if launchd_job:
            detail = (
                f"login: the launchd gate's sessions lean on the interactive login, which can expire overnight;"
                f" fix: run {SETUP} and save the token to {path} with mode 600"
            )
            return Row(Status.WARN, "claude auth", detail)
        return Row(Status.PASS, "claude auth", f"{Kind.LOGIN}: no token file at {path}")
    named = f" ({TOKEN_FLAG})" if found.source.named else ""
    current = fingerprint(found.token)
    written = found.token.written
    expires = written + LIFETIME
    facts = f"fingerprint {current}, written {written:%Y-%m-%d}, expires {expires:%Y-%m-%d}"
    fix = f"fix: run {SETUP} and save the token to {path}"
    try:
        if records is not None:
            facts += pause_note(records, current)
    except ShipmillError as exc:
        return Row(Status.FAIL, "claude auth", f"token file {path}{named}: {facts}; {exc}; fix: {exc.fix}")
    age = now - written
    if age > LIFETIME:
        detail = f"token file {path}{named} expired on {expires:%Y-%m-%d}, a year after it was written: {facts}; {fix}"
        return Row(Status.FAIL, "claude auth", detail)
    if age > MAX_AGE:
        detail = (
            f"token file {path}{named} was written {age.days} days ago, and a {SETUP} token lasts a year:"
            f" {facts}; {fix}"
        )
        return Row(Status.WARN, "claude auth", detail)
    return Row(Status.PASS, "claude auth", f"token file {path}{named}: {facts}")


def key_row(found: Credential, fingerprint: Fingerprint, records: Records | None) -> Row:
    """S-100-18: token_row's row for a key file: the kind, the path, and the flag, never the key"""
    shown = f"API key file {found.source.path} ({KEY_FLAG})"
    if found.refused is not None:
        return Row(Status.FAIL, "claude auth", f"{shown}: {found.refused.reason}; fix: {found.refused.fix}")
    if found.token is None:
        raise ShipmillError(f"{shown}: read neither a key nor a refusal")
    facts = f"sessions billed to the Console API; fingerprint {fingerprint(found.token)}"
    try:
        if records is not None:
            facts += pause_note(records, fingerprint(found.token))
    except ShipmillError as exc:
        return Row(Status.FAIL, "claude auth", f"{shown}: {facts}; {exc}; fix: {exc.fix}")
    return Row(Status.PASS, "claude auth", f"{shown}: {facts}")


def host_pause_row(folder: Path, held: Callable[[], Sequence[PreflightPause]]) -> Row:
    """#2492 (D-167): the host's preflight pauses that hold this gate, each with what lifts it
    and its fix, a WARN, since the gate starts no session and reads no GitHub while one holds;
    a PASS naming none. A record shipmill doesn't write is a FAIL naming it and its fix. Reads
    the records, never writes or lifts one"""
    try:
        found = held()
    except ShipmillError as exc:
        return Row(Status.FAIL, "host pause", f"{exc}; fix: {exc.fix}")
    if not found:
        return Row(Status.PASS, "host pause", f"no preflight pause of the host holds this gate ({folder})")
    return Row(Status.WARN, "host pause", "; ".join(p.reason() for p in found))


def pause_note(records: Records, current: str) -> str:
    """#1725: whether a pause record holds for the token file's fingerprint (spec 089), and a
    record that still holds for the one the gate's last launch ran with, which the file no
    longer holds, as stale: no tick reads it, as each reads its current fingerprint's. Reads
    the records, never writes one"""
    mine = records.pause(current)
    if mine is None:
        note = "; no pause record"
    elif mine.lifted is None:
        note = f"; paused: its pause record holds, {mine.cause.value} since {mine.at.isoformat(timespec='minutes')}"
    else:
        note = f"; its pause record lifted at {mine.lifted.isoformat(timespec='minutes')}"
    last = records.last()
    before = None if last is None else last.credential
    if before is None or before in {current, LOGIN_CREDENTIAL} or NAMED.fullmatch(before) is None:
        return note
    old = records.pause(before)
    if old is not None and old.holds:
        note += (
            f"; the pause record of {before}, the fingerprint the gate's last launch ran with, is stale:"
            f" the file no longer holds that token, so the next tick reads {current}'s instead"
        )
    return note
