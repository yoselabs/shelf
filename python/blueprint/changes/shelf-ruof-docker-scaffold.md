- `blueprint docker init --project <folder> --command '<executable and arguments>' --health-url <url>` writes a missing
  Dockerfile, Dockerfile.dockerignore and executable `deploy/smoke.sh <image-ref>` for a Python/uv or Node/pnpm service.
  Runtime and package-manager versions come from repository pins; public image digests resolve over HTTPS without Docker.
  `--context <folder>` selects a wider build context and places the Dockerfile in `deploy/`. Existing files are preserved.
