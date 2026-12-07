### Changed

- Product intake reads an accepted opportunity whose `accept G-<n>` names a standing measure as that measure's plan request: it reads ACCEPTED_INTO the measure and the measure's plan takes it, where it read NEEDS_GOAL; a measure only the `Serves:` line names, and a measure nobody asked about, still get no plan (#2324)
