"""`app-token`'s views: the token bare, git's credential lines as they are, none included, and `--check`'s line"""

from shipmill.commands.app__token import AppChecked, CredentialLines, TokenPrinted
from shipmill.views.base import View

VIEWS = (
    View(TokenPrinted, bare="token"),
    View(CredentialLines, text=("lines",), exception=lambda found, _: list(found.lines), record="lines"),
    View(AppChecked, bare="reason"),
)
