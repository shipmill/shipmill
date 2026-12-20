### Changed

- A claim, its lease bounds and the plain owner/name rule are model concepts now, in `claim_lease` and `model`: `start` and `agents` no longer import `claims` and `app`, so importing them loads 24 shipmill modules instead of 40; `claims` and `app` still export the same names (#3178)
