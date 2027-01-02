import type { FeatureView, Landing } from "@shelf/ui-contract/review";
import { expect, test } from "vitest";
import { landingSaid, mergeConfirm } from "./landing";
import { reviewFixture } from "./sample";

const at = (landing: Landing, can: string[] = []): FeatureView => ({ ...reviewFixture, approved: true, can, landing });
const states = (v: FeatureView) => landingSaid(v)?.steps.map((s) => s.state);

test("a server that sends no landing, or a feature that is not accepted, keeps the old screen", () => {
  expect(landingSaid({ ...reviewFixture, approved: true })).toBeUndefined();
  expect(landingSaid({ ...reviewFixture, landing: { step: "ready", tip: "t" } })).toBeUndefined();
});

test("each step of the way to main is a mark on one line, with few words", () => {
  const opening = landingSaid(at({ step: "opening" }));
  expect(opening?.headline).toEqual(["Accepted.", "Opening the pull request."]);
  expect(opening?.steps.map((s) => s.label)).toEqual(["PR", "Main", "Check", "Merge"]);
  expect(opening?.note).toBeUndefined();
  expect(states(at({ step: "opening" }))).toEqual(["now", "todo", "todo", "todo"]);
  expect(states(at({ step: "updating" }))).toEqual(["done", "now", "todo", "todo"]);
  const checking = landingSaid(at({ step: "checking", check: { done: 7, total: 21 }, url: "https://github.com/o/r/pull/3" }));
  expect(checking?.headline).toEqual(["Accepted.", "Running the full check."]);
  expect(checking?.steps[2]?.label).toBe("Check 7/21");
  expect(checking?.moving).toBe(true);
  expect(checking?.url).toBe("https://github.com/o/r/pull/3");
  expect(landingSaid(at({ step: "checking" }))?.steps[2]?.label).toBe("Check");
  const bare = { url: null, branch: null, tip: null, changed: [], resolved: false, stopped: null, off: null };
  const running = landingSaid(at({ ...bare, step: "checking", check: { done: null, total: null, failed: [] } }));
  expect(running?.steps[2]).toMatchObject({ label: "Check", state: "now" });
  expect(running?.changed).toBeUndefined();
  expect(landingSaid({ ...reviewFixture, approved: true, landing: null })).toBeUndefined();
  expect(landingSaid(at({ step: "ready", check: { done: 21, total: 21 } }))?.steps[2]?.label).toBe("Check");
  expect(states(at({ step: "merging" }))).toEqual(["done", "done", "done", "now"]);
  expect(landingSaid(at({ step: "later_step" }))?.headline[1]).toBe("The factory is working on the merge.");
  expect(landingSaid(at({ step: "checking", url: "javascript:alert(1)" }))?.url).toBeUndefined();
});

test("a ready feature offers the merge only when the server takes it, and names code that main changed", () => {
  const plain = landingSaid(at({ step: "ready", tip: "abc" }, ["merge"]));
  expect(plain?.headline).toEqual(["Ready to merge.", ""]);
  expect(states(at({ step: "ready", tip: "abc" }))).toEqual(["done", "done", "done", "waiting"]);
  expect(plain?.merge).toEqual({
    title: "Merge this feature into main?",
    body: `${reviewFixture.title} (${reviewFixture.id}). The factory merges the pull request into main. This cannot be undone from this page.`,
    tip: "abc",
  });
  expect(plain?.moving).toBe(false);
  expect(landingSaid(at({ step: "ready", tip: "abc" }))?.merge).toBeUndefined();
  expect(landingSaid(at({ step: "ready" }, ["merge"]))?.merge).toBeUndefined();
  const changed = landingSaid(at({ step: "ready", tip: "abc", changed: ["a.py", "b.py"], resolved: true }, ["merge"]));
  expect(changed?.changed).toEqual({
    said: "Bringing in main changed 2 files of this feature. The factory resolved the conflicts. Look before you merge.",
    files: ["a.py", "b.py"],
  });
  expect(changed?.merge?.body).toContain("Look before you merge.");
  expect(landingSaid(at({ step: "ready", tip: "abc", changed: ["a.py"] }))?.changed?.said).toBe(
    "Bringing in main changed 1 file of this feature. Look before you merge.",
  );
  const held = landingSaid(at({ step: "ready", tip: "abc", changed: ["a.py"], held: ["gate.py", "floor.json"] }, ["merge"]));
  expect(held?.held).toEqual({
    said: "Changes the factory's own safety code: 2 files. Look at these before merging.",
    files: ["gate.py", "floor.json"],
  });
  expect(held?.merge?.body).toContain(
    "Look before you merge. Changes the factory's own safety code: 2 files. Look at these before merging. This cannot",
  );
  expect(landingSaid(at({ step: "ready", held: ["gate.py"] }))?.held?.said).toBe(
    "Changes the factory's own safety code: 1 file. Look at these before merging.",
  );
  expect(landingSaid(at({ step: "ready", held: null }))?.held).toBeUndefined();
  expect(mergeConfirm(reviewFixture)).toBe(`merge ${reviewFixture.id} into main`);
});

test("a stopped merge says what stopped it in one line, and the way out when it cannot be tried again", () => {
  const conflict = landingSaid(at({ step: "stopped", stopped: { why: "conflict", files: ["a.py", "b.py"] } }));
  expect(conflict?.headline).toEqual(["Merge stopped.", "Nothing was merged."]);
  expect(conflict?.note).toBe("Main and this feature change the same lines in 2 files. Send it back for changes, or withdraw.");
  expect(conflict?.files).toEqual(["a.py", "b.py"]);
  expect(conflict?.steps.map((s) => s.state)).toEqual(["done", "failed", "todo", "todo"]);
  expect(conflict?.retry).toBe(false);
  const failed = landingSaid(
    at({ step: "stopped", check: { done: 21, total: 21, failed: ["lint", "tests"] }, stopped: { why: "check_failed" } }, ["retry_landing"]),
  );
  expect(failed?.note).toBe("The full check failed: lint, tests.");
  expect(failed?.steps.map((s) => s.state)).toEqual(["done", "done", "failed", "todo"]);
  expect(failed?.retry).toBe(true);
  expect(landingSaid(at({ step: "stopped", stopped: { why: "check_failed" } }, ["retry_landing"]))?.note).toBe("The full check failed.");
  expect(landingSaid(at({ step: "stopped", stopped: { why: "main_moved" } }))?.note).toContain("Main changed while");
  expect(landingSaid(at({ step: "stopped", stopped: { why: "refused", text: "branch is protected" } }))?.note).toBe(
    "GitHub refused the factory. branch is protected. Send it back for changes, or withdraw.",
  );
  expect(landingSaid(at({ step: "stopped", stopped: { why: "new_reason" } }))?.note).toContain("The factory hit an error.");
  expect(landingSaid(at({ step: "stopped" }))?.steps[0]?.state).toBe("failed");
});

test("where the factory cannot merge the page says so in plain words, and a merged feature is done", () => {
  const off = landingSaid(at({ step: "off", off: { why: "no_github" } }));
  expect(off?.headline).toEqual(["Accepted.", "The factory cannot merge here."]);
  expect(off?.note).toBe("This project is not connected to GitHub.");
  expect(off?.steps).toEqual([]);
  expect(landingSaid(at({ step: "off", off: { why: "publish_off", text: "Set publish = true" } }))?.note).toBe(
    "Publishing is turned off for this project. Set publish = true.",
  );
  expect(landingSaid(at({ step: "off" }))?.note).toBe("The factory cannot merge this feature here.");
  const merged = landingSaid({ ...reviewFixture, state: "merged", landing: { step: "merged", changed: ["a.py"] } });
  expect(merged?.headline).toEqual(["In main.", ""]);
  expect(merged?.steps.every((s) => s.state === "done")).toBe(true);
  expect(merged?.changed).toBeUndefined();
});
