"""The App `land --app-key` pushes the protected branches as (spec 054)"""

import datetime as dt
from pathlib import Path

from shipmill.domain.errors import ShipmillError
from shipmill.domain.gate.app_identity import AuthFailure
from shipmill.domain.gate.app_permissions import LAND_PERMISSIONS
from shipmill.domain.release.app_push import AppPush
from shipmill.forge.app_api import Api
from shipmill.forge.app_tokens import mint
from shipmill.host.app_key import Signer


def mint_land(app_id: int, repo: str, key: Path, now: dt.datetime, signer: Signer, api: Api) -> AppPush:
    """S-054-5: one installation token limited to repo with LAND_PERMISSIONS, minted before
    land's first push. A missing key, an App not installed on repo, or an installation without
    those permissions fails naming the problem and its fix: land never falls back to the
    workflow token (D-14)"""
    try:
        token = mint(app_id, repo, key, now, signer, api, LAND_PERMISSIONS)
    except AuthFailure as exc:
        raise ShipmillError(
            f"land can't push as the App {app_id}, so it pushed nothing: {exc.problem}; fix: {exc.fix}"
        ) from None
    return AppPush(token.value, app_id)
