### Fixed

- `items show` on a parent issue names every open sub-issue in its `needs` and `take`, one in progress with an open closing pull request too, each cleared by that sub-issue closing over its `part_of` edge, where a sub-issue's pull request used to count as a stack base and drop the child (#3176)
