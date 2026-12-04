### Added

- Spec 118 sets how an agent's code pull request lands only on a review record whose writer, a Claude Code session named on a `<!-- shipmill:writer <id> -->` line, pushed none of its commits, each commit naming its session in a `Shipmill-Session:` trailer; D-132 adds the two delivery-hook rules that make sessions write both (#2040)
