"""`script decisions add`'s view: the new entry's id"""

from shipmill.commands.script_decisions_add import Added
from shipmill.views.base import View

VIEWS = (View(Added, text=("decision",), exception=lambda answer, _: [answer.decision]),)
