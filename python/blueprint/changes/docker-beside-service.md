- Keep Dockerfiles, their ignores and smoke scripts beside the service that runs, even with a repository build context.
  Apply migrates existing service images and operational references, checks Compose resolution, preserves shared ignores,
  and reports ambiguous owners, collisions and path-scoped approvals. Gate checks and image approval share context inference;
  image delivery runs the smoke test beside its Dockerfile. Shared deployment files and ownerless images stay in deploy/.
- A deployment Compose file in `deploy/` still finds the healthcheck of an image whose Dockerfile moved beside its service.
