- Docker standard part 3: `blueprint --audit` reports Dockerfile and Compose pins behind the same registry tag over verified
  HTTPS. `blueprint image-update --approve ID --said "<owner words>"` updates only approved references, including safe
  whole-image ARG defaults; stale approvals and unsafe declarations stay unchanged. Private/unreachable registries are
  informational. Own `${IMAGE_TAG}` images are skipped. Newer version tags are not checked or applied; no daily gate or bot.
