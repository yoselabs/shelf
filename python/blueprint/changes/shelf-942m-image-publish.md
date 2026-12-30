- `blueprint image yes` records owner approval and renders post-merge amd64 image delivery and local `just image-test`.
  Delivery builds once with an SBOM, smoke-tests and scans with checksum-pinned Grype before publishing immutable commit
  tags and Compose, then advances `main`. Published tags skip rebuilding. Homelab deployment needs a separate quoted yes.
  The no-CI checkpoint accepts only the exact managed workflow; authored workflows are preserved. Scan exceptions use
  the existing owner approval commands and require an end date, checked during each scan. Unopted repositories are unchanged.
