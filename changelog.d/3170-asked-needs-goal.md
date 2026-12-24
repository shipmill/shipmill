### Fixed

- An accepted opportunity whose goal question is already open no longer starts a product-intake session on every gate tick: while a needs-decision question on it waits for an answer, or it carries the `needs-decision` label, `state intake` notes it `asked which goal it serves` and the watch leaves it out of PLANS. `queue` lists it as before, and an answer that names no open goal makes it an action again (#3170)
