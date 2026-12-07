### Fixed

- A state label write no longer ends the idle reading it labels: `watch_state.py` leaves out an item's `updatedAt` that `labels.json` records for a state label write, as the walk does (S-123-4), and `shipmill labels` run by hand records its writes' `updatedAt` there as a sweep tick's reconcile does, so `holder:attention` stays on an idle item and a second run reads `0 changed` (#2327)
