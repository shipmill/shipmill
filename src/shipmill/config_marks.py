"""The config and setup issues' markers (#2960, spec 160 part 3d): the `upgrade`, `direction` and
`permission` kinds moved into `domain.marks.config_marks`, beside the codec (spec 166, R-8); this module
imports each of their names back, so its importers keep working until each moves.
"""

from shipmill.domain.marks.config_marks import ACCESS as ACCESS
from shipmill.domain.marks.config_marks import DIRECTION as DIRECTION
from shipmill.domain.marks.config_marks import KINDS as KINDS
from shipmill.domain.marks.config_marks import PERMISSION as PERMISSION
from shipmill.domain.marks.config_marks import REPO as REPO
from shipmill.domain.marks.config_marks import UPGRADE as UPGRADE
from shipmill.domain.marks.config_marks import PermissionMark as PermissionMark
from shipmill.domain.marks.config_marks import UpgradeMark as UpgradeMark
from shipmill.domain.marks.config_marks import direction as direction
from shipmill.domain.marks.config_marks import direction_pair as direction_pair
from shipmill.domain.marks.config_marks import permission as permission
from shipmill.domain.marks.config_marks import permission_pair as permission_pair
from shipmill.domain.marks.config_marks import unread as unread
from shipmill.domain.marks.config_marks import upgrade as upgrade
from shipmill.domain.marks.config_marks import upgrade_pair as upgrade_pair
