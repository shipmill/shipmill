"""`progress`'s view: the comment's URL, or on a dry run the comment it would write"""

from shipmill.ops.progress import StatusRecorded
from shipmill.views.base import RECORDED, View

VIEWS = (View(StatusRecorded, (*RECORDED.text, "created"), RECORDED.exception),)
