"""How `shipmill gh` prints: nothing of its own. gh's output went out as it came, and its exit code is
the command's"""

from shipmill.commands.gh import Passed
from shipmill.views.base import View

VIEWS = (View(Passed, passed="code"),)
