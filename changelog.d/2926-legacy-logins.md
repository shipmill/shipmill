### Fixed

- The item cache's facts take every login GitHub serves: `model.LOGIN` now checks a login's shape loosely (1 to 39 characters, a Bot's with `[bot]`, no whitespace, control character, `@`, `/` or bracket), so an item a legacy login (a trailing hyphen, `--`) or an Enterprise Managed User's `<handle>_<shortcode>` wrote or decided on gets its cache row instead of being refused (#2926)
