# watchdog fixture

A verifier heartbeat every 5 s from 12:00:00Z to 12:00:45Z, so
`CHK-VERIFIER-WATCHDOG` can run on every push before a real lane keeps a capture of its own.
It is a fixture, not a lane: passing it proves the check runs and decides, not that any verifier
was alive.
