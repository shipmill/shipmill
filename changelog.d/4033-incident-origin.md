### Fixed

- Gate: an open issue with the incident label gives a session its `INCIDENT_OPEN` row only when shipmill or a trusted person wrote it and no question waits on it, as `issue_origin.origin` and the question rule read it; an outsider's is the maintainer's, and `status` says an issue with the incident label waits to be read, an unknown author's is nobody's, and one with an open question is the maintainer's until a trusted answer. The change check's one query and the watch's own read of the incidents carry each one's author, association, body and comments for it (#4033)
