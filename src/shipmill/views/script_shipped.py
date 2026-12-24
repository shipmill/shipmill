"""`script shipped`'s view: the release, what it names that is open or no issue, and a line per fixed issue"""

from shipmill.commands.script_shipped import Shipped
from shipmill.views.base import Rows, View

VIEWS = (View(Shipped, text=("tag", "stage", "open", "notes"), rows=Rows("fixed", ("number", "title", "source"))),)
