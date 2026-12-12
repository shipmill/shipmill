### Added

- Spec 141: `shipmill gate --dry-run --walk` is to list every open item with the walk's reason, holder, retry time, and the merge gate's verdict, and `shipmill queue` and `status --item` to print that listing, with the GitHub facts alone when no gate runs on the host, and `queue --fleet` to print each gated repo's walk (#2407)
