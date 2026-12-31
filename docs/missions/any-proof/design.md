# any-proof: design

Proof that each acceptance point of a finished change holds, as items a person can look at, bound to the tree they were made from. The file format is `yose.evidence/1`, section 5 of the factory contracts; the review page reads it through `any-proof status`.

## Use

The feature controller holds the acceptance points of a feature (id, kind, the repository's recipe). When the feature branch is whole it calls `capture` on the tip. The review page reads `status`. After a later merge it calls `capture` again and only the points that moved are retaken.

## Guarantees (each has a test)

1. Unproven is the default. Only a command that exited 0 and left every artifact it named, with a matching digest, makes a point proven.
2. Every item records what made it: command, exit, commit, tree, recipe digest.
3. Proof belongs to a tree. Stale when the tree differs from the tip's, or, for a point with a `scope`, when the watched files differ. Only a point that declares a `scope` can be carried forward when the watched files are unchanged; the carried item takes the tip's commit and tree and records `carried` with the commit and tree it was made on.
4. Only what moved is retaken. Fresh verified items carry into the new tip's folder.
5. Before at the merge base, after at the tip. A before command that exits 3 is stored as "did not exist" when allowed; any other failure, or any failure when not allowed, fails the point.
6. A changed or missing file is not proof (digest re-read at status time).
7. A changed recipe makes the proof stale.
8. A waiver never turns into proven; it shows `waived` with the person's words.
9. A screenshot point needs an image, a recording a video; an empty file or a path outside the output folder is refused; a timeout fails.
10. Every item is an acceptance point exactly once; a point with no command, or a repeated id, is refused.

## Hides

How the screen is captured (the repository's command), where checkouts live, how git answers (`Repo` and `CommandRunner` are injected).

## Not here

Choosing what to prove, deciding whether it is enough, the page, waiver storage, launching a browser.

## Self-grill: what changed the design

- Round 1: re-stamping an old proof with the new commit would claim a run that never happened. Items keep their own commit; freshness is computed from trees.
- Round 2: a screenshot command that exits 0 and prints nothing, or an empty file, must not count. Media kinds require a real file of the right type; empty is refused.
- Round 3: a new page has no "before", which would block every new feature. A recorded `before_may_be_absent` solves it without hiding the fact.
- Round 4 (self-review of the code): `status` trusted stored `proven` after the artifact was edited; it now re-hashes every artifact each time it is read.
- Round 5 (first real capture): a before command that crashed was taken for a missing page. Only exit 3 now means "did not exist"; any other failure fails the point.
- Round 6 (contract with the review page): the page compares trees itself, so a scoped item carried across an unrelated change would read stale there. Carried items are restamped to the new tip and keep `carried` as the record of where they were made; labels and inline text are written for every artifact.
- Round 7 (shelf rules): a test point that exits 0 but counts no passing test is not proof; counts come from any-test-results.
