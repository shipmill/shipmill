### Added

- Spec 141: `shipmill gate --dry-run --walk` is to list every open item with the walk's reason, holder, retry time, and the merge gate's verdict, grouped by holder or in walk order (`--view tier`); `shipmill queue` becomes an alias of it, running the same walk with no gate job too, `status --item` prints its record, and `queue --fleet` is removed (#2407)
