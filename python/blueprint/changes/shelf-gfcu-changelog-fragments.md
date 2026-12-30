- Shelf release commands collect per-change `changes/*.md` into each releasing package's `CHANGELOG.md` and remove collected fragments.
  Release retries collect new fragments into the same version section. Pending notes in a handwritten `Unreleased` section are refused.
