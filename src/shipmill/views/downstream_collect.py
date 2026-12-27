"""`downstream collect`'s view: its lines, off a terminal too, since a workflow's log keeps them (spec 174 section 1)"""

from shipmill.ops.downstream_collect import DownstreamCollected
from shipmill.views.base import View

VIEWS = (View(DownstreamCollected, bare="said"),)
