"""`downstream start`'s view: its lines, off a terminal too, since a workflow's log keeps them (spec 174 section 1).
A head that moved after the person read it exits 1"""

from shipmill.ops.downstream_start import DownstreamStarted
from shipmill.views.base import Exits, View

VIEWS = (View(DownstreamStarted, bare="said", exits=Exits("moved", {False: 0, True: 1})),)
