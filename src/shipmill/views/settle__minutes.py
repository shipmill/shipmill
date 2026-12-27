"""`settle-minutes`' view: the bare number, since `prepare.yml` multiplies it"""

from shipmill.commands.settle__minutes import SettleMinutes
from shipmill.views.base import View

VIEWS = (View(SettleMinutes, bare="minutes"),)
