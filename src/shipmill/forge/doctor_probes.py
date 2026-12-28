"""What `doctor` asks GitHub with an App's key on this host, each a check made as the gate makes it. A probe
answers None when the key isn't on the host: no path passed, and none at the default one. A key's bytes are
never read here, and a token goes to GitHub alone: none is printed, and none is written to disk"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from shipmill.domain.gate.app_identity import Installation, TrustRead, default_key
from shipmill.domain.gate.app_permissions import PRODUCT_PERMISSIONS
from shipmill.domain.gate.app_tokens import ProductToken
from shipmill.forge.app_api import Api, Clock, contents, jwt
from shipmill.forge.app_coverage import Checked, check
from shipmill.forge.app_installation import installation
from shipmill.forge.app_tokens import mint_product, mint_tick
from shipmill.host.app_key import Signer, check_key
from shipmill.policy.requires import FILE


@dataclass(frozen=True, slots=True)
class ProductReads:
    """The reads of a product's home: the installation check `app-token --product` makes, and the listed
    repositories' configs, read with one product token per owner. The token is minted anew and kept in this
    process alone, since `doctor` writes nothing in the gate's state folder (S-175-25)"""

    app_id: int
    key: Path
    signer: Signer
    api: Api
    clock: Clock
    _minted: dict[tuple[str, ...], ProductToken] = field(default_factory=dict)

    def installed(self, repo: str) -> None:
        bearer = jwt(self.app_id, check_key(self.key), self.clock(), self.signer)
        installation(self.app_id, repo, bearer, self.api, PRODUCT_PERMISSIONS)

    def config(self, repos: tuple[str, ...], repo: str) -> str | None:
        token = self._minted.get(repos)
        if token is None:
            token = mint_product(self.app_id, repos, self.key, self.clock(), self.signer, self.api)
            self._minted[repos] = token
        return contents(repo, FILE, token.value, self.api)


@dataclass(frozen=True, slots=True)
class AppProbes:
    """The probes of one host: key is the path passed, None for the App's default one under home"""

    key: Path | None
    home: Path
    signer: Signer
    api: Api
    clock: Clock

    def _key(self, app_id: int) -> Path | None:
        if self.key is not None:
            return self.key
        path = default_key(app_id, self.home)
        return path if path.exists() else None

    def product(self, app_id: int) -> ProductReads | None:
        """A key that others can read raises here at once, never as a row per repository"""
        path = self._key(app_id)
        return None if path is None else ProductReads(app_id, check_key(path), self.signer, self.api, self.clock)

    def session_app(self, app_id: int, repo: str) -> Installation | None:
        """The App's installation on the repo, nothing minted (D-77)"""
        path = self._key(app_id)
        if path is None:
            return None
        return installation(app_id, repo, jwt(app_id, check_key(path), self.clock(), self.signer), self.api)

    def identity(self, app_id: int, repo: str) -> Checked | None:
        """S-082-10: the App's read of the repo, as `app-install --check` makes it"""
        path = self._key(app_id)
        return None if path is None else check(app_id, path, repo, self.api, self.signer, self.clock)

    def trust(self, login: Callable[[], str | None]) -> Callable[[int, str], TrustRead | None]:
        """D-223: login's permission on the repo, read with the token the gate's tick reads with, as every
        trust read makes it for an author whose association says NONE or CONTRIBUTOR. None too when login
        names nobody"""

        def probe(app_id: int, repo: str) -> TrustRead | None:
            path = self._key(app_id)
            who = None if path is None else login()
            if path is None or who is None:
                return None
            token = mint_tick(app_id, (repo,), path, self.clock(), self.signer, self.api)
            return TrustRead(who, self.api.get(f"/repos/{repo}/collaborators/{who}/permission", token.value).status)

        return probe
