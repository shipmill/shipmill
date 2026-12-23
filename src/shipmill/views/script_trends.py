"""`script trends`' view: the newest bucket's end and a line per series"""

from shipmill.commands.script_trends import Trends
from shipmill.views.base import Rows, View

VIEWS = (View(Trends, text=("repo", "until"), rows=Rows("series", ("series", "tier", "text"))),)
