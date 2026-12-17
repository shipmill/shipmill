### Changed

- A shipmill text with a bare agent marker reads as a legacy text only when it was written before 2026-12-17T15:18:24Z, the cutoff D-206 sets: the latest of 0.337.0's upload, the change that stops 0.336.0 writing (#3055), and the App's last 0.336.0 text. A later one reads `MARKER_MALFORMED`, and a legacy decision's veto window now ends 168 hours after the cutoff (#3044)
