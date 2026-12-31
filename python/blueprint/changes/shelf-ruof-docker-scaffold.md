- `blueprint docker init --project <folder> --command '<executable and arguments>' --health-url <url>` writes a missing
  Dockerfile, Dockerfile.dockerignore and executable `smoke.sh <image-ref>` beside a Python/uv or Node/pnpm service.
  Runtime and package-manager versions come from repository pins; public image digests resolve over HTTPS without Docker.
  `--context <folder>` selects a wider build context; all three files stay beside the service. Existing files are preserved.
