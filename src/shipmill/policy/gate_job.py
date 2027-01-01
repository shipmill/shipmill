"""What drives the agents on this host, as the repo's `[agents]` and the gate's launchd job set it: the
facts `store.gate_job` reads and `ops.host_checks` judges, for `status` and `factory` alike (specs 009
and 044). It reads nothing"""

import datetime as dt
import json
import plistlib
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import Identity
from shipmill.domain.gate.credential import Credential
from shipmill.domain.gate.gate_records import (
    Hand,
    PruneRecord,
    TickRecord,
)
from shipmill.domain.gate.plugin_install import GateCli
from shipmill.domain.gate.sweep_writes import Proposals
from shipmill.domain.gate.taken_again import Again
from shipmill.policy.agents import AgentsConfig


@dataclass(frozen=True, slots=True)
class JobFiles:
    """Where the gate's launchd job lives, for the fixes that name it: its plist, its log
    (None without a StandardOutPath), and the uid whose gui domain runs it"""

    plist: Path
    log: Path | None
    uid: int


@dataclass(frozen=True, slots=True)
class Job:
    """The gate's launchd job, as its plist, `launchctl print`, and its log show it"""

    interval: dt.timedelta | None
    loaded: bool
    running: bool
    last_exit: str | None
    last_run: dt.datetime | None  # the log's modification time; None without a log
    last: str | None  # the log's last decision line, or the failure after it
    failed: bool  # last is a failed tick's line
    files: JobFiles
    offline: bool = False  # #848: last is uv's `error:` line for a fetch the network refused


@dataclass(frozen=True, slots=True)
class Gate:
    """What drives the agents: [agents], the job on this host, and the App check's answer"""

    agents: AgentsConfig | None  # None: the config has no [agents]
    mode_set: bool  # [agents] names mode (D-20)
    launchd: bool  # this host runs launchd (a Mac)
    job: Job | None  # None: no launchd job for the repo (or no launchd)
    woke: dt.datetime | None  # when this host last woke from sleep; launchd skips the ticks it slept through
    app: Identity | None  # the App check's identity, with [agents] app_id
    app_error: str | None  # the App check's error, when it failed
    app_key: Path | None  # the key the App check would use, when it isn't on this host
    cli: GateCli | None = None  # the version the gate last ran as, with its fix (S-031-17); None: none recorded
    credential: Credential | None = None  # what its sessions authenticate with (spec 035); None: not read
    home: Path | None = None  # the user's home, where status shortens a path to ~/...
    job_error: str | None = None  # spec 044: the launchd job's read failed, the gate check's error
    cli_error: str | None = None  # spec 044: the gate's own CLI's read failed, the shipmill check's error
    prune: PruneRecord | None = None  # the gate's last prune, from prune.json (spec 045); None: none recorded
    prune_error: str | None = None  # spec 045: prune.json's read failed, the prune check's error
    sessions_error: str | None = None  # #745: watch_state.py --host sessions failed, the sessions check's error
    shipmill_error: str | None = None  # #745: watch_state.py --host shipmill failed, the shipmill check's error
    tick: TickRecord | None = None  # the gate's last real tick, from tick.json (spec 048); None: none recorded
    tick_error: str | None = None  # spec 048: tick.json's read failed, the gate check's error
    upgrades: Proposals | None = None  # the last sweep's config-upgrade proposal, from sweep.json (spec 047)
    sweep_error: str | None = None  # spec 047: sweep.json's read failed, the gate check's error
    hands: Mapping[str, Hand] | None = None  # #4028: what the gate handed out, handed.json's; None: not read
    # #4028: when it takes each again, by the same keys, as `taken_again` says (`host_checks.with_again`)
    again: Mapping[str, Again] = field(default_factory=dict)
    hands_error: str | None = None  # #4028: handed.json's read failed, the gate check's error
    saved_edits: tuple[Path, ...] = ()  # the folders of tracked changes the gate set aside, until deleted (D-251)

    @property
    def login(self) -> str | None:
        """The App bot's login: whose needs-decision questions are the gate's (spec 005)"""
        return None if self.app is None else self.app.login


# a check that fails to run: a gh, git, launchctl, or claude failure, a file it can't read,
# or a malformed answer
CHECK_FAILURES = (
    ShipmillError,
    OSError,
    subprocess.SubprocessError,
    json.JSONDecodeError,
    plistlib.InvalidFileException,
)


def first_line(error: BaseException) -> str:
    lines = str(error).strip().splitlines()
    return lines[0] if lines else type(error).__name__
