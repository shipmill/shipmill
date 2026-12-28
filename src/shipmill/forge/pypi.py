"""What PyPI answers for a release, asked by `land` before it moves the release's references (D-50)"""

import http.client
import urllib.error
import urllib.request

from shipmill.domain.errors import ShipmillError

TIMEOUT = 15.0
"""Seconds PyPI's answer may take"""


def status(url: str, timeout: float = TIMEOUT) -> int:
    """The HTTP status of a GET of the URL; a ShipmillError when no answer comes back"""
    request = urllib.request.Request(url, headers={"User-Agent": "shipmill"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return int(answer.status)
    except urllib.error.HTTPError as exc:  # 4xx and 5xx: an answer, not a broken connection
        return exc.code
    except (OSError, http.client.HTTPException) as exc:  # URLError and timeouts are OSErrors
        raise ShipmillError(f"{url}: {getattr(exc, 'reason', exc)}") from None
