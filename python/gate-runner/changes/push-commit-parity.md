- Send tag-only pushes with both local and remote refs under refs/tags/ to the tag checker. Skip deletions; gate every other
  nonbranch update, including refs/dolt/*, on HEAD, regardless of its object. Task pushes use Dolt's own bare cache repo,
  which has no hooks and never reaches this hook.
- Reuse commit-tree receipts from the repository's shared receipts file regardless of checkout dirt. Rerun always steps for
  receipted HEAD pushes; refuse non-HEAD branch commits unless already passed and no always steps exist.
- Require a clean checkout only for unjudged HEAD commits. Refuse unjudged non-HEAD commits with exact worktree, check and push
  commands; dirty refusals name paths and quote commit and move commands without suggesting stash or discarding work.
- Blueprint's existing gate-runner hook inherits the change on upgrade; everyday just check gains no work.
