### Fixed

- A gate tick reuses its App read token while it has at least 30 minutes left, minting anew only then or when GitHub refuses it, so a quiet tick no longer spends most of its time minting and the pre-check's `If-None-Match` reads answer 304 again; the pre-check's reads run concurrently (#2482)
