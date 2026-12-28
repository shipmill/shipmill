"""`close-proposal`'s view: its line, off a terminal too, since the workflow's summary keeps it"""

from shipmill.commands.close__proposal import ProposalClosed
from shipmill.views.base import View

VIEWS = (View(ProposalClosed, bare="said"),)
