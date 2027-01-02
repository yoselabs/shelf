import { cardOf } from "@shelf/ui-contract/feature";
import type { FeatureView } from "@shelf/ui-contract/review";
import { expect, test } from "vitest";
import { codeOf, promiseState, reviewSaid, sendBackBody, type Visit } from "./model";
import { reviewFixture } from "./sample";

const none: Visit = { drafts: [] };
const draft = { id: "d1", about: "The threshold", ref: "A3", layer: 1 as const, text: "Make it 3" };
const proven = (v: FeatureView): FeatureView => ({
  ...v,
  spec: { ...v.spec, points: v.spec.points.slice(0, 2) },
});

test("a blocked feature says what stands in the way, worst first, and offers no acceptance", () => {
  const s = reviewSaid(reviewFixture, none);
  expect(s.stand).toBe("blocked");
  expect(s.title).toBe("Feature: Badge for unusually costly runs");
  expect(s.headline).toEqual([
    "You cannot accept this feature yet.",
    "The proof of 1 promise is older than the code and 1 promise has no proof.",
  ]);
  expect(s.can).toEqual({ accept: false, sendBack: false, decide: true, comment: true, withdraw: false });
  expect(s.eyes.map((r) => r.id)).toEqual(["p:A3", "p:A4", "r:3", "r:4"]);
  expect(s.eyes[0]).toMatchObject({
    line: "The proof is older than the code: Threshold read from yose.toml [cost] badge_ratio (made on an older commit)",
    tone: "warn",
  });
  expect(s.eyes[1]).toMatchObject({ line: "Nothing proves this yet", extra: ["It should be proven by a test."], acts: ["waive"] });
  expect(s.smallRisks.map((r) => r.id)).toEqual(["r:5"]);
  expect(s.silence).toBeNull();
});

test("proven promises are folded with what proves them, pictures first", () => {
  const s = reviewSaid(reviewFixture, none);
  expect(s.gets.map((r) => [r.point, r.line])).toEqual([
    ["A1", "Shown in 6 pictures"],
    ["A2", "Proven by a test: Clicking the badge opens the costliest step"],
  ]);
  const a1 = s.gets[0];
  expect(a1?.thumb?.caption).toBe("Run board after: the $3.10 run carries a “2.4× usual cost” badge");
  expect(a1?.proof.cases.map((c) => [c.title, c.before.length, c.after.length])).toEqual([
    ["", 1, 1],
    ["Empty", 1, 1],
    ["Phone", 1, 1],
  ]);
  expect(a1?.proof.cases[2]?.after[0]?.caption).toContain("at 390 by 844");
  expect(a1?.builtBy).toEqual(["Compute cost against history", "Badge on the run card"]);
  expect(s.eyes[0]?.is === "promise" ? s.eyes[0].proof.outputs[0]?.text : "").toBe("cost.badge_ratio = 2.0");
});

test("a ready feature says how it is proven and asks first when risks are open", () => {
  const s = reviewSaid(proven(reviewFixture), none);
  expect(s.headline).toEqual(["You can accept this feature.", "All 2 promises are proven, but 2 risks are worth reading first."]);
  expect(s.can.accept).toBe(true);
  expect(s.acceptAsks).toEqual({
    title: "Accept with 2 open risks?",
    body: `${reviewFixture.title} (${reviewFixture.id}). 2 risks are open. Nothing is merged.`,
    confirm: "Accept",
  });
  const calm = reviewSaid({ ...proven(reviewFixture), findings: [] }, none);
  expect(calm.headline[1]).toBe("All 2 promises are proven.");
  expect(calm.acceptAsks).toMatchObject({ title: "Accept this feature?", confirm: "Accept" });
  expect(reviewSaid({ ...proven(reviewFixture), findings: [], publish: "on" }, none).acceptAsks).toMatchObject({
    title: "Open a pull request for this feature?",
    confirm: "Open pull request",
  });
  expect(calm.silence).toBe("No risks or notes were reported. This page cannot tell whether a reviewer looked.");
  const empty = reviewSaid({ ...reviewFixture, findings: [], spec: { revision: 1, points: [] } }, none);
  expect(empty.headline[1]).toBe("It has no written promises, so nothing here is proven.");
});

test("each stand has its own two sentences", () => {
  const ok = { ...proven(reviewFixture), findings: [] };
  const of = (v: FeatureView, visit: Visit = none) => reviewSaid(v, visit);
  expect(of(ok, { drafts: [], newestTip: "other" }).stand).toBe("changed");
  expect(of(ok, { drafts: [draft], newestTip: "other" }).can).toEqual({
    accept: false,
    sendBack: false,
    decide: false,
    comment: false,
    withdraw: false,
  });
  expect(of({ ...ok, state: "merged" }).headline[0]).toBe("This feature is merged.");
  expect(of({ ...ok, approved: true, merge_help: ["To merge:", "  git push origin x", "  gh pr create", "then merge"] })).toMatchObject({
    stand: "accepted",
    mergeCommands: ["git push origin x", "gh pr create"],
  });
  expect(of(ok, { drafts: [], sentBack: 2 }).headline[0]).toBe("You sent this feature back with 2 comments.");
  expect(of(ok, { drafts: [], acceptSent: true }).headline).toEqual(["Your acceptance is sent.", "The factory has not confirmed it yet."]);
  expect(of({ ...ok, state: "building", tasks: [{ key: "T", title: "t", state: "running", serves: [] }] }).headline[1]).toBe(
    "1 subtask is still open.",
  );
  expect(of({ ...ok, state: "checking" }).headline[1]).toBe("The whole feature is being checked.");
  expect(of({ ...ok, state: "stuck" }).headline[1]).toBe("It is stuck and waits for you.");
  expect(of({ ...ok, state: "proving" })).toMatchObject({ stand: "proving", can: { accept: false } });
  const unsent = of(ok, { drafts: [draft] });
  expect(unsent.headline[0]).toBe("You have 1 comment that is not sent.");
  expect(unsent.can).toMatchObject({ accept: false, sendBack: true });
  expect(unsent.sendBackAsks?.body).toContain("the factory starts 1 more");
  expect(of({ ...ok, approved: true }, { drafts: [draft] }).sendBackAsks?.body).toContain("Your acceptance is taken back.");
  expect(of(ok, { drafts: [draft, draft] }).headline[0]).toBe("You have 2 comments that are not sent.");
});

test("an old comment does not block, and a waiver never hides a failed proof", () => {
  const ok = { ...proven(reviewFixture), findings: [] };
  const old = { id: "c1", anchor: { layer: 1 as const, ref: "A1" }, type: "fix" as const, text: "done long ago", at: 5 };
  const s = reviewSaid({ ...ok, review: { comments: [old], waivers: [] } }, none);
  expect(s.stand).toBe("ready");
  expect(s.before).toEqual([{ id: "c1", text: "done long ago", at: 5 }]);
  const failed: FeatureView = {
    ...reviewFixture,
    evidence: {
      ...reviewFixture.evidence,
      items: reviewFixture.evidence.items.map((i) => (i.acceptance === "A2" ? { ...i, status: "failed" } : i)),
    },
    review: { comments: [], waivers: [{ point: "A2", text: "fine", at: 1, kind: "waived" }] },
  };
  const a2 = failed.spec.points[1];
  expect(a2 ? promiseState(failed, a2) : "").toBe("failed");
  expect(reviewSaid(failed, none).headline[1]).toBe(
    "1 promise failed its check, the proof of 1 promise is older than the code and 1 promise has no proof.",
  );
});

test("promises the owner decided, looks, and odd states are said in words", () => {
  const items = reviewFixture.evidence.items;
  const v: FeatureView = {
    ...reviewFixture,
    state: "proving",
    spec: {
      revision: 3,
      points: [
        ...reviewFixture.spec.points,
        { id: "A5", text: "Looks right.", proof_kind: "look", status: "needs_look", evidence: [] },
        { id: "A6", text: "Feels right.", proof_kind: "look", status: "proven", evidence: [] },
        { id: "A7", text: "Nobody builds this.", proof_kind: "recording", status: "unproven", evidence: [] },
      ],
    },
    tasks: [...reviewFixture.tasks, { key: "T9", title: "Later", state: "deferred", serves: ["A4"] }],
    evidence: {
      tip: reviewFixture.tip,
      items: [
        ...items.map((i) => (i.acceptance === "A2" ? { ...i, status: "waived" as const, summary: "" } : i)),
        { id: "E5", acceptance: "A5", kind: "look", status: "needs_look", commit: "x", summary: "", artifacts: [] },
        {
          id: "E6",
          acceptance: "A6",
          kind: "look",
          status: "proven",
          commit: "x",
          summary: "",
          artifacts: [{ path: "z.bin", mime: "application/zip", role: "case" }],
        },
      ],
    },
    review: {
      comments: [],
      waivers: [
        { point: "A2", text: "covered elsewhere", at: 1, kind: "waived" },
        { point: "A6", text: "saw it", at: 2, kind: "looked" },
      ],
    },
  };
  const s = reviewSaid(v, none);
  const row = (id: string) => [...s.eyes, ...s.gets].find((r) => r.id === id);
  expect(row("p:A2")).toMatchObject({ state: "waived", line: "You accepted it without proof: covered elsewhere" });
  expect(row("p:A6")).toMatchObject({ state: "looked", line: "You looked: saw it", proof: { odd: ["z.bin"] } });
  expect(row("p:A5")).toMatchObject({
    line: "Only a person can judge this",
    acts: ["looked", "waive"],
    extra: ["The factory sent no picture and no steps. Try it in the feature yourself before you confirm."],
  });
  expect(row("p:A4")).toMatchObject({ line: "The subtask for it was left out: Later" });
  expect(row("p:A7")).toMatchObject({ line: "No subtask was planned for it", code: null });
  expect(row("p:A3")).toMatchObject({ extra: ["The factory is working on the proofs. You only need to act if this stays."] });
  expect(s.headline[1]).toBe(
    "The proof of 1 promise is older than the code, 2 promises have no proof and 1 promise waits for you to look.",
  );
  expect(s.changes.at(-1)).toMatchObject({ title: "Later", line: "Left out of this feature" });
  expect(s.about.find((a) => a.id === "tasks")?.value).toBe("3 merged, 1 left out");
  expect(s.about.find((a) => a.id === "cost")?.value).toContain("some subtasks not priced");
  const stale = reviewSaid({ ...reviewFixture, evidence: { ...reviewFixture.evidence, tip: "old" } }, none);
  expect(stale.headline[1]).toBe("The proofs of 3 promises are older than the code and 1 promise has no proof.");
  const two = reviewSaid(
    { ...v, evidence: { tip: v.tip, items: v.evidence.items.map((i) => ({ ...i, status: "failed" as const })) } },
    none,
  );
  expect(two.headline[1]).toContain("promises failed their check");
});

test("what changed is one row per subtask, and each note is said once", () => {
  const s = reviewSaid(reviewFixture, none);
  expect(s.changes.map((c) => c.title)).toEqual(
    reviewFixture.merges.map((m) => reviewFixture.tasks.find((t) => t.key === m.task)?.title ?? "Fixes made while merging"),
  );
  const all = JSON.stringify(s);
  for (const f of reviewFixture.findings) {
    expect(all.split(JSON.stringify("text" in f ? f.text : f.what).slice(1, -1))).toHaveLength(2);
  }
  expect(s.changes[0]?.facts.map((f) => f.label)).toEqual(["Files", "Commits"]);
  expect(s.about.map((a) => a.value)).toEqual(["$4.20", "3 merged", "3", "9f3c2e1", "F-20261231-a1b2"]);
  const bare = reviewSaid({ ...reviewFixture, findings: [], tasks: reviewFixture.tasks.map((t) => ({ ...t, cost: null })) }, none);
  expect(bare.changes[0]?.line).toMatch(/^Changes \d+ files?: \d+ lines? added, /);
  expect(bare.about[0]?.value).toBe("Not priced");
});

test("code opens for the row that raised doubt, and a comment is sent with words an agent can read", () => {
  const s = reviewSaid(reviewFixture, none);
  const risk = s.eyes.find((r) => r.is === "risk");
  if (risk?.is !== "risk" || !risk.code) {
    throw new Error("no risk with code");
  }
  expect(risk).toMatchObject({
    by: "An AI reviewer",
    where: "src/yosefactory/serve/model.py:14",
    ref: "src/yosefactory/serve/model.py:14",
  });
  const files = codeOf(reviewFixture, risk.code);
  expect(files.some((f) => f.path === "src/yosefactory/serve/model.py" && f.open)).toBe(true);
  expect(
    files
      .flatMap((f) => f.parts)
      .flatMap((p) => p.lines)
      .some((l) => l.mark === "added" && l.newNo !== undefined),
  ).toBe(true);
  expect(
    files
      .flatMap((f) => f.parts)
      .flatMap((p) => p.lines)
      .some((l) => l.mark === "removed" && l.oldNo !== undefined),
  ).toBe(true);
  const change = s.changes[0];
  expect(change?.code ? codeOf(reviewFixture, change.code).every((f) => f.subtask === "") : false).toBe(true);
  expect(sendBackBody([draft])).toEqual([{ type: "change", text: "Make it 3", layer: "1", ref: "A3" }]);
  const gap: FeatureView = {
    ...reviewFixture,
    merges: reviewFixture.merges.map((m) => ({
      ...m,
      files: m.files.map((f) => ({
        ...f,
        adds: f.adds + 1,
        hunks: f.hunks?.map((h) => ({ ...h, lines: h.lines.map((l) => ({ ...l, n: 0 })) })),
      })),
    })),
  };
  const g = reviewSaid(gap, none);
  expect(g.eyes.at(-1)).toMatchObject({ is: "gap", title: "Part of the code could not be shown" });
  const first = g.changes[0]?.code;
  expect(first ? codeOf(gap, first)[0]?.parts[0]?.lines[0] : {}).not.toHaveProperty("newNo");
  expect(reviewSaid({ ...proven(gap), findings: [] }, none).acceptAsks.body).toContain("Part of the code could not be shown.");
});

test("repeated merges of a subtask count once, merges that are no subtask are one line, and shared files come first", () => {
  const [a, b] = reviewFixture.merges;
  if (!(a && b)) {
    throw new Error("the fixture needs two merges");
  }
  const path = a.files[0]?.path ?? "";
  const shared = { ...b, files: [...b.files, { path, adds: 2, dels: 0 }], repairs: 2 };
  const view: FeatureView = {
    ...reviewFixture,
    tasks: reviewFixture.tasks.map((t) => ({ ...t, run: 2 })),
    merges: [{ ...a, merge_sha: "old" }, { ...a, task: "integration", merge_sha: "i1" }, a, shared],
  };
  const s = reviewSaid(view, none);
  expect(s.changes.map((c) => c.id)).toEqual([`${a.merge_sha}:${a.task}`, `${b.merge_sha}:${b.task}`]);
  expect(s.otherChanges).toContain("1 more merge is not a subtask");
  expect(s.look[0]).toMatchObject({ path, line: "Changed by 2 subtasks, one after another" });
  expect(s.changes[1]?.facts.map((f) => f.value)).toEqual(
    expect.arrayContaining(["2, so it did not pass the first time", "2 merge conflicts were fixed by the factory while merging this"]),
  );
  expect(s.files.find((f) => f.path === path)?.line).toContain("by 2 subtasks");
  expect(reviewSaid({ ...view, merges: [] }, none)).toMatchObject({ changesNote: "", look: [], files: [], otherChanges: null });
});

test("the line under Accept says what the factory does next, by whether it publishes", () => {
  const said = (publish: FeatureView["publish"]) => reviewSaid({ ...reviewFixture, publish }, none).acceptSaid;
  expect(said("on")).toContain("opens a pull request, which you merge yourself");
  expect(said("off")).toContain("gives you the commands to merge");
  expect(said(undefined)).toBe("Accepting merges nothing.");
});

test("a promise leads with its plain sentence, keeps the exact wording, and explains the decisions it names", () => {
  const [first, ...rest] = reviewFixture.spec.points;
  if (!first) {
    throw new Error("the fixture needs a promise");
  }
  const view: FeatureView = {
    ...reviewFixture,
    decisions: [{ id: "D3", text: "The usual cost is a median.", value: "median of finished runs" }],
    spec: { ...reviewFixture.spec, points: [{ ...first, plain: "Costly runs get a badge.", decisions: ["D3", "D9"] }, ...rest] },
  };
  const row = [...reviewSaid(view, none).eyes, ...reviewSaid(view, none).gets].find((r) => r.is === "promise" && r.point === first.id);
  expect(row).toMatchObject({
    title: "Costly runs get a badge.",
    exact: first.text,
    decided: [{ id: "D3", text: "The usual cost is a median. Decided: median of finished runs" }],
  });
  const old = reviewSaid(reviewFixture, none);
  expect([...old.eyes, ...old.gets].find((r) => r.is === "promise")).toMatchObject({ exact: "", decided: [] });
});

test("a broken feature becomes a broken card, and an unknown state still makes a card", () => {
  const view = { ...reviewFixture, state: "broken", broken: "cannot parse", tasks: [], can: [] };
  expect(cardOf(view)).toMatchObject({ phase: "building", broken: "cannot parse" });
  expect(cardOf({ ...view, broken: null }).broken).toBe("");
  expect(cardOf({ ...reviewFixture, state: "some_new_state" })).toMatchObject({ phase: "building" });
  expect(cardOf({ ...reviewFixture, state: "some_new_state" }).broken).toBeUndefined();
});
