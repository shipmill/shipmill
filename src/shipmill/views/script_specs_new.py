"""`script specs new`'s view: the new file's path"""

from shipmill.commands.script_specs_new import Written
from shipmill.views.base import View

VIEWS = (View(Written, text=("path",), exception=lambda answer, _: [answer.path]),)
