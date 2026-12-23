"""Moved to `commands.script_plans`, `domain.goal_plan` and `forge.goal_plan` (spec 169, slice 16). This
module imports back the names `state/intake.py` reads, and `answer.py`, `moves.py` and `github.py`
through it, until slice 15 moves it."""

from shipmill.domain.goal_plan import read as parse
from shipmill.domain.item_text import by_trusted as trusted
from shipmill.domain.item_text import first_line as first_line
from shipmill.domain.item_text import login as login

__all__ = ["first_line", "login", "parse", "trusted"]
