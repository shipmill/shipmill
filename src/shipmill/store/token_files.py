"""The files `domain.gate.kept_tokens.KeptTokens` asks for: the App's cached tokens and a person's stored
login, which a command gives `forge`"""

from pathlib import Path

from shipmill.domain.gate.app_tokens import AppToken, ProductToken
from shipmill.domain.gate.person_token import UserToken
from shipmill.store import app_files, person_files


class TokenFiles:
    """Each token in its own file on this host, mode 0600"""

    def load_token(self, path: Path) -> AppToken | None:
        return app_files.load_token(path)

    def save_token(self, path: Path, token: AppToken) -> None:
        app_files.save_token(path, token)

    def load_product_token(self, path: Path) -> ProductToken | None:
        return app_files.load_product_token(path)

    def save_product_token(self, path: Path, token: ProductToken) -> None:
        app_files.save_product_token(path, token)

    def load_user_token(self, path: Path) -> UserToken | None:
        try:
            return person_files.load_user_token(path)
        except FileNotFoundError:
            return None

    def save_user_token(self, home: Path, token: UserToken) -> Path:
        return person_files.save_user_token(home, token)

    def drop_user_token(self, path: Path) -> None:
        path.unlink(missing_ok=True)
