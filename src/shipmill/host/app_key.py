"""The App's private key on this host (spec 004): whether it is there, readable by its owner alone, and the
signature openssl makes with it. No message quotes the key"""

import shutil
import stat
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from shipmill import cli_command
from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import APP_KEY, KeyRefused, default_key

NOT_AVAILABLE = (
    "the App isn't available here, so shipmill writes nothing: a skill hands you its text to post, "
    "and what you post yourself with gh is yours (spec 033)"
)


def require_key(path: Path) -> Path:
    """`shipmill gh`'s key, before any token: a missing one exits 2 with check_key's line and
    spec 033's second; its mode is check_key's to judge when a token is minted"""
    if not path.is_file():
        raise ShipmillError(
            f"no App private key at {path}; download it from the App's settings to that path\n{NOT_AVAILABLE}"
        )
    return path


@dataclass(frozen=True, slots=True)
class Availability:
    """`shipmill app-token --check`'s answer (spec 033): whether the App is available to the
    session, by the delivery hook's own test; the reason names it either way"""

    available: bool
    reason: str


def availability(app_id: int, environ: Mapping[str, str], home: Path) -> Availability:
    """The hook's test and nothing more, for a repo with [agents] app_id: a non-empty
    SHIPMILL_APP_KEY, or a file at the default key path, checked with one stat and never read.
    No token, no network"""
    if environ.get(APP_KEY):
        return Availability(True, f"the App {app_id} is available here: {APP_KEY} is set")
    path = default_key(app_id, home)
    if path.is_file():
        return Availability(True, f"the App {app_id} is available here: its key is at {path}")
    return Availability(False, f"the App {app_id} isn't available here: no key at {path} and no {APP_KEY}")


def check_key(path: Path) -> Path:
    """The key's path once it is a file only its owner can read; its bytes are never read here"""
    if not path.is_file():
        problem = f"no App private key at {path}"
        fix = f"download the App's private key to {path}, or create an App with `{cli_command()} app-create`"
        raise KeyRefused(problem, fix, f"{problem}; download it from the App's settings to that path")
    if path.stat().st_mode & (stat.S_IRGRP | stat.S_IROTH):
        problem = f"the App private key {path} is readable by group or others"
        raise KeyRefused(problem, f"chmod 600 {path}", f"{problem}; run `chmod 600 {path}`")
    return path


class Signer(Protocol):
    def sign(self, key: Path, data: bytes) -> bytes:
        """data's RSA SHA-256 signature with the key"""
        ...


class Openssl:
    def __init__(self, command: str = "openssl") -> None:
        self.command = command

    def sign(self, key: Path, data: bytes) -> bytes:
        binary = shutil.which(self.command)
        if binary is None:
            raise ShipmillError(f"{self.command} not found; the App's JWT is signed with `openssl dgst -sha256 -sign`")
        proc = subprocess.run(
            [binary, "dgst", "-sha256", "-sign", str(key)], input=data, capture_output=True, check=False
        )
        if proc.returncode != 0 or not proc.stdout:
            detail = proc.stderr.decode(errors="replace").strip()[:300]
            raise ShipmillError(f"openssl could not sign with the App private key {key}: {detail}")
        return proc.stdout
