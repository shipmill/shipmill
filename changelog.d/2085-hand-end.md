### Fixed

- A gate tick whose change check finds nothing changed now saves the end it records on each hand of a session that is gone, so the hands of a session that ended having written nothing carry `ended` in `handed.json` at once, not only after `retry_hours` forced a walk (#2085)
