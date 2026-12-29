"""`operate`'s view: its report as it is, off a terminal too, since the workflow's log keeps it. A rollback GitHub
refused, or an environment the pass couldn't read or stopped on, exits 2, after every environment is reported"""

from shipmill.commands.operate import Operated
from shipmill.views.base import Exits, View

VIEWS = (View(Operated, bare="said", exits=Exits("failed", {False: 0, True: 2})),)
