### Fixed

- A write that failed on a transient error through `shipmill gh` in a gate session says once that it may have gone through: `shipmill gh` leaves its own line out when the session's gh helper already said it for that command (#2681)
