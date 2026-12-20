### Fixed

- `items show N` answers on an empty item cache when the config has `[agents]`: the list read the rules' hold read runs gets the App bot's login before the rules are set, instead of exiting 2 with "items show read an item before its rules were set" (#3172)
