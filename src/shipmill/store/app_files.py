"""The App's tokens and bot ids in the gate's state folder and the cache (specs 004, 012, 038, 065 and 093),
each token's file made with mode 0600. No message quotes a file that holds a token"""

import json
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_tokens import CACHE, AppToken, ProductToken, expiry, repo_name
from shipmill.domain.grammar import is_plain_repo


def write_atomic(path: Path, data: bytes, mode: int) -> None:
    """Write path through a sibling created with mode (never wider, so no chmod follows) and
    renamed over it, so a reader sees the old file or the new one, never part of one"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    done = False
    try:
        with os.fdopen(descriptor, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
        done = True
    finally:
        if not done:
            temporary.unlink(missing_ok=True)


def cache_outside(repo: str, environ: Mapping[str, str], home: Path) -> Path:
    """Spec 012: the token cache with no git checkout, `$XDG_CACHE_HOME/shipmill/<owner>/<repo>/`
    (`~/.cache` when XDG_CACHE_HOME is unset or empty). Each part of the repo is one plain
    folder name, so the path never leaves the cache folder"""
    name = repo_name(repo)
    owner = repo.partition("/")[0]
    if not is_plain_repo(repo):
        raise ShipmillError(f"the repo is owner/name of letters, digits, '.', '-', or '_'; got {repo!r}")
    base = environ.get("XDG_CACHE_HOME", "")
    folder = Path(base) if base else home / ".cache"
    if not folder.is_absolute():
        raise ShipmillError(f"XDG_CACHE_HOME must be an absolute path, got {base!r}")
    return folder / "shipmill" / owner / name / CACHE


def _malformed(path: Path, reason: str) -> ShipmillError:
    return ShipmillError(f"the App token cache {path} is malformed ({reason}); delete it to mint a new token")


def load_token(path: Path) -> AppToken | None:
    """The cached token, or None when there is no cache; a malformed one raises naming it.
    No message quotes the file, which holds the token"""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_bytes())
    except json.JSONDecodeError, UnicodeDecodeError:
        raise _malformed(path, "not JSON") from None
    if not isinstance(data, dict):
        raise _malformed(path, "not a JSON object")
    value, repo, app_id = data.get("token"), data.get("repository"), data.get("app_id")
    if not isinstance(value, str) or not value:
        raise _malformed(path, "token is not a non-empty string")
    if not isinstance(repo, str) or not repo:
        raise _malformed(path, "repository is not a non-empty string")
    if not isinstance(app_id, int) or isinstance(app_id, bool):
        raise _malformed(path, "app_id is not an integer")
    expires = expiry(data.get("expires_at"))
    if expires is None:
        raise _malformed(path, "expires_at is not an ISO time with an offset")
    return AppToken(value, expires, repo, app_id)


def save_token(path: Path, token: AppToken) -> None:
    """Cache the token with mode 0600; two helpers minting at once each write a whole, valid
    token, and the later rename wins"""
    record = {
        "app_id": token.app_id,
        "repository": token.repo,
        "expires_at": token.expires.isoformat(),
        "token": token.value,
    }
    write_atomic(path, (json.dumps(record, indent=2) + "\n").encode(), 0o600)


def load_product_token(path: Path) -> ProductToken | None:
    """The cached product token, or None when there is none; a malformed one raises naming it.
    No message quotes the file, which holds the token"""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_bytes())
    except json.JSONDecodeError, UnicodeDecodeError:
        raise _malformed(path, "not JSON") from None
    if not isinstance(data, dict):
        raise _malformed(path, "not a JSON object")
    value, repos, app_id = data.get("token"), data.get("repositories"), data.get("app_id")
    if not isinstance(value, str) or not value:
        raise _malformed(path, "token is not a non-empty string")
    if not isinstance(repos, list) or not repos or not all(isinstance(r, str) and is_plain_repo(r) for r in repos):
        raise _malformed(path, "repositories is not a non-empty list of owner/name")
    if not isinstance(app_id, int) or isinstance(app_id, bool):
        raise _malformed(path, "app_id is not an integer")
    expires = expiry(data.get("expires_at"))
    if expires is None:
        raise _malformed(path, "expires_at is not an ISO time with an offset")
    return ProductToken(value, expires, tuple(repos), app_id)


def save_product_token(path: Path, token: ProductToken) -> None:
    """Cache the product token with mode 0600, written whole as `save_token` writes"""
    record = {
        "app_id": token.app_id,
        "repositories": list(token.repos),
        "expires_at": token.expires.isoformat(),
        "token": token.value,
    }
    write_atomic(path, (json.dumps(record, indent=2) + "\n").encode(), 0o600)


@dataclass(frozen=True, slots=True)
class BotIds:
    """#1034: where the App check keeps the bot account's id, and whether it may write there.
    The id never changes for an App, so the check reads it from GitHub once per App and slug;
    the gate writes, while a dry run, status, and factory only read"""

    path: Path
    write: bool

    def _malformed(self, reason: str) -> ShipmillError:
        fix = "delete it, and the next App check reads the id again"
        return ShipmillError(f"the bot id cache {self.path} is malformed ({reason}); {fix}")

    def load(self) -> dict[int, tuple[str, int]]:
        """Each App id's slug and bot id; none when there is no file. Malformed content raises
        naming the file rather than be trusted or silently replaced"""
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_bytes())
        except json.JSONDecodeError, UnicodeDecodeError:
            raise self._malformed("not JSON") from None
        if not isinstance(data, dict):
            raise self._malformed("not a JSON object")
        found = {}
        for key, entry in data.items():
            if not key.isdecimal():
                raise self._malformed(f"key {key!r} is not an App id")
            if not isinstance(entry, dict):
                raise self._malformed(f"entry {key} is not an object")
            slug, number = entry.get("slug"), entry.get("bot_id")
            if not isinstance(slug, str) or not slug:
                raise self._malformed(f"entry {key}'s slug is not a non-empty string")
            if not isinstance(number, int) or isinstance(number, bool) or number < 1:
                raise self._malformed(f"entry {key}'s bot_id is not a positive integer")
            found[int(key)] = (slug, number)
        return found

    def kept(self, slug: str, app_id: int) -> int | None:
        """The cached id when its slug is the App's, else None"""
        cached = self.load().get(app_id)
        return cached[1] if cached is not None and cached[0] == slug else None

    def keep(self, slug: str, app_id: int, number: int) -> None:
        """Write the id GitHub gave back to the file when this may write"""
        if not self.write:
            return
        known = {**self.load(), app_id: (slug, number)}
        record = {str(k): {"slug": s, "bot_id": n} for k, (s, n) in known.items()}
        write_atomic(self.path, (json.dumps(record, indent=2) + "\n").encode(), 0o644)
