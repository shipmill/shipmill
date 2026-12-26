"""The prompt as a test asks for it: the levels of a config without the agent stages' keys, and the state reads
at the gate's own version, unless the test names others. The gate itself always names both"""

from collections.abc import Sequence
from functools import partial
from pathlib import Path

from shipmill.domain.gate import session_prompt
from shipmill.domain.gate.session_prompt import RoleFlag, StateScripts
from shipmill.gate import state_scripts
from shipmill.policy.autonomy import AutonomyPolicy, Levels

LEVELS = Levels(AutonomyPolicy())
SCRIPTS = state_scripts(None)

prompt = partial(session_prompt.prompt, levels=LEVELS, scripts=SCRIPTS)
headless_prompt = partial(session_prompt.headless_prompt, levels=LEVELS, scripts=SCRIPTS)
interactive_prompt = partial(session_prompt.interactive_prompt, levels=LEVELS, scripts=SCRIPTS)


def details_line(repo: str, snapshot: Path | None, flags: Sequence[str] = (), scripts: StateScripts = SCRIPTS) -> str:
    return session_prompt.details_line(repo, snapshot, flags, scripts)


def bot_line(login: str, scripts: StateScripts = SCRIPTS) -> str:
    return session_prompt.bot_line(login, scripts)


def role_line(roles: Sequence[RoleFlag], scripts: StateScripts = SCRIPTS) -> str:
    return session_prompt.role_line(roles, scripts)
