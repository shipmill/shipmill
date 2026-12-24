"""The release lanes. `Lane` moved into `domain.release.lane` (spec 166 build 4); this module imports it
back, so its importers keep working"""

from shipmill.domain.release.lane import Lane as Lane
