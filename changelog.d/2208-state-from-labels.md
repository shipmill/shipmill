### Changed

- With `[agents] state_labels = true`, a gate tick reads the open items' labels, `updatedAt` and blocked-by relations in one list query and reads tiers 4 and 6 only when an item is due, the state labels are corrected once per `sweep_hours` instead of on every tick, and `queue` and `status --summary` read each item's state from its labels (`--full` reads the facts as before; spec 123) (#2208)
