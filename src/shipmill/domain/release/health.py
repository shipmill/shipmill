"""An environment's health check: what its URL answers, whether that is healthy, and the part of the answer an
incident may quote. `forge.health_http` makes the request"""

import json
import re
from dataclasses import dataclass
from typing import Protocol

from shipmill.domain.release.version import Version

HEALTH_TIMEOUT = 10.0  # seconds
BODY_LIMIT = 64 * 1024  # bytes of a health answer read
_EXCERPT_LIMIT = 300  # characters of a failing health body an incident quotes


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    body: str
    seconds: float  # from the request to the end of the body


class Unreachable(Exception):
    """The health URL gave no HTTP answer: refused, timed out, or a broken response"""


class Http(Protocol):
    def get(self, url: str, timeout: float, limit: int = BODY_LIMIT) -> HttpResponse:
        """GET the URL with no body, cookie, or credential, reading up to limit bytes of the
        answer; raises Unreachable when no HTTP answer comes back"""
        ...


@dataclass(frozen=True, slots=True)
class Probe:
    healthy: bool
    detail: str
    excerpt: str = ""  # the start of the body, on one line, for an incident to quote


_REDACTED = "[redacted]"
_SECRET_VALUE = re.compile(  # the value after a key that names a secret: "password": "x", token=x
    r"""(?i)(["']?[\w-]*(?:passw|pwd|secret|token|api[_-]?key|auth|cookie|session|credential)[\w-]*["']?"""
    r"""\s*[:=]\s*)(?!(?:bearer|basic)\s)("[^"]*"|'[^']*'|[^\s,;&}]+)"""  # a header's scheme: _BEARER's
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[^\s\"',;}]+")
_URL_USER = re.compile(r"(\w+://)[^/\s@]+@")  # credentials in a URL the body names
_OPAQUE = re.compile(r"(?<![\w+/=.-])(?=[\w+/=.-]*\d)(?=[\w+/=.-]*[A-Za-z])[\w+/=.-]{32,}")  # a key or hash


def _redacted(match: re.Match[str]) -> str:
    value = match[2]
    quote = value[0] if value[0] in "\"'" else ""
    return f"{match[1]}{quote}{_REDACTED}{quote}"


def excerpt(body: str) -> str:
    """The start of a health body on one line, capped, with no backticks to break a code span
    and nothing that looks like a secret: a secret key's value, a bearer token, a URL's
    credentials, or a long opaque string (an incident is an issue anyone with read sees)"""
    flat = " ".join(body.split()).replace("`", "'")
    flat = _SECRET_VALUE.sub(_redacted, flat)
    flat = _BEARER.sub(lambda m: f"{m[1]} {_REDACTED}", flat)
    flat = _URL_USER.sub(lambda m: f"{m[1]}{_REDACTED}@", flat)
    flat = _OPAQUE.sub(_REDACTED, flat)
    return flat if len(flat) <= _EXCERPT_LIMIT else flat[: _EXCERPT_LIMIT - 3] + "..."


def probe(http: Http, url: str, deployed: Version | None) -> Probe:
    """Check the health URL; deployed None (a push environment's commit, spec 125) has no
    release version for a JSON body's `version` to name, so that is not compared"""
    try:
        answer = http.get(url, HEALTH_TIMEOUT)
    except Unreachable as exc:
        return Probe(False, f"unreachable: {exc}")
    quoted = excerpt(answer.body)
    if not 200 <= answer.status < 300:
        return Probe(False, f"HTTP {answer.status}", quoted)
    if answer.seconds > HEALTH_TIMEOUT:
        return Probe(False, f"answered in {answer.seconds:.1f} s, over {HEALTH_TIMEOUT:.0f} s", quoted)
    named = named_version(answer.body)
    if deployed is None:
        return Probe(True, f"HTTP {answer.status}", quoted)
    if named is not None and named not in (str(deployed), deployed.tag):
        return Probe(False, f"answers version {named}, but {deployed.tag} is deployed", quoted)
    return Probe(True, f"HTTP {answer.status}" + (f", version {named}" if named else ""), quoted)


def named_version(body: str) -> str | None:
    """The version a health body names: a JSON object's top-level string `version`; any
    other body, one Python can't read included, names none"""
    try:
        found = json.loads(body)
    except ValueError, RecursionError:  # JSONDecodeError, an integer past Python's digit limit, or deep nesting
        return None
    if isinstance(found, dict) and isinstance(found.get("version"), str):
        return str(found["version"])
    return None
