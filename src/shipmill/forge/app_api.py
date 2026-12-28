"""GitHub's REST API as the App calls it (spec 004): the App's JWT, an answer and its failures, each naming
its fix (spec 048). A message quotes an error's body, never a token's answer"""

import base64
import binascii
import datetime as dt
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AuthFailure
from shipmill.forge.gh_output import LIMIT_SAID
from shipmill.host.app_key import Signer

API = "https://api.github.com"


TIMEOUT = 30.0  # seconds a GitHub API call may take


ISSUED_BEFORE = dt.timedelta(seconds=60)  # iat: allows for a host clock ahead of GitHub's


VALID_FOR = dt.timedelta(minutes=9)  # exp: GitHub refuses a JWT valid longer than 10 minutes


_BODY_LIMIT = 1 << 20
PAGE = 100  # the items of one page of a list


Clock = Callable[[], dt.datetime]  # read when a JWT is signed, so a long tick never signs with its start (#694)


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    body: str


class Api(Protocol):
    def get(self, path: str, token: str | None) -> Answer:
        """GET api.github.com's path with the token as a bearer, or anonymously with None; an
        error status is an Answer"""
        ...

    def post(self, path: str, token: str, body: Mapping[str, object]) -> Answer:
        """POST body as JSON to api.github.com's path with the token as a bearer; an error
        status is an Answer"""
        ...


class UrllibApi:
    def get(self, path: str, token: str | None) -> Answer:
        return self._send("GET", path, token, None)

    def post(self, path: str, token: str, body: Mapping[str, object]) -> Answer:
        return self._send("POST", path, token, json.dumps(body).encode())

    def _send(self, method: str, path: str, token: str | None, data: bytes | None) -> Answer:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "shipmill-gate",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(API + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
                return Answer(int(answer.status), answer.read(_BODY_LIMIT).decode(errors="replace"))
        except urllib.error.HTTPError as exc:  # 4xx and 5xx: an answer to report
            body = exc.read(_BODY_LIMIT) if exc.fp is not None else b""
            return Answer(exc.code, body.decode(errors="replace"))
        except (OSError, http.client.HTTPException) as exc:  # URLError and timeouts are OSErrors
            reason = getattr(exc, "reason", exc)
            raise ShipmillError(f"GitHub's API is unreachable for {method} {path}: {reason}") from None


class JwtRefused(AuthFailure):
    """GitHub answered 401 to the App's JWT"""


GITHUB_STATUS = "https://www.githubstatus.com"


UNAVAILABLE_FIX = f"wait for GitHub ({GITHUB_STATUS}): nothing here needs repair, the next tick tries again"


def unavailable(status: int) -> bool:
    """A 5xx: GitHub's own failure, which no repair on this side fixes (#981)"""
    return 500 <= status <= 599


class GitHubUnavailable(AuthFailure):
    """GitHub answered a call with a 5xx (#981): its problem names the call and the status,
    never the body; its fix is to wait for GitHub, since the next tick tries again. The
    message stays the one the error read before, for a caller that prints it"""

    def __init__(self, method: str, path: str, status: int, message: str | None = None) -> None:
        if not unavailable(status):
            raise ValueError(f"GitHub is unavailable only on a 5xx, not {status}")
        super().__init__(f"GitHub is unavailable ({method} {path} answered {status})", UNAVAILABLE_FIX, message)
        self.method = method
        self.path = path
        self.status = status


RATE_LIMITED_FIX = "wait for GitHub's rate limit to reset: nothing here needs repair, the next tick tries again"


def rate_limited(answer: Answer) -> bool:
    """A 403 or 429 whose body says GitHub's rate limit was exceeded, primary or secondary
    (#1034): a limit that resets, which no repair on this side fixes. A 403 saying anything
    else is a refusal, read as before"""
    return answer.status in (403, 429) and LIMIT_SAID.search(answer.body) is not None


class RateLimited(AuthFailure):
    """GitHub rate-limited a call (#1034): its problem names the call and the status, never the
    body; its fix is to wait, since the next tick tries again. The message stays the one the
    error read before, for a caller that prints it"""

    def __init__(self, method: str, path: str, answer: Answer, message: str | None = None) -> None:
        if not rate_limited(answer):
            raise ValueError(f"GitHub rate-limited a call only on a 403 or 429 saying so, not {answer.status}")
        problem = f"GitHub rate-limited the call ({method} {path} answered {answer.status})"
        super().__init__(problem, RATE_LIMITED_FIX, message)
        self.method = method
        self.path = path
        self.status = answer.status


def read_json(answer: Answer, path: str, method: str = "GET") -> dict[str, Any]:
    """The answer's JSON object; the message never quotes the body, which may hold a token"""
    try:
        data = json.loads(answer.body)
    except json.JSONDecodeError:
        raise ShipmillError(f"{method} {path} answered {answer.status} without JSON") from None
    if not isinstance(data, dict):
        raise ShipmillError(f"{method} {path} answered {answer.status} with JSON that is not an object")
    return data


def ok_json(answer: Answer, path: str, app_id: int, method: str = "GET", status: int = 200) -> dict[str, Any]:
    """The JSON of an answer with the expected status; an error answer's body, which is only
    ever GitHub's message, is quoted"""
    if answer.status == status:
        return read_json(answer, path, method)
    message = answer.body.strip()[:300]
    said = f"{method} {path} for app_id {app_id} answered {answer.status}: {message}"
    if unavailable(answer.status):
        raise GitHubUnavailable(method, path, answer.status, said)
    if rate_limited(answer):
        raise RateLimited(method, path, answer, said)
    if answer.status == 401:
        problem = f"GitHub refused the JWT for app_id {app_id} ({method} {path}: 401 {message})"
        raise JwtRefused(
            problem,
            f"set the host's clock (`sntp -sS time.apple.com`), or use App {app_id}'s own private key",
            f"{problem}; check that the private key is App {app_id}'s and the host's clock is right",
        )
    raise ShipmillError(said)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def jwt(app_id: int, key: Path, now: dt.datetime, signer: Signer) -> str:
    """An RS256 App JWT, issued 60 seconds before now and valid until 9 minutes after it"""
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iat": int((now - ISSUED_BEFORE).timestamp()),
        "exp": int((now + VALID_FOR).timestamp()),
        "iss": app_id,
    }
    signing = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}"
    return f"{signing}.{_b64(signer.sign(key, signing.encode('ascii')))}"


def contents(repo: str, file: str, token: str, api: Api) -> str | None:
    """A file's text on repo's default branch, read with an installation token (spec 038's
    doctor reads a component's config with the product token); None when GitHub has no such
    file. No message quotes the token"""
    path = f"/repos/{repo}/contents/{urllib.parse.quote(file)}"
    answer = api.get(path, token)
    if answer.status == 404:
        return None
    if answer.status != 200:
        raise ShipmillError(f"GET {path} answered {answer.status}: {answer.body.strip()[:300]}")
    data = read_json(answer, path)
    content = data.get("content")
    if data.get("type") != "file" or data.get("encoding") != "base64" or not isinstance(content, str):
        raise ShipmillError(f"GET {path} gave no file's base64 content")
    try:
        return base64.b64decode(content).decode("utf-8")
    except binascii.Error, UnicodeDecodeError:
        raise ShipmillError(f"GET {path} gave content that is not base64 of UTF-8 text") from None


def get_json(api: Api, path: str, token: str | None) -> Any:
    """The JSON of a 200 answer; any other status is refused quoting GitHub's message"""
    answer = api.get(path, token)
    if answer.status != 200:
        raise ShipmillError(f"GET {path} answered {answer.status}: {answer.body.strip()[:300]}")
    try:
        return json.loads(answer.body)
    except json.JSONDecodeError:
        raise ShipmillError(f"GET {path} answered without JSON") from None


def get_pages(api: Api, path: str, token: str) -> list[dict[str, Any]]:
    """Every item of a listed resource, page by page"""
    items: list[dict[str, Any]] = []
    sep = "&" if "?" in path else "?"
    page = 1
    while True:
        batch = get_json(api, f"{path}{sep}per_page={PAGE}&page={page}", token)
        if not isinstance(batch, list):
            raise ShipmillError(f"GET {path} gave no list")
        items += [b for b in batch if isinstance(b, dict)]
        if len(batch) < PAGE:
            return items
        page += 1
