"""`shipmill evals explain`'s view: its Markdown, printed as it is unless `--json` is given"""

from shipmill.commands.evals_explain import EvalsExplain
from shipmill.views.base import View

VIEWS = (View(EvalsExplain, bare="markdown"),)
