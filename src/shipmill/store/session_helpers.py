"""A session's gh and git credential helpers and the environment that puts them to work (spec 004). Neither
the files nor the environment holds a token"""

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

from shipmill.domain.gate.app_identity import APP_KEY, Identity
from shipmill.domain.gate.app_tokens import repo_name
from shipmill.store.app_files import write_atomic

GH_HELPER = "gh"


CREDENTIAL_HELPER = "git-credential-shipmill"


@dataclass(frozen=True, slots=True)
class Helpers:
    folder: Path  # goes first on a session's PATH
    gh: Path
    git_credential: Path
    real_gh: Path  # the gh the gh helper runs


def write_helpers(
    folder: Path, python: Path, checkout: Path, repo: str, app_id: int, key: Path, real_gh: Path
) -> Helpers:
    """Spec 004, Tokens: write the session's gh and git credential helpers, mode 0700. Each
    runs `<python> -m shipmill app-token` with the App's id, key, repo, and checkout as
    arguments; neither holds a token. The gh helper runs real_gh, `host.gh_path.resolve_gh`'s, through the host's GitHub
    budget on the App's bucket of repo's owner (spec 114, S-114-3)"""
    repo_name(repo)
    budget = shlex.join(
        [
            str(python),
            "-m",
            "shipmill.forge.budget",
            "run",
            "--bucket",
            f"app-{app_id}-{repo.partition('/')[0].lower()}",
            "--priority",
            "session",
            "--",
            str(real_gh),
        ]
    )
    command = shlex.join(
        [
            str(python),
            "-m",
            "shipmill",
            "--repo",
            str(checkout.resolve()),
            "app-token",
            repo,
            "--app-id",
            str(app_id),
            "--app-key",
            str(key.resolve()),
        ]
    )
    header = "#!/bin/sh\n# Written by shipmill gate (spec 004). It holds no token: each call mints or reuses one.\n"
    gh = (
        header
        + f"token=$({command}) || exit $?\n"
        + "GH_TOKEN=$token\nexport GH_TOKEN\nunset token\n"
        + f'exec {budget} "$@"\n'
    )
    credential_helper = header + f'exec {command} --git-credential "$1"\n'
    helpers = Helpers(folder, folder / GH_HELPER, folder / CREDENTIAL_HELPER, real_gh)
    write_atomic(helpers.gh, gh.encode(), 0o700)
    write_atomic(helpers.git_credential, credential_helper.encode(), 0o700)
    return helpers


CREDENTIAL_KEY = "credential.https://github.com.helper"


INSTEAD_OF = "url.https://github.com/.insteadOf"


SSH_REMOTES = ("git@github.com:", "ssh://git@github.com/")  # sent over https, so a push goes through the App


def _helper_value(helper: Path) -> str:
    """credential.helper's value for an absolute path: git runs it through the shell, so a
    path that needs quoting goes in as a `!` shell command"""
    quoted = shlex.quote(str(helper))
    return quoted if quoted == str(helper) else f"!{quoted}"


def session_env(identity: Identity, helpers: Helpers, path: str) -> dict[str, str]:
    """Spec 004, At launch step 5: the env a session's `--settings` carries. The helpers'
    folder goes first on PATH, the git author and committer are the App's bot, and git's
    config, through GIT_CONFIG_*, drops the host's credential helpers for github.com, adds
    the App's, and sends SSH remotes over https. SHIPMILL_APP_KEY names the key's absolute path,
    so the delivery hooks and the skills read the App as available in the session, and
    `shipmill gh` finds the key the gate used (spec 033). It holds no token"""
    config = [
        (CREDENTIAL_KEY, ""),
        (CREDENTIAL_KEY, _helper_value(helpers.git_credential)),
        *((INSTEAD_OF, remote) for remote in SSH_REMOTES),
    ]
    env = {
        "PATH": os.pathsep.join([str(helpers.folder), path]) if path else str(helpers.folder),
        "GIT_AUTHOR_NAME": identity.login,
        "GIT_AUTHOR_EMAIL": identity.email,
        "GIT_COMMITTER_NAME": identity.login,
        "GIT_COMMITTER_EMAIL": identity.email,
        "GIT_CONFIG_COUNT": str(len(config)),
    }
    for index, (key, value) in enumerate(config):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    env[APP_KEY] = str(identity.key.resolve())
    return env


def prepare_session(
    identity: Identity, folder: Path, python: Path, checkout: Path, repo: str, path: str, real_gh: Path
) -> dict[str, str]:
    """Write the session's helpers to folder, then give the env that puts them to work.
    python is the gate's own interpreter, so the helpers run the same shipmill"""
    helpers = write_helpers(folder.resolve(), python, checkout, repo, identity.app_id, identity.key, real_gh)
    return session_env(identity, helpers, path)
