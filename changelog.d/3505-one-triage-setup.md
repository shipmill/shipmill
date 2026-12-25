### Fixed

- `status` reads an issue's state by the same settings as `state watch` and `items show`: `[agents] parked_days`, the self-found hold's date and the product's home, which it left out, so a parked issue read TRIAGED there and PARKED_DUE in the watch (#3505)
