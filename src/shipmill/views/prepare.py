"""`prepare`'s view: its lines, off a terminal too, since GitHub reads an annotation in a step's output"""

from shipmill.commands.prepare import ReleasePrepared
from shipmill.views.base import View

VIEWS = (View(ReleasePrepared, bare="said"),)
