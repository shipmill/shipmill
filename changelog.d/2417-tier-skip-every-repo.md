### Changed

- Every gate reads tiers 4 and 6 only when its list read shows an item due, whatever `[agents] state_labels` says: a repo with the key off or unset no longer reads both tiers on every walk. An item written on since `listed.json`'s `at` is due whoever wrote, a `labels.json` in the state directory no longer exempts the label reconcile's own write, the idle test reads each item's raw `updatedAt`, the list read gives no item a holder, step kind or zone, and a `holder:`, `step:` or `zone:` label on a pull request changes the change check's signature as any other label does (#2417)
