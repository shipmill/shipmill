### Fixed

- The gate's idle test now reads an item's `updatedAt` that the label reconcile's own write left (its `labels.json` `written` entry) as no change on the subject, as the due test already does (S-123-4), so a reconcile that rewrites an idle subject's labels no longer hands it again; a write by anyone else still does (#2349)
