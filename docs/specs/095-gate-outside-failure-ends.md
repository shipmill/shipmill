# S-095: A session that ended ok after an outside failure records that failure, not idle

status: built
serves: G-1

## Problem

"A session that ends ok after an outside failure (GitHub limit, full disk, denied permission)
turns its item idle" (shipmill/shipmill#1644). Spec 089 reads how a session ended from its log:
`ok` when the last `result` event has `is_error: false`, and only an `ok` session's hands can
turn idle. A session can end `ok` although an outside cause stopped its work part way: its tool
calls failed, the model said it did nothing, and the result is no error. The gate then marks its
subject idle, as if the session had chosen to write nothing, and it waits as GATE_IDLE until it
changes.

The outside causes seen or likely on a host:

- **GitHub's rate limit:** `gh` answers `API rate limit already exceeded` (primary or
  secondary). On 2026-11-25 a host's GraphQL hour ran out from about 15:30 to 16:20 UTC; every
  gate tick and session on it failed its reads meanwhile
- **A full disk:** `No space left on device` from git, uv, or a write
- **A denied permission:** a headless session has no approval surface, so a tool call that needs
  approval is denied. A session on one gated repo had two such denials and ended `ok`
- **The network:** DNS or connection failures to GitHub, PyPI, or a registry

None of these is the item's fault, and none clears by a change on the item.

## Behaviour

This amends spec 089 (its table of ends, `handed.json`'s `ended`, and the host's pauses) in
`src/shipmill/gate.py`, `src/shipmill/walk.py`, `src/shipmill/host_pause.py`,
`src/shipmill/status.py`, `src/shipmill/item_status.py` and
`skills/github-ship-watch/scripts/watch_state.py`.

Adds: `handed.json`, `denied.json`, `$XDG_STATE_HOME/shipmill/host/github_limit.json`, `host/disk.json`

**The cause, read before `ok`.** Where spec 089 would record `ok` (the last `result` has
`is_error: false`, and no limit or auth end), the tick reads the tool results in the log's tail
first: each `tool_result` with `is_error: true` in a `user` event's `message.content`, its text
the `content` string or the `text` of its items. It records the first cause it finds, in this
order, with the `no_github` end below read between the first row and the second:

| Cause found | End | Its hands | Effect |
|---|---|---|---|
| a failed tool result reads GitHub's rate limit: `API rate limit exceeded`, `API rate limit already exceeded`, or `secondary rate limit`, case ignored | `github_limit` | dropped, handed again once the pause lifts | the host's gates pause their launches until the limit resets |
| a failed tool result reads `No space left on device` | `disk` | dropped, handed again once the pause lifts | the host's gates pause their launches until the free space is back above the floor |
| a failed tool result reads a network failure: `Could not resolve host`, `Temporary failure in name resolution`, `Connection refused`, `Connection reset by peer`, `Network is unreachable`, `error connecting to`, `connection timed out`, or `TLS handshake timeout`, case ignored | `error` | as spec 089's `error` | spec 089's backoff |

A session whose tool calls failed for any other reason keeps spec 089's rules and ends `ok`. A
denied permission is no end, save the case below (D-147, superseding D-134): a headless
session meets one in most runs, at a tool call the gate's allowlist doesn't hold, and goes on;
read as an end that drops its hand, nearly every ok session would be handed again on every tick
and spec 061's saving would be gone. The session keeps the end spec 089 and this table give it,
and the gate records the denial, as below (it notified until D-161, #2487).

**A session that never reached GitHub** (D-147, #2090, #2252). After spec 089's `limit` and
`auth` and the table's `github_limit` row, and before its `disk` and network rows, the tick
reads the whole log, not only its tail: a session with at least one GitHub call (a Bash
`tool_use` whose command runs `gh` or `shipmill gh`, through `uvx` too) and no GitHub call whose
tool result succeeded, each refused or erroring, ends `no_github`, save one whose failed GitHub
calls read GitHub's rate limit: for such a session the table's rate-limit read covers the
failed results of its GitHub calls in the whole log, not only the tail, and one that reads the
limit keeps ending `github_limit` and pauses the host as below, though every GitHub call failed.
Every other such log ends `no_github`. A session with no GitHub call keeps the end it had. `status`, `queue`, the tick, and `history`
name `no_github` as they name the other ends, and it reads as a dead end whose fix names the
gate's allowlist, sandbox, or token.

**`handed.json` records the new ends.** `ended` gains `github_limit` and `disk`.
A hand whose session ended one of them drops on the tick that records it, as a `limit` hand
does, never turns idle, and counts as no attempt: it adds no death toward `DEAD_STREAK` and no
end to a run of `error` ends; the hand that replaces it starts a run anew, as after a `limit`. `watch_state.py` reads the two as it reads
spec 089's four.

**The host's pause.** A `github_limit` or a `disk` end writes a record for the host, beside the
credential's pauses: `$XDG_STATE_HOME/shipmill/host/<cause>.json` (`~/.local/state` when
`XDG_STATE_HOME` is unset or empty), holding the cause, the session, and when. Every gate on the
host reads both records before it launches, after the credential's pause: while one holds, the
tick starts no session and reads `PAUSED: <cause>: ...`, naming the cause and when it ends, and
writes its state and runs its prune as a QUIET one does. A pause counts no attempt against any
item. A lifted record stays on disk, marked lifted, so the same session's end never writes it
again.

- **`github_limit`:** the record holds `resets_at`, read from `gh api rate_limit` when the end is
  recorded: the latest `reset` of the `core` and `graphql` resources that have none
  `remaining`, none when neither is spent. While it holds, each tick runs `gh api rate_limit`
  (which spends no request of the budget) and lifts the pause on the first tick both resources
  show some remaining. When the probe fails or its output can't be read, the pause lifts at
  `resets_at`, or one hour after the end without one, GitHub's window
- **`disk`:** each tick reads the free space of the file system holding the gate's checkout and
  lifts the pause on the first tick it is at least the floor, 2 GiB (`DISK_FLOOR`). PAUSED and
  the `gate` check of `shipmill factory` and `shipmill status` name the free space, the floor,
  and the folder to free

**One notification per denied tool.** Replaced by D-161 (#2487) as to the notification: the
gate records each denied tool once and prints `recorded denied: ...` for it, and sends no
notification. Once a headless session ended with a `result`, whatever
its end, the tick reads the tools it was denied: each `permission_denials` entry of the last
`result`, its `tool_name` and its `tool_input`'s `command` (or the input's other first string
value), else each failed tool result that reads `Permission for this tool use was denied` or
`Permission to use <tool> has been denied`, named by the tool and input of the `tool_use` it
answers. The command is shown by its first line, cut at 120 characters, so a heredoc or a token
further on never reaches a notification, the tick's output, or the record. The gate records each
tool once in its state folder, `denied.json`, with the command, the session, and when; for a tool
not yet recorded, and with `notify` on, it sends one notification: `session <id> was denied
<tool> (<command>): allow it in the gate's allowlist or [agents.sandbox], or leave it denied`,
with or without `app_id`, since no GitHub mention carries it. A later denial of a recorded tool
sends nothing. A failed send is tried again next tick. The denial changes nothing else: the
session's end, its hand, and the gate's launches are as they would be without it.

**`shipmill status` and the watch name the pause.** `shipmill status`, `shipmill status --item N`
and `watch_state.py` show a host pause as the `GATE_PAUSED` row spec 089 gives a credential's,
`GATE_PAUSED github_limit until <time>` or `GATE_PAUSED disk until <floor> free`, its detail
naming the session, and for `disk` the fix naming the folder.

## Acceptance criteria

- S-095-1: A headless session whose last `result` has `is_error: false` and that spec 089 reads neither `limit` nor `auth` ends `github_limit` when a failed tool result in its log's tail reads GitHub's rate limit or S-095-9 reads it `github_limit`, and otherwise, unless S-095-9 reads it `no_github`, `disk` when one reads `No space left on device` and `error` when one reads a network failure, in that order; a session whose failed tool results read none of these, and that S-095-9 doesn't read `no_github`, ends `ok`, and a denied permission, listed in `permission_denials` or read in a failed tool result, changes no end, save S-095-9's (D-147)
- S-095-2: `handed.json` records `github_limit` and `disk` as `ended`, and `watch_state.py` reads them; a hand whose session ended one of them drops on the tick that records the end, is never marked idle, adds no death toward `DEAD_STREAK`, and adds no end to the item's run of `error` ends
- S-095-3: A `github_limit` end writes `$XDG_STATE_HOME/shipmill/host/github_limit.json` holding the cause, the session, when, and `resets_at`, the latest reset of a `core` or `graphql` resource `gh api rate_limit` shows spent; a `disk` end writes `host/disk.json` holding the cause, the session, and when
- S-095-4: While a host pause holds, a tick of any gate on the host starts no session, reads `PAUSED` naming the cause and its end, and counts no attempt against any item
- S-095-5: While a `github_limit` pause holds, each tick runs `gh api rate_limit` and the first tick whose `core` and `graphql` both show some remaining lifts it; when the probe fails or can't be read, it lifts at `resets_at`, or one hour after the end without one
- S-095-6: While a `disk` pause holds, each tick reads the free space of the file system holding the gate's checkout and the first tick at or above `DISK_FLOOR` (2 GiB) lifts it; PAUSED, and the `gate` check of `shipmill factory` and `shipmill status`, name the free space, the floor, and the folder
- S-095-7: Once a headless session ended with a `result`, whatever its end, each tool it was denied and not yet recorded is recorded once in the gate's `denied.json` with its command's first line cut at 120 characters, the session, and when, and the tick prints `recorded denied: session <id> was denied <tool> (<command>): ...` for it; a later denial of a recorded tool is neither recorded again nor printed, and the session's end, its hand, and the tick's launch are as they would be without the denial. Its notification part (one notification per tool not yet recorded with `notify` on, with or without `app_id`, a failed send tried again next tick) is replaced by D-161 (#2487): no notification is sent and `notified` stays null
- S-095-8: `shipmill status`, `shipmill status --item N`, and `watch_state.py` print `GATE_PAUSED` with `github_limit` or `disk` and its end while a host pause holds
- S-095-9: A headless session that spec 089 reads neither `limit` nor `auth` and whose log's tail holds no failed tool result reading GitHub's rate limit, whose whole log holds at least one Bash `tool_use` running `gh` or `shipmill gh` (through `uvx` too) and no such call whose tool result succeeded, is read after S-095-1's `github_limit` cause and before its `disk` and `error` causes: a session whose failed GitHub calls read GitHub's rate limit keeps ending `github_limit`, the failed results of its GitHub calls read in the whole log, not only the tail, and pauses the host as S-095-3 to S-095-5 say; every other such session ends `no_github`; a session with no GitHub call, or with one that succeeded anywhere in its log, keeps the end S-095-1 gives it; `handed.json` records `no_github`, and `shipmill status`, `shipmill queue`, the tick, and `shipmill history` name it as a dead end with its fix (D-147)

## Out of scope

- Reading GitHub as the App so the maintainer's budget stops running out under the gate's ticks: spec 093 (#1622)
- Waking an idle subject that waits on something: spec 092 (#1621)
- A configurable disk floor, and holding sessions back before the limit or the disk runs out
- Asking about a denied tool on GitHub (an issue or a comment) rather than by the gate's notification
- Interactive sessions' ends: they leave no log, as spec 089 says

## Decisions relied on

- D-17
- D-100
- D-112
- D-147 (supersedes D-134, which superseded D-113)

## Issues

- shipmill/shipmill#1644: S-095-1, S-095-2, S-095-3, S-095-4, S-095-5, S-095-6, S-095-7, S-095-8
- shipmill/shipmill#2090: S-095-9

## Verification

Checked on the build's pull request beside the tests `specs.py coverage --spec 095` lists. The classifier reads the tool results Claude Code writes in stream-json (`user` events' `tool_result` blocks and the result's `permission_denials`); a malformed one fails the tick, as spec 089's events do.

- S-095-1: each cause from a failed tool result, the order github_limit, disk, network, spec 089's ends first, the same words in a result that didn't fail or in the assistant's text read as no cause, a denied permission (listed or in a failed tool result) leaving the session ok, and a malformed tool result or denial failing fast, in `tests/test_gate_outside_ends.py`
- S-095-2: the two ends saved and loaded in `handed.json` and read by `watch_state.py`, their hands dropped with no error run kept, and a session that was denied tools keeping its ok hand and not being handed again past `DEAD_STREAK` ticks on an unchanged subject, in `tests/test_gate_outside_ends.py`
- S-095-3: the host folder under `XDG_STATE_HOME`, a github_limit record with the spent resource's reset, a disk record, the rate read from `gh api rate_limit`'s JSON, and a file shipmill doesn't write refused, in `tests/test_gate_outside_ends.py`
- S-095-4: PAUSED on every tick of a gate that never launched, and no attempt counted past `DEAD_STREAK` github_limit ends, in `tests/test_gate_outside_ends.py`
- S-095-5: the probe holding the pause until it shows room, and an unread probe lifting it at its reset or an hour after the end, in `tests/test_gate_outside_ends.py`
- S-095-6: a disk pause holding below 2 GiB and lifting at it, its PAUSED naming the free space, the floor, and the folder, and `shipmill status` reading it as waiting on you with its fix, in `tests/test_gate_outside_ends.py`
- S-095-7: as amended by D-161 (#2487), each denied tool recorded once with a `recorded denied` line naming the session, the tool, and the command, from an ok session and from a dead one, a tool-result denial named by its `tool_use`, the command's first line cut at 120 characters, a recorded tool neither recorded again nor printed, and the session's end and the tick's launch unchanged, in `tests/test_gate_outside_ends.py`; before it, the notification, its retry, and notify off were checked by tests #2487 removed
- S-095-8: `watch_state.py`'s GATE_PAUSED rows for github_limit and disk, a lifted one giving none, and `shipmill status` and `--item` naming the host's pause, in `tests/test_gate_outside_ends.py`
- S-095-9: a session whose every gh, shipmill gh, or uvx shipmill gh call (`--from` too, gh by its path, behind `env` or `timeout`) was refused or failed ending no_github, out of the log's tail too and before S-095-1's disk and error causes, whatever its result says; one whose failed GitHub results read GitHub's rate limit, in the tail or out of it and with a failed result too, ending github_limit and pausing the host; one GitHub call that succeeded anywhere, a GitHub call with no result, no GitHub call (gh quoted in another command or in a heredoc's body included), and spec 089's limit and auth keeping their ends; the tick reading SESSION_DEAD with the dead end's fix and `history` showing it; `shipmill status` keeping that fix; and `watch_state.py`'s GATE_NO_GITHUB row naming the item, which `status --item` and `queue` hold as needs attention, in `tests/test_gate_outside_ends.py`
