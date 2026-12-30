### Fixed

- The merge gate offers `spec adopt` for a spec pull request only where it can write the `item spec_for=` pair: a body opening with another kind's pair or a malformed `item` pair is told to fix that pair or open the spec again with `spec open`, the fix `spec adopt`'s `MARKER_MALFORMED` refusal now names too (#3875)
