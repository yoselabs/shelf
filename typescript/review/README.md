# review

The page where one finished feature is reviewed. npm `@shelf/ui-review`, kind `ui-lib`, plain DOM, no framework.

## From its use

Deni opens a feature that is "ready for review" and wants to answer one question: may this go to main? He reads in four layers
and stops as soon as he knows.

1. **Promises.** Each acceptance point of the spec, and whether it is proven, with the pictures or the test receipt next to it.
2. **What changed.** Behaviour, data and public interfaces, one line each, linked to the promise they serve.
3. **Risks.** Mechanical signals and the AI reviewer's doubts, ranked.
4. **Code.** The whole diff, grouped by the task that made it, never by file alone.

He can comment on a promise, a finding or a line of code (a _fix_ or a _change_), waive or confirm a promise, and then
accept or send back.

## Guarantees (each has a test)

- A promise shows as proven only if the evidence says so **and** the evidence was made on the current tip. Evidence from another
  tip is _stale_, whatever it says. An absent proof is _unproven_, never "passed" (`pointState`).
- Accept is disabled while any promise is failed, stale, unproven or waiting for his look, while a _fix_ comment is open, or while
  the code layer does not add up to the diff counts. The page says which, in words (`blockers`).
- A waiver or a look is his decision and carries a reason; it cannot be recorded without one.
- Every picture has a label (alt text); a missing "before" is drawn as "did not exist", not as a blank.
- The page holds no state of its own besides what is open and being typed: it renders what it is given and reports intents
  (`comment`, `waive`, `look`, `accept`, `send_back`). Update with a new view and his typing survives.

## Contract

Input is the local server's feature view (factory contracts, section 7), types in `@shelf/ui-contract/review`. Output is
callbacks. Artifact URLs come from `artifactUrl(path)`, so the page never builds a path itself.

## Self-grilling, three rounds (each changed the design)

1. _"Can an agent mark a promise proven?"_ The first draft carried a `status` per promise. Now status is worked out on the page
   from evidence and tip. The same check also covers a server that forgets to mark stale evidence.
2. _"Can he accept by mistake, or by habit?"_ Accept used to be a plain button. Now it is disabled with the reasons printed next to
   it, a waiver needs a typed reason, and the problem count is shown in a bar that stays on screen while he scrolls, so an
   unproven promise cannot scroll out of sight.
3. _"What hides things?"_ A grouped diff can drop hunks, and a picture can lose its meaning. Now each file's hunks are checked
   against its reported counts and a mismatch is a blocker; pictures need labels; "new since your last look" marks changed groups; large
   groups start collapsed, but the count of lines stays visible.

Choices made without him (reversible): the layer order is fixed and the page is one scroll, not tabs; screenshots are before and
after side by side, with cases (empty, error, phone) as a row of tabs; code is unified, not split.

## Not yet

Real screenshots come from the proof library; the fixture draws its own. A split diff view, syntax colour and keyboard
navigation between findings are later. The server routes for the intents are the controller's work.

## Sample data

The factory app shows invented data only with `?demo` in the address, under a visible "Sample data" banner. Without it, a server that
does not answer gives "The factory cannot be reached", and a server that serves no features gives a notice, never an invented
feature (`typescript/factory/src/source.ts`, tested).
