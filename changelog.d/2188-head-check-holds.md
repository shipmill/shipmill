### Fixed

- `status --item` on a closing project head whose check issue waits on an open item, such as a `Depends on` another repo's open issue, names that item (`check #N waits on <ref> (open)`) and leaves the step to an event, held where the check is, instead of saying the check waits to be run by a person; a check with nothing open under it reads as before (#2188)
