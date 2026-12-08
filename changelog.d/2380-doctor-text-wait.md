### Added

- `shipmill doctor` lists the open issues labelled `text-wait`, each with the items its Depends on lines name that no blocked-by relation records, in an OK row (`text-wait: none` when none is), and warns on each open issue or pull request labelled `blocked`, the deprecated way to mark a hold, naming `shipmill link #N --blocked-by <owner/repo#M>` as the fix; both read in one GraphQL query (#2380)
