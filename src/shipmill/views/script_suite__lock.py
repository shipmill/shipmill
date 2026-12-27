"""`script suite-lock`'s view: the exit code of the command it ran, whose output went out as it came"""

from shipmill.commands.script_suite__lock import Locked
from shipmill.views.base import View

VIEWS = (View(Locked, passed="code"),)
