"""`propose`'s view: a line per proposal, off a terminal too, since the workflow's summary keeps them"""

from shipmill.commands.propose import ReleasesProposed
from shipmill.views.base import View

VIEWS = (View(ReleasesProposed, bare="said"),)
