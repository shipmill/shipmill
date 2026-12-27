"""The App's client secret beside its key (spec 051), which the maintainer puts there: shipmill never writes
it, and no message quotes it"""

import stat
from pathlib import Path

from shipmill.domain.errors import ShipmillError

SECRET_MODE = 0o600  # the widest mode the client secret's file may have


def client_secret_file(app_id: int, home: Path) -> Path:
    """Where the App's client secret lives on this host, beside its key (spec 051): the
    maintainer puts it there, and shipmill never writes it"""
    return home / ".config" / "shipmill" / f"app-{app_id}-client-secret"


def secret_refused(path: Path) -> str | None:
    """Why the client secret's file at path can't be used, by one stat, its bytes never read:
    not a file, a mode wider than 0600, or empty; None when it may be read. The reason names
    the fix and never holds the secret"""
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        return f"the App's client secret {path} is not a file"
    mode = stat.S_IMODE(info.st_mode)
    if mode & ~SECRET_MODE:
        return f"the App's client secret {path} has mode {mode:04o}, wider than 0600; run `chmod 600 {path}`"
    if info.st_size == 0:
        return f"the App's client secret {path} is empty; write the App's client secret into it"
    return None


class SecretRefused(ShipmillError):
    """The App's client secret's file is there but can't be used; the message never holds it"""


def client_secret(app_id: int, home: Path) -> str | None:
    """S-051-8: the App's client secret from its file in home, None when there is none. A file
    wider than 0600, empty, or holding anything but one secret raises SecretRefused"""
    path = client_secret_file(app_id, home)
    if not path.exists():
        return None
    refused = secret_refused(path)
    if refused is not None:
        raise SecretRefused(refused)
    try:
        secret = path.read_bytes().decode("utf-8").strip()
    except UnicodeDecodeError:
        raise SecretRefused(f"the App's client secret {path} is not UTF-8 text") from None
    if not secret:
        raise SecretRefused(f"the App's client secret {path} is empty; write the App's client secret into it")
    if any(c.isspace() for c in secret):
        raise SecretRefused(f"the App's client secret {path} holds more than one word; keep only the secret in it")
    return secret
