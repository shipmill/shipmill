### Fixed

- `items show G-n --fresh` reads the open set within `[agents] cache_days`, as `items show N --fresh` does, so on a warm cache it reads no unchanged open row again instead of the whole open set (#3174)
