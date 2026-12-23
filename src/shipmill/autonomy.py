"""How far shipmill goes by itself at each stage, from the config's [autonomy] section, and the
stop switch, lifted into `policy.autonomy` (spec 166 section 1); every name is imported back, so
its importers keep working. Spec 040's legacy reading of [agents] prompt is the old reader's
(`refused.py`, R-9)"""

from shipmill.policy.autonomy import _ENVIRONMENT as _ENVIRONMENT
from shipmill.policy.autonomy import AGENT_STAGES as AGENT_STAGES
from shipmill.policy.autonomy import DEPLOY_DEFAULT as DEPLOY_DEFAULT
from shipmill.policy.autonomy import HOLD_LABEL as HOLD_LABEL
from shipmill.policy.autonomy import INTAKE as INTAKE
from shipmill.policy.autonomy import REVERT as REVERT
from shipmill.policy.autonomy import UPGRADE as UPGRADE
from shipmill.policy.autonomy import Autonomy as Autonomy
from shipmill.policy.autonomy import AutonomyPolicy as AutonomyPolicy
from shipmill.policy.autonomy import EnvironmentName as EnvironmentName
from shipmill.policy.autonomy import Hold as Hold
from shipmill.policy.autonomy import Source as Source
from shipmill.policy.autonomy import Stage as Stage
from shipmill.policy.autonomy import StageKind as StageKind
from shipmill.policy.autonomy import StageLevel as StageLevel
from shipmill.policy.autonomy import _intake as _intake
from shipmill.policy.autonomy import _Issues as _Issues
from shipmill.policy.autonomy import _level as _level
from shipmill.refused import _LANDS as _LANDS
from shipmill.refused import lands as lands
