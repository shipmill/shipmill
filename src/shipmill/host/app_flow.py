"""GitHub's manifest flow on this host (spec 006): the review page on 127.0.0.1, and the one callback that brings
the new App's code"""

import html
import json
import secrets
import threading
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_plan import ASKED, HOMEPAGE, Plan, page

FLOW_SECONDS = 600  # how long the create step waits for a person


def manifest(p: Plan, redirect: str) -> dict[str, object]:
    """S-006-9: exactly the permissions the gate checks, and the optional ones (D-77), no webhook"""
    return {
        "name": p.name,
        "url": HOMEPAGE,
        "description": "Gated Claude Code sessions started by shipmill gate",
        "public": p.public,
        "redirect_url": redirect,
        "hook_attributes": {"url": "https://example.invalid/shipmill-no-webhook", "active": False},
        "default_permissions": {perm.key: perm.access.value for perm in ASKED},
        "default_events": [],
    }


def new_app_url(p: Plan, state: str) -> str:
    base = (
        f"https://github.com/organizations/{p.owner.login}/settings/apps/new"
        if p.owner.is_org
        else "https://github.com/settings/apps/new"
    )
    return f"{base}?state={urllib.parse.quote(state)}"


@dataclass
class _Flow:
    """The one-callback server's state"""

    form: str
    state: str
    code: str | None = None
    done: threading.Event = field(default_factory=threading.Event)


def _handler(flow: _Flow) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _page(self, status: int, body: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            style = "font:16px system-ui,sans-serif;margin:2em"
            self.wfile.write(f"<!doctype html><meta charset=utf-8><body style='{style}'>{body}".encode())

        def do_GET(self) -> None:
            url = urllib.parse.urlparse(self.path)
            if url.path == "/":
                self._page(200, flow.form)
                return
            if url.path == "/callback":
                query = urllib.parse.parse_qs(url.query)
                if query.get("state") != [flow.state] or not query.get("code"):
                    self._page(400, "This callback isn't from the App shipmill asked for; nothing was saved.")
                    return
                flow.code = query["code"][0]
                self._page(200, "GitHub created the App. Return to the terminal to install it.")
                flow.done.set()
                return
            self._page(404, "Not found")

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def create(p: Plan, browser: Callable[[str], None], seconds: float = FLOW_SECONDS) -> str:
    """S-006-9, S-006-10, S-006-12, S-006-18: serve the review page on 127.0.0.1, wait for
    GitHub's callback, and return its code"""
    state = secrets.token_urlsafe(24)
    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = server.server_address[1]
    body = html.escape(json.dumps(manifest(p, f"http://127.0.0.1:{port}/callback")), quote=True)
    action = html.escape(new_app_url(p, state), quote=True)
    form = page(p, action, body)
    flow = _Flow(form, state)
    server.RequestHandlerClass = _handler(flow)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        browser(f"http://127.0.0.1:{port}/")
        if not flow.done.wait(seconds) or flow.code is None:
            raise ShipmillError(f"no App was created: GitHub didn't call back within {int(seconds // 60)} minutes")
        return flow.code
    finally:
        server.shutdown()
        server.server_close()
