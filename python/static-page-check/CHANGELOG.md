# Changelog

## 0.3.0

- Adds `unsafe_sink_problems`, `served_problems`, `html_problems`, `motion_problems` and `DEFAULT_SINKS` (nothing removed, no contract-shape change).

## 0.2.0

- Depends on `content-digest>=0.2,<1`; `pin_problems` hashes with `digest_file(path, length=64)` (streamed, same sha256 hex, same message).
