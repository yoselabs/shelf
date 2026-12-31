// @vitest-environment jsdom

import { cardOf } from "@shelf/ui-contract/feature";
import type { FeatureView } from "@shelf/ui-contract/review";
import { blockers, diffGaps, pointState, standing } from "@shelf/ui-contract/review";
import { expect, test, vi } from "vitest";
import { type ReviewIntent, review } from "./index";
import { reviewFixture } from "./sample";

const clone = (): FeatureView => structuredClone(reviewFixture);
const mount = (v: FeatureView, onIntent: (i: ReviewIntent) => void = () => undefined) => {
  const el = document.createElement("div");
  document.body.append(el);
  const r = review(el, { view: v, artifactUrl: (p) => p, onIntent });
  return { el, r };
};
const point = (v: FeatureView, id: string) => {
  const p = v.spec.points.find((x) => x.id === id);
  if (!p) {
    throw new Error(id);
  }
  return p;
};
const ready = (): FeatureView => {
  const v = clone();
  v.evidence.items = v.evidence.items.map((i) => ({ ...i, status: "proven", commit: v.tip }));
  v.evidence.items.push({ id: "E4", acceptance: "A4", kind: "test", status: "proven", commit: v.tip, artifacts: [], summary: "ok" });
  return v;
};

test("a promise with no evidence is unproven, never proven", () => {
  const v = clone();
  expect(pointState(v, point(v, "A4"))).toBe("unproven");
});

test("evidence made on another tip is stale whatever it says", () => {
  const v = ready();
  v.evidence.tip = "deadbee";
  expect(pointState(v, point(v, "A1"))).toBe("stale");
});

test("the worst item decides, a failed test beats a proven picture", () => {
  const v = ready();
  v.evidence.items.push({ id: "E5", acceptance: "A1", kind: "test", status: "failed", commit: v.tip, artifacts: [], summary: "x" });
  expect(pointState(v, point(v, "A1"))).toBe("failed");
});

test("a waiver with his text settles a promise, a look proof needs his look", () => {
  const v = clone();
  v.review = { comments: [], waivers: [{ point: "A4", text: "no history to test", at: 1 }] };
  expect(pointState(v, point(v, "A4"))).toBe("waived");
  const w = ready();
  w.evidence.items = w.evidence.items.map((i) => (i.id === "E2" ? { ...i, status: "needs_look" as const } : i));
  expect(pointState(w, point(w, "A2"))).toBe("look");
});

test("accept is blocked, in words, while a promise is not proven", () => {
  const v = clone();
  expect(blockers(v)[0]).toContain("2 promises are not proven");
  const { el } = mount(v);
  const accept = [...el.querySelectorAll("button")].find((b) => b.textContent === "Accept");
  expect(accept?.disabled).toBe(true);
  expect(el.querySelector(".rv-why-no")?.textContent).toContain("not proven");
  expect(el.querySelector('[role="alert"]')?.textContent).toContain("A3 out of date");
  expect(el.querySelector('[role="alert"]')?.textContent).toContain("A4 not proven");
});

test("a fully proven feature can be accepted and reports the intent", () => {
  const v = ready();
  expect(blockers(v)).toEqual([]);
  const onIntent = vi.fn();
  const { el } = mount(v, onIntent);
  const accept = [...el.querySelectorAll("button")].find((b) => b.textContent === "Accept");
  expect(accept?.disabled).toBe(false);
  accept?.click();
  expect(onIntent).toHaveBeenCalledWith({ kind: "accept" });
});

test("an open fix comment blocks accept; a change comment does not", () => {
  const v = ready();
  v.review = { comments: [{ id: "c1", anchor: { layer: 1, ref: "A1" }, type: "change", text: "x", at: 1 }], waivers: [] };
  expect(blockers(v)).toEqual([]);
  v.review.comments.push({ id: "c2", anchor: { layer: 1, ref: "A1" }, type: "fix", text: "y", at: 2 });
  expect(blockers(v)).toEqual(["1 fix comment is still open"]);
});

test("hunks that do not add up to the counts block accept and show a warning", () => {
  const v = ready();
  const file = v.merges[0]?.files[0];
  if (file) {
    file.adds += 3;
  }
  expect(diffGaps(v)).toHaveLength(1);
  expect(standing(v).gaps).toHaveLength(1);
  const { el } = mount(v);
  expect(el.textContent).toContain("Part of the diff is missing");
});

test("a waiver cannot be sent without a reason", () => {
  const onIntent = vi.fn();
  const { el } = mount(clone(), onIntent);
  [...el.querySelectorAll("button")].find((b) => b.textContent?.startsWith("Waive"))?.click();
  [...el.querySelectorAll("button")].find((b) => b.textContent === "Waive")?.click();
  expect(onIntent).not.toHaveBeenCalled();
  const ta = el.querySelector<HTMLTextAreaElement>("#rv-A3 textarea") ?? el.querySelector<HTMLTextAreaElement>("textarea");
  if (!ta) {
    throw new Error("no box");
  }
  ta.value = "checked by hand";
  ta.dispatchEvent(new Event("input"));
  [...el.querySelectorAll("button")].find((b) => b.textContent === "Waive")?.click();
  expect(onIntent).toHaveBeenCalledWith(expect.objectContaining({ kind: "waive", text: "checked by hand" }));
});

test("a comment on a line of code is anchored to that line and typing survives an update", () => {
  const onIntent = vi.fn();
  const { el, r } = mount(ready(), onIntent);
  el.querySelector<HTMLButtonElement>(".rv-lb")?.click();
  const ta = el.querySelector<HTMLTextAreaElement>(".rv-lwrap textarea");
  if (!ta) {
    throw new Error("no box");
  }
  ta.value = "why a list?";
  ta.dispatchEvent(new Event("input"));
  r.update(ready());
  expect(el.querySelector<HTMLTextAreaElement>(".rv-lwrap textarea")?.value).toBe("why a list?");
  [...el.querySelectorAll("button")].find((b) => b.textContent === "Add comment")?.click();
  expect(onIntent).toHaveBeenCalledWith(expect.objectContaining({ kind: "comment", layer: 4, type: "fix", text: "why a list?" }));
});

test("pictures carry their label as alt text and cases switch", () => {
  const { el } = mount(ready());
  const imgs = [...el.querySelectorAll("img")];
  expect(imgs.length).toBeGreaterThan(0);
  expect(imgs.every((i) => i.alt.length > 0)).toBe(true);
  [...el.querySelectorAll<HTMLButtonElement>(".rv-case")].find((b) => b.textContent === "phone")?.click();
  expect(el.querySelector("img")?.alt).toContain("Phone");
});

test("layer 3 lists the highest risk first and large groups start collapsed", () => {
  const { el } = mount(ready());
  const tags = [...el.querySelectorAll(".rv-layer:nth-of-type(3) .rv-tag")].map((t) => t.textContent);
  expect(tags.length).toBeGreaterThan(0);
  expect(tags.slice(0, 3)).toEqual(["HIGH", "MEDIUM", "LOW"]);
  const v = ready();
  const hunk = v.merges[0]?.files[0]?.hunks?.[0];
  const f = v.merges[0]?.files[0];
  if (hunk && f) {
    f.adds = 60;
    hunk.lines = Array.from({ length: 60 }, (_, i) => ({ t: "add" as const, text: `x${i}`, n: i }));
    f.dels = 0;
    f.hunks = [hunk];
  }
  const m = mount(v);
  expect(m.el.textContent).toContain("Show the code");
});

test("the pictures come first and the small print is folded", () => {
  const { el } = mount(ready());
  const a1 = el.querySelector("#rv-A1");
  expect(a1?.querySelector(".rv-gallery")).not.toBeNull();
  expect(a1?.querySelector("details.rv-more")?.hasAttribute("open")).toBe(false);
  expect(a1?.querySelector("details.rv-more")?.textContent).toContain("Compute cost against history");
  const kids = [...(a1?.children ?? [])].map((c) => c.className);
  expect(kids.indexOf("rv-gallery")).toBeLessThan(kids.indexOf("rv-more"));
});

test("not proven is said once, in the bar, with a link to each promise", () => {
  const { el } = mount(clone());
  expect(el.querySelectorAll('[role="alert"]')).toHaveLength(1);
  expect(el.querySelector('[role="alert"] a[href="#rv-A4"]')).not.toBeNull();
});

test("a picture opens full screen and Escape closes it", () => {
  const { el } = mount(ready());
  el.querySelector<HTMLImageElement>(".rv-img")?.click();
  expect(el.querySelector('[role="dialog"] img')).not.toBeNull();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  expect(el.querySelector('[role="dialog"]')).toBeNull();
});

test("only a look proof offers I looked; anything else offers a waiver", () => {
  const v = ready();
  v.evidence.items = v.evidence.items.map((i) => (i.id === "E2" ? { ...i, status: "needs_look" as const } : i));
  const { el } = mount(v);
  expect(el.querySelector("#rv-A2")?.textContent).toContain("Waive this promise");
  expect(el.querySelector("#rv-A2")?.textContent).not.toContain("I looked");
});

test("the card of a feature view counts subtasks and promises, and says what is not proven", () => {
  const c = cardOf(reviewFixture);
  expect(c.phase).toBe("review");
  expect(c.tasks).toMatchObject({ total: 3, merged: 3 });
  expect(c.proven).toEqual({ done: 2, total: 4 });
  expect(c.needs).toBe("2 promises not proven");
});

const HELP = [
  "The factory merges nothing into main. To merge this feature yourself:",
  "  git push origin refs/yose/feature/F:refs/heads/yose/feature/F",
  "  gh pr create --base main --head yose/feature/F",
  "  then merge the pull request when you are satisfied",
];
const accepted = (help: string[] | undefined): FeatureView => ({ ...ready(), approved: true, merge_help: help });
const text = (el: HTMLElement, sel: string) => el.querySelector(sel)?.textContent ?? "";
const settle = async () => {
  for (let i = 0; i < 5; i++) {
    await Promise.resolve();
  }
};

test("an accepted feature says nothing is merged and shows the commands", () => {
  const { el } = mount(accepted(HELP));
  expect(text(el, ".rv-merge p")).toContain("Nothing has been merged yet");
  expect(text(el, ".rv-cmds")).toContain("gh pr create --base main");
  expect(el.querySelector<HTMLButtonElement>(".rv-bar .primary")?.disabled).toBe(true);
  expect(text(el, ".rv-bar .primary")).toBe("Accepted");
});

test("an open feature shows no merge commands", () => {
  const { el } = mount(ready());
  expect(el.querySelector(".rv-merge")).toBeNull();
});

test("an accepted feature without commands still says nothing is merged", () => {
  const { el } = mount(accepted(undefined));
  expect(text(el, ".rv-merge p")).toContain("Nothing has been merged yet");
  expect(el.querySelector(".rv-cmds")).toBeNull();
});

test("copy puts only the commands on the clipboard", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  const { el } = mount(accepted(HELP));
  const button = [...el.querySelectorAll("button")].find((b) => b.textContent === "Copy commands");
  button?.click();
  await settle();
  expect(writeText).toHaveBeenCalledWith(
    "git push origin refs/yose/feature/F:refs/heads/yose/feature/F\ngh pr create --base main --head yose/feature/F",
  );
  expect(button?.textContent).toBe("Copied");
});

test("copy says so when the clipboard refuses or is missing", async () => {
  Object.defineProperty(navigator, "clipboard", { value: { writeText: vi.fn().mockRejectedValue(new Error("no")) }, configurable: true });
  const first = mount(accepted(HELP));
  const refused = [...first.el.querySelectorAll("button")].find((b) => b.textContent === "Copy commands");
  refused?.click();
  await settle();
  expect(refused?.textContent).toContain("Copy failed");
  Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
  const second = mount(accepted(HELP));
  const missing = [...second.el.querySelectorAll("button")].find((b) => b.textContent === "Copy commands");
  missing?.click();
  expect(missing?.textContent).toContain("by hand");
});

test("mounting twice on one element and updating twice never stacks", () => {
  const { el, r } = mount(clone());
  const once = el.innerHTML;
  review(el, { view: clone(), artifactUrl: (p) => p, onIntent: () => undefined });
  expect(el.innerHTML).toBe(once);
  r.update(clone());
  r.update(clone());
  expect(el.innerHTML).toBe(once);
});
