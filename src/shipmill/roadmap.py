"""The deprecated [roadmap] section (D-32), lifted into `policy.roadmap` (spec 166 section 6);
every name is imported back, so its importers keep working"""

from shipmill.policy.roadmap import _MAX_CADENCE as _MAX_CADENCE
from shipmill.policy.roadmap import _MAX_WIP as _MAX_WIP
from shipmill.policy.roadmap import CADENCE as CADENCE
from shipmill.policy.roadmap import WIP as WIP
from shipmill.policy.roadmap import RoadmapConfig as RoadmapConfig
