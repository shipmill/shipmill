"""v2's reconcilers (spec 173, section 1): what decides and orders the steps of the gate's tick. They read
through the protocols of `domain` and their own, write through `ops`, and import no adapter: `forge`,
`store` and `host` are built and passed in by `commands`"""
