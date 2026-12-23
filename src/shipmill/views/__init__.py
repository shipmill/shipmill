"""v2's output model (spec 166 section 9, spec 169 section 2, D-224): one module per command,
`views/<its file's name>.py`, whose `VIEWS` holds one `View` per result type the command returns,
and `base.py` with `View` itself and the base types' views. A command's module loads when its
result is printed (`View.of`), so running one command loads no other command's view"""

from shipmill.views.base import DONE as DONE
from shipmill.views.base import FAILURE as FAILURE
from shipmill.views.base import RESULT as RESULT
from shipmill.views.base import Exits as Exits
from shipmill.views.base import Rows as Rows
from shipmill.views.base import View as View
