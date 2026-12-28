"""What the App's reads ask of the files this host keeps for it: the cached tokens, a person's stored login
and the bot ids. `store.token_files.TokenFiles` and `store.app_files.BotIds` are the files; `forge` takes
them through these, since it never imports `store`"""

from pathlib import Path
from typing import Protocol

from shipmill.domain.gate.app_tokens import AppToken, ProductToken
from shipmill.domain.gate.person_token import UserToken


class KeptTokens(Protocol):
    """The tokens kept on this host, each in its own file, mode 0600"""

    def load_token(self, path: Path) -> AppToken | None:
        """The token cached at path, None with no file; a malformed file raises naming it"""
        ...

    def save_token(self, path: Path, token: AppToken) -> None: ...

    def load_product_token(self, path: Path) -> ProductToken | None:
        """The token over several repos cached at path, None with no file; a malformed file raises naming it"""
        ...

    def save_product_token(self, path: Path, token: ProductToken) -> None: ...

    def load_user_token(self, path: Path) -> UserToken | None:
        """The person's token stored at path, None with no file; a malformed file raises naming it"""
        ...

    def save_user_token(self, home: Path, token: UserToken) -> Path: ...

    def drop_user_token(self, path: Path) -> None:
        """Delete the person's file; none there is no failure"""
        ...


class KeptBotIds(Protocol):
    """The App's bot account id, which never changes, kept so it is read from GitHub once (#1034)"""

    def kept(self, slug: str, app_id: int) -> int | None: ...

    def keep(self, slug: str, app_id: int, number: int) -> None: ...
