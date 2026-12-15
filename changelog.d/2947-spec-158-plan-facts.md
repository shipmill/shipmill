### Changed

- Spec 158 amended for goal plans: an issue's facts carry its plan's markers and values (`model.PlanFacts`, a remark's `model.PlanAnswer`, revisions and re-checks, never their text), `intake.plan_reading` is intake's plan rule over them, so `model.derive` gives `PLAN_OPEN` and `PLAN_OVERDUE` as `status --item` does, and the build lands in two pull requests under #2947 (S-158-31 to S-158-36)
