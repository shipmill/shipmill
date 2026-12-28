"""`app-login`'s view: whose token was stored, and where"""

from shipmill.commands.app__login import LoginStored
from shipmill.views.base import View


def lines(found: LoginStored, asked: tuple[str, ...]) -> list[str]:
    return [f"stored the user access token of `@{found.login}` for the App {found.app_id} in {found.path}"]


VIEWS = (View(LoginStored, text=("login", "app_id", "path"), exception=lines),)
