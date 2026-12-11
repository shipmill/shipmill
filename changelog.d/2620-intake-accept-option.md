### Fixed

- Product intake reads an `accept G-<n>` or `accept new goal` answer given as the numbered option of the question it answers, such as the relayed ``1. `accept G-15` `` or a bare `1`, so the accepted opportunity reads into the goal it names instead of NEEDS_GOAL; a number and a text naming different options, or words past the option, still name none (#2620)
