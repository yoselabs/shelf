---
id: "0044"
title: Blueprint owns the Docker standard
statement: Blueprint checks Dockerfiles and Compose locally; shipped amd64 images are built, started, scanned and published by one workflow after merge; base updates require an owner's yes.
concerns: [gate, stack, workflow]
status: accepted
decided_by: owner
updated: 2026-12-30
distilled_into: blueprint images step and stack profiles; remaining delivery work is tracked by shelf-tiax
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
- Follow ADR 0035: multi-project images and deployment files live in `deploy/`; an image of one project stays with that
  project. Use a Dockerfile-specific ignore file. Keep lint settings in `.config/`.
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

**Not built yet:** the managed publish workflow and its no-CI checkpoint allowance, start-test command, Grype scan and scan
exceptions, publication/audit freshness reporting, outdated-base report and pin update command, initial Dockerfile/ignore/start
test templates, general base/Compose declaration pin repair and tool upgrades. Consumer adoption follows a release;
this part changes neither a2kay nor Let It Brr.

## Rejected

- Local-only publication: depends on remembering and the owner's ARM machines building for amd64.
- Report-only security scans: known fixable severe vulnerabilities would still publish by default.
- Renovate or Dependabot: updates belong in a requested audit and require a yes.
- Continuously generated Dockerfiles: flattens project-specific build and runtime decisions.
- Multi-architecture builds: extra build, start-test and scan work without a current server need.
- Mandatory named networks: unsuitable for the apps' ordinary Compose default networks.

## History

- 2026-12-30: owner approved all five recommendations in `docker-standard.md` and dropping the declared-network rule.
  a2kay and Let It Brr established the need for local Dockerfile healthchecks and merged Compose additions. Part 1 records
  the full decision and implements only the file checks; delivery automation remains separate work.
