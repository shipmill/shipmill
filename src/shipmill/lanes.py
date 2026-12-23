"""The release lanes. `Lane` moved into `domain.lane` (spec 166 build 4); this module imports it
back, so its importers keep working"""

from shipmill.domain.lane import Lane as Lane
