"""The GET of an environment's health address or of a probe's: no body, cookie or credential, and a capped read"""

import http.client
import time
import urllib.error
import urllib.request

from shipmill.domain.release.health import BODY_LIMIT, HttpResponse, Unreachable


class UrllibHttp:
    def get(self, url: str, timeout: float, limit: int = BODY_LIMIT) -> HttpResponse:
        request = urllib.request.Request(url, headers={"User-Agent": "shipmill-operate"})
        start = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                body = answer.read(limit)
                status = int(answer.status)
        except urllib.error.HTTPError as exc:  # 4xx and 5xx: an answer, not a broken connection
            try:
                body = exc.read(limit) if exc.fp is not None else b""
            except OSError, http.client.HTTPException:  # the status is the answer; its body is a bonus
                body = b""
            return HttpResponse(exc.code, body.decode(errors="replace"), time.monotonic() - start)
        except (OSError, http.client.HTTPException) as exc:  # URLError and timeouts are OSErrors
            raise Unreachable(str(getattr(exc, "reason", exc))) from exc
        return HttpResponse(status, body.decode(errors="replace"), time.monotonic() - start)
