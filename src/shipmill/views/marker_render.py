"""`marker render`'s view: the pair, bare, to paste into a body"""

from shipmill.commands.marker_render import Rendered
from shipmill.views.base import View

VIEWS = (View(Rendered, bare="pair"),)
