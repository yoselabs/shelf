# Changelog

## 0.1.0

- Effects (`Read`, `Write`, `Unlink`, `Acquire`, `Release`, `Run`, `Sleep`), `do`, `Program`; `Acquire` and `Run` need a timeout.
- Interpreters: `run` (real), `explore` (model, replay over every outcome), `simulate` (seeded, virtual clock).
- Pilot on any-mailbox in `tests/pilot_mailbox.py`.
