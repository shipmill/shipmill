"""`product ids`' view: its lines, bare, for a shell"""

from shipmill.commands.product_ids import ProductIds
from shipmill.views.base import View

VIEWS = (View(ProductIds, bare="lines"),)
