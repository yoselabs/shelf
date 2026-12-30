- Docker standard part 1 (ADR 0044): every Compose repo runs the engine's safety policy from `images`, without a deployed
  trait, and pins conftest. Healthchecks count local Dockerfile inheritance and build targets, including own published
  `${IMAGE_TAG}` images; additions are checked with their main file. The declared-network rule is removed. Dockerfiles
  require numbered non-root final users and keep secrets out of ARG/ENV/COPY; `image-pins` also checks `# syntax=` digests.
  Exceptions use `blueprint exception add override`.
- `blueprint apply` pins an unpinned `# syntax=` line over HTTPS (verified with the system CA bundle), pins and locks conftest
  in an adopted Compose repo, and asks the owner a yes or no, with an end date, for each finding it cannot repair. Published
  `${IMAGE_TAG}` images need no manual pin exemption.
- The `images` step no longer runs dclint; a consumer's own dclint pin and config stay harmless.
