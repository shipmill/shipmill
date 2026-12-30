"""The view of every edit of docs/product.md and REVIEW.md: the line it wrote or removed"""

from shipmill.ops.line_edit import LineAdded, LineEdited
from shipmill.views.base import View

VIEWS = tuple(
    View(edit, text=("text",), exception=lambda answer, asked: [answer.text]) for edit in (LineEdited, LineAdded)
)
