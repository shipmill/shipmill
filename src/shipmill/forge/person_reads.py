"""A person's read commands read as the App (spec 112): with the checkout's `[agents] app_id`, `status`,
`queue` without --fleet, `goals report` and `product plans` give each GitHub read the App's read token
(spec 093's, with the key a session uses: SHIPMILL_APP_KEY, else the default path) in that read's own
environment, never in os.environ. A mint that fails with a shipmill error reads as the host"""

import datetime as dt
import os
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY
from shipmill.domain.gate.bucket import Bucket
from shipmill.domain.gate.gate_records import Reader, ReadsAs
from shipmill.domain.gate.kept_tokens import KeptTokens
from shipmill.forge.app_api import Api, UrllibApi
from shipmill.forge.budget import SHIMS, Priority, write_shim
from shipmill.forge.tick_read import TickReads, no_state, reads_line, settle
from shipmill.forge.writer import say_refused
from shipmill.host.app_key import Openssl, Signer
from shipmill.host.checkout import gh_identity


@dataclass(frozen=True, slots=True)
class PersonReads:
    """Whose a command's reads are: the environment each runs with, None for this process's own as
    the host, and the one line that says it on stderr (S-112-20), None without an App. No repr
    shows the token"""

    env: Mapping[str, str] | None
    line: str | None

    def __repr__(self) -> str:
        return f"PersonReads(line={self.line!r})"


def bucket(top: Path, repo: str, found: ReadsAs) -> str:
    """S-155-3: the bucket of the App's read token, its installation on the repo's owner; the
    host's when the reads aren't the App's"""
    return Bucket.of_gate(gh_identity(top).app_id if found.identity is Reader.APP else None, repo).name


def shim(top: Path, repo: str, state: Path, environ: Mapping[str, str], found: ReadsAs) -> Path | None:
    """#2801 (D-124, S-114-3): the `gh` shim, first on the reads' PATH as the tick's is, so every gh
    read the command and its scripts run goes through spec 114's budget at `report` priority on the
    App's installation; none as the host, whose login is the person's own and whose reads keep their
    environment (S-112-21), and none without gh. Kept apart from the tick's, whose priority is
    `tick`, in the checkout's state folder"""
    if found.identity is not Reader.APP:
        return None
    path = environ.get("PATH", "")
    real = shutil.which("gh", path=os.pathsep.join(p for p in path.split(os.pathsep) if SHIMS not in Path(p).parts))
    if real is None:
        return None
    named = Bucket.of_gate(gh_identity(top).app_id, repo)
    folder = state / SHIMS / Priority.REPORT.value / named.name
    return write_shim(folder, Path(sys.executable), Path(real), named, Priority.REPORT)


def _warn(top: Path) -> None:
    """A read goes on past a key of [agents] no release knew, and says so (D-247)"""
    try:
        unknown = gh_identity(top).unknown
    except ShipmillError:  # the reads then go as the host, and their line says why
        return
    for key in unknown:
        say_refused(key)


def settled(
    top: Path,
    repo: str,
    state: Path | None,
    environ: Mapping[str, str],
    home: Path,
    kept: KeptTokens,
    api: Api | None = None,
    signer: Signer | None = None,
) -> PersonReads:
    """Whose the reads are, settled once per command before any read. state is the checkout's state
    folder, which keeps the read token; None outside git, where the host reads"""
    _warn(top)
    if state is None:
        why = f"{top} is not a git checkout, so it has no state folder for the read token"
        reads = TickReads(no_state(top, why), environ, None, partial(bucket, top, repo))
    else:
        named = environ.get(APP_KEY, "")
        key = Path(named).expanduser() if named else None
        clock = partial(dt.datetime.now, dt.UTC)
        settling = settle(
            top, repo, state, key, home, clock, signer or Openssl(), api or UrllibApi(), kept, write=True, reuse=True
        )
        reads = TickReads(settling, environ, partial(shim, top, repo, state, environ), partial(bucket, top, repo))
    env = reads.env()
    found = reads.reads_as
    if found is None:
        raise ShipmillError("the read command's reads were never settled")
    return PersonReads(env, reads_line(found, gh_identity(top).app_id if found.identity is Reader.APP else None))
