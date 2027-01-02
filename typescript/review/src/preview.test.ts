import type { FeatureView, Preview } from "@shelf/ui-contract/review";
import { expect, test } from "vitest";
import { previewSaid } from "./preview";
import { reviewFixture } from "./sample";

const art = (p: string) => `art/${p}`;
const at = (preview: Preview): FeatureView => ({ ...reviewFixture, preview });

test("a feature without a preview shows none, and a ready one gives links and picture pairs", () => {
  expect(previewSaid(reviewFixture, art)).toBeUndefined();
  expect(previewSaid({ ...reviewFixture, preview: null }, art)).toBeUndefined();
  const said = previewSaid(
    at({
      state: "ready",
      tip: reviewFixture.tip,
      links: [
        { label: "Open the map", url: "https://host.example/next.html" },
        { label: "", url: "https://host.example/other" },
        { label: "Bad", url: "http://host.example/plain" },
        { label: "Worse", url: "javascript:alert(1)" },
      ],
      pictures: [
        { label: "Message", before: "shots/before.png", after: "shots/after.png" },
        { label: "Map", after: "api/features/F-1/preview/map.png" },
        { label: "Empty", after: "" },
      ],
    }),
    art,
  );
  expect(said?.note).toBeUndefined();
  expect(said?.links).toEqual([
    { label: "Open the map", url: "https://host.example/next.html" },
    { label: "Open preview", url: "https://host.example/other" },
  ]);
  expect(said?.pairs).toEqual([
    { label: "Message", before: "art/shots/before.png", after: "art/shots/after.png" },
    { label: "Map", before: undefined, after: "api/features/F-1/preview/map.png" },
  ]);
});

test("a preview says in a few words when it is building, failed or older than the feature", () => {
  expect(previewSaid(at({ state: "building", links: null, pictures: null }), art)).toEqual({
    note: { said: "Preview is building.", tone: undefined },
    why: undefined,
    links: [],
    pairs: [],
  });
  const failed = previewSaid(at({ state: "failed", text: "The build stopped: missing asset." }), art);
  expect(failed?.note).toEqual({ said: "Preview failed.", tone: "bad" });
  expect(failed?.why).toBe("The build stopped: missing asset.");
  expect(previewSaid(at({ state: "failed" }), art)?.why).toBeUndefined();
  expect(previewSaid(at({ state: "ready", tip: "older" }), art)?.note).toEqual({
    said: "This preview is older than the feature.",
    tone: "warn",
  });
  expect(previewSaid(at({ state: "ready", tip: null }), art)?.note).toBeUndefined();
});
