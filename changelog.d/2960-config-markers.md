### Changed

- A config upgrade's issue, the direction question and the App owner's permission item now open with spec 160's `upgrade`, `direction` and `permission` pairs, read through one reader; an older one of shipmill's in the legacy spelling counts as existing and unread, so no second issue is filed beside it, and `shipmill gh` refuses the legacy `shipmill-upgrade:`, `shipmill-direction` and `shipmill-permission:` lines (#2960)
- A product-intake request held by a comment in the legacy `intake-held` spelling is no longer held, so intake may take it up again; hold it again with `shipmill marker render intake-held` if it should still wait (#2960)
