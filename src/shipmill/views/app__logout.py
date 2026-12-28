"""`app-logout`'s view: what became of the token, exit 1 when GitHub didn't revoke it"""

from shipmill.commands.app__logout import LoggedOut
from shipmill.views.base import Exits, View


def lines(found: LoggedOut, asked: tuple[str, ...]) -> list[str]:
    if found.why is not None:
        return [found.why]
    return [f"deleted and revoked the user access token of `@{found.login}` for the App {found.app_id}"]


VIEWS = (
    View(
        LoggedOut,
        text=("login", "app_id", "revoked", "why"),
        exception=lines,
        exits=Exits("revoked", {True: 0, False: 1}),
    ),
)
