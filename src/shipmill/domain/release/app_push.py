"""A push of a protected branch as the release App (spec 054)"""

import base64
from dataclasses import dataclass, field

_EXTRAHEADER = "http.https://github.com/.extraheader"  # where actions/checkout persists the workflow token


@dataclass(frozen=True, slots=True)
class AppPush:
    """The App's installation token, limited to the repository with contents and workflows write, that
    pushes the protected branches: the release commit to the default branch, a hotfix to release/X.Y,
    the sync commit. repr leaves the token out"""

    token: str = field(repr=False)
    app_id: int

    @property
    def identity(self) -> str:
        return f"the App {self.app_id}"

    def config(self) -> tuple[tuple[str, str], ...]:
        """git's settings for a push as the App: the checkout's persisted header, the workflow
        token's, is cleared (an empty value resets the list) and the App's sent instead; they
        reach git through its environment, never its arguments (S-054-7)"""
        basic = base64.b64encode(f"x-access-token:{self.token}".encode()).decode("ascii")
        return ((_EXTRAHEADER, ""), (_EXTRAHEADER, f"AUTHORIZATION: basic {basic}"))
