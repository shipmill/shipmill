"""`wait`'s view: the comment's URL, or on a dry run the link and the comment it would write"""

from shipmill.ops.wait import Waited
from shipmill.views.base import RECORDED, View

VIEWS = (View(Waited, (*RECORDED.text, "link"), RECORDED.exception),)
