# any-proof

**Stop asking "does it work?" and start looking at it.** For each acceptance point of a finished change, this runs the repository's own command and keeps what came out (a screenshot, a recording, test or command output) bound to the exact tree it was made from. A point nobody proved reads `unproven`, never "passed".

**Default view:** `capture(feature, tip, points, repo, root)` runs every point that is not fresh and writes `<root>/<feature>/<tip>/evidence.json`; `status(...)` derives `proven | failed | stale | unproven | needs_look | waived` for each point.

**Opt-ins:** a `scope` (paths a point watches) so a change elsewhere does not retake it; `before=True` for a picture at the merge base beside the one at the tip; your own `CommandRunner` and `Repo`.

```python
from pathlib import Path
from any_proof import GitRepo, Kind, Point, capture, latest, status

repo = GitRepo(Path("."), scratch=Path("/tmp/work"), main="main")
points = [
    Point("A1", Kind.screenshot, ("just", "proof-badge"), scope=("ui",), before=True, before_may_be_absent=True),
    Point("A2", Kind.test, ("just", "test", "badge")),
]
evidence = capture("F-12", tip, points, repo, Path(".yose/evidence"))
found = latest(Path(".yose/evidence"), "F-12")
verdicts = status(found[1], found[0], points, repo, tip)  # what the review page shows
```

## The recipe

A recipe is a command the repository owns. It runs in a checkout of the commit (merge base for `before`, tip for `after`) with `EVIDENCE_OUT` (a folder to write into), `EVIDENCE_PHASE` (`before` or `after`) and `EVIDENCE_COMMIT` set, and prints one artifact path per line on stdout, optionally followed by tab-separated `case=empty`, `viewport=390x844` or `role=...`. Anything else it says goes to stderr and is kept as `run.log`. Test and command points need a clean exit; a test point must also have tests counted by `any-test-results` (write JUnit XML into `$EVIDENCE_REPORTS`, e.g. `pytest --junitxml "$EVIDENCE_REPORTS/junit.xml"`, or print cargo, Go or TAP lines) with at least one passed and none failed, and the counts go to the item's `receipt`; a screenshot point needs an image and a recording point a video, and an empty file or a path outside the folder is refused.

## Rules

- **Unproven is the default.** Nothing becomes `proven` except a command that exited 0 and left every artifact it named, with a matching digest.
- **Proof belongs to a tree.** An item is stale when the tree differs from the tip's, or, with a `scope`, when the watched files differ. Items keep the commit they ran on; nothing is re-stamped.
- **Only what moved is retaken.** A point with a `scope` whose watched files did not change is carried into the new tip's folder: its item takes the new commit and tree (so a reader that compares trees sees it fresh) and records `carried: {commit, tree}`, where it was really made. Every artifact has a `label` (alt text, taken from `label=` on the printed line or built from point, role and case) and text artifacts carry their `text` inline.
- **A changed recipe or a changed file is not proof.**
- **A waiver is not proof.** It shows `waived` with the person's words, only for a point that is not `proven`.
- **A missing "before" is data, a crash is not.** With `before_may_be_absent`, a before command that exits 3 (`ABSENT_EXIT`: "this did not exist") is stored as an artifact saying so; any other failure fails the point.

`any-proof capture|status --feature F --tip SHA --repo DIR --points points.json --root DIR` does the same from a shell and prints each point's status as JSON. The file format is `yose.evidence/1`.

## Not here

Choosing what to prove, deciding whether the proof is enough, laying out the page, storing waivers, launching a browser (the recipe does).
