"""`cleanup`'s view: its line, off a terminal too, since the workflow's log keeps it"""

from shipmill.commands.cleanup import CleanedUp
from shipmill.views.base import View

VIEWS = (View(CleanedUp, bare="said"),)
