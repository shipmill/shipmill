### Fixed

- product-intake reads when an opportunity was accepted from its newest 100 label events, and pages an issue's older ones back when none of those is the accept label, so state-label churn no longer hides the accept and passes an opportunity to the spec gate as plain ACCEPTED instead of by its goal (#2554)
