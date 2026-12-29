# any-failure-fp — changelog

- 0.1.1: `fingerprint(text)` ANSI removal: local CSI regex → `any_printable.strip_ansi`; existing CSI fingerprints unchanged, OSC and two-byte ESC sequences removed.
