---
id: 0044
title: Blueprint owns the Docker standard
statement: Dockerfiles, ignores and smoke tests live beside their service; Blueprint checks locally and delivers amd64 images through one post-merge workflow; image updates require the owner's yes.
concerns: [gate, stack, workflow]
status: accepted
decided_by: owner
updated: 2026-12-31
distilled_into: blueprint images step, stack profiles, managed image delivery, image-update and docker init
---

# 0044 — Docker standard

## Decision

The owner approved the Docker standard on 2026-12-30. Blueprint owns the checks and tool pins. The local gate remains the
proof required before pushing. For a repo that ships an image, one GitHub workflow builds, starts once, scans and publishes
after merge to main. This is the image-delivery exception to ADR 0027, recorded there too; other CI keeps its existing rule.

- Publish only after the start test and scan pass. Fixable high or critical vulnerabilities block publication. The owner can
  allow a finding through with an expiry, using Blueprint's exception workflow.
- Build linux/amd64 only until a server needs ARM. Publish immutable `sha-<commit>` tags; move `main` only after checks pass.
  Rollback selects an existing image, never rebuilds its tag. Publish Compose under the same tag.
- Blueprint's audit lists outdated base images. A command updates pins after the owner's yes. No update bot or schedule.
- Blueprint writes the first Dockerfile, Dockerfile ignore file and start test, then only checks them. It owns and updates
  the delivery workflow. Dockerfiles retain project-specific build and runtime steps.
- Use Debian slim bases, versioned with the project's runtime pins. Pin outside images by digest, including `# syntax=`.
  Separate build and runtime stages; the runtime has no compilers. Install locked production dependencies before source.
  Run final stages (including Compose build targets) with a numbered non-root `USER`, inherited through local stages.
  Secrets enter only through BuildKit secret mounts, never ARG/ENV names or COPY of secret files.
- Follow ADR 0035: Dockerfile, Dockerfile-specific ignore and smoke test stay with the running service, even when copying
  another project's built output. Shared topology, backups and ownerless images live in `deploy/`; lint settings in `.config/`.
- Every tracked Compose file activates safety checks without a `deployed` trait. Deny privileged containers, host networking,
  Docker socket mounts and ports bound to every interface. Long-running services need a working healthcheck in Compose or
  their own Dockerfile. Read main files together with additions; respect build targets and local stage inheritance.
  A `${IMAGE_TAG...}` image is the repo's own image even without `build:`. One-shot completion dependencies need no probe.
  **There is no requirement that a service name a network.**
- Exceptions use `blueprint exception add override <rule> --scope <scope>`, followed by the owner's chat approval through
  `blueprint exception yes`. Compose scopes remain `service:<name>`; Dockerfile scopes name a file or file:line.

Part 1b removes dclint from the gate and Compose profile. Existing consumer dclint pins, locks and configuration remain
harmless: Blueprint no longer requires or invokes them, and removing them could break custom recipes outside the managed
gate. Compose remains a host-provided plugin, not a Blueprint version pin. dockerfmt remains 0.5.4: 1.0.0 changes a2kay
formatting verdicts (spacing after shell redirection). Hadolint is unchanged.

Part 1 implements the local Compose safety and Dockerfile syntax-pin, user and secret checks. Existing lint, format, schema
and optional image-pin checks remain. The shipped policy runs inside the engine; existing copied policies and recipes remain
usable. Apply pins an unpinned syntax frontend by resolving its manifest digest over HTTPS, without a daemon or pull;
unreachable registries leave the file unchanged with a diagnostic. Apply prepares a separate plain-language, 180-day
exception question for each unsafe finding; the existing exception yes/no commands record the owner's answer. Pending
entries excuse nothing. Published `${IMAGE_TAG...}` images are automatically exempt from Compose digest pins; explicit
image-pin-exempt prefixes remain supported. No tool versions change in this part.

General image pins remain opt-in for this slice: ARG-based Dockerfile references and variable-based external Compose images
require editing their declaration rather than replacing a resolved reference. Safe general declaration repair and registry
authentication for private images are not built. An upgrade therefore does not activate these additional pin failures.

Part 2 implements opt-in delivery: `blueprint image yes --image ghcr.io/<owner>/<repo> --dockerfile <path> --compose <path>
--said "<the owner's yes>"` records the approval and renders the managed workflow plus `just image-test` (outside the gate).
`--homelab-stack <name> --homelab-said "<the owner's yes>"` adds the homelab dispatch/wait/log job. The workflow builds
amd64 once into an OCI archive with a buildx SBOM, loads it into the runner's containerd image store, runs
`sh <Dockerfile-folder>/smoke.sh <image-ref>` and checksum-pinned Grype 0.124.0 before pushing. Published commit tags skip rebuilding;
Compose is published under the same tag, and only the current main head advances the main image tag. Registry failures stop
publication. Scan exceptions are `image.vulnerability` overrides scoped to a vulnerability id, with a mandatory expiry and
the existing exception yes command; pending, changed and expired approvals excuse nothing. The no-CI allowance compares
the exact rendered workflow. Existing hand-written workflows require reconciliation before adoption and are never replaced.
An upgrade without adoption adds no workflow or image-test requirement.

Part 3 reports outdated digest pins through `blueprint --audit`, comparing each pinned tag with its current public registry
digest over HTTPS. `blueprint image-update --approve <id> --said "<the owner's yes>"` updates only approved references after
rechecking them. It preserves unrelated content and refuses stale approvals. Syntax frontends, base and tool images, and
literal Compose images are covered; a single-use ARG declaration can be updated safely. Shared or composed ARGs and
unresolved variables remain informational. Unavailable or private registries are reported without failing the audit.
Newer version tags are neither checked nor applied.

Part 4 implements `blueprint docker init`: missing Dockerfile, Dockerfile.dockerignore and executable `smoke.sh`
starter files for Python/uv and Node/pnpm services. Runtime and tool versions come from project or repository pins;
public image digests resolve over HTTPS. All three files stay in the service's folder, including when the build context
is the repository root. The smoke script accepts the same image-reference argument used by delivery, waits for a
healthy container and cleans it up on exit. Existing content stays unchanged. Apply relocates misplaced service files
and operational references under ADR 0035; render does not regenerate their content. Root services keep these files at root.

**Not built yet:** publication/audit freshness reporting, general base/Compose declaration pin repair and tool upgrades.
Consumer adoption follows a release; these parts change neither a2kay nor Let It Brr.

## Rejected

- Local-only publication: depends on remembering and the owner's ARM machines building for amd64.
- Report-only security scans: known fixable severe vulnerabilities would still publish by default.
- Renovate or Dependabot: updates belong in a requested audit and require a yes.
- Continuously generated Dockerfiles: flattens project-specific build and runtime decisions.
- Multi-architecture builds: extra build, start-test and scan work without a current server need.
- Mandatory named networks: unsuitable for the apps' ordinary Compose default networks.

## History

- 2026-12-31: owner clarified placement using a2kay and Let It Brr: the running service owns its Dockerfile, ignore and
  smoke test. Removed context-driven scaffolding into `deploy/` and delivery's hardcoded `deploy/smoke.sh`; apply moves
  existing service images, keeping context and requiring fresh approval when an owner-approved path would change.
- 2026-12-30: owner approved all five recommendations in `docker-standard.md` and dropping the declared-network rule.
  a2kay and Let It Brr established the need for local Dockerfile healthchecks and merged Compose additions. Part 1 records
  the full decision and implements only the file checks; delivery automation remains separate work.
