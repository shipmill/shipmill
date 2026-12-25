"""A plain text write's view. `shipmill gh` prints what gh printed, so this shows what gh's words don't:
its exit code, and what the item cache drops"""

from shipmill.ops.text_write import Sent
from shipmill.views.base import View

VIEWS = (View(Sent, text=("code", "unlisted", "texts")),)
