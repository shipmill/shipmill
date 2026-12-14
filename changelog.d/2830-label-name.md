### Fixed

- Spec 151: a pull request labelled `Needs-Decision` by hand now reads as asked, in the gate's walk, the list read and `status`, and `Role:Maintainer` or `Shipmill-Ready` read as their lowercase labels: every label name in the package is compared case-blind through one type, `model.LabelName`, and each item declaration holds its labels as `model.Labels`, in GitHub's spelling, which every output keeps (#2830)
