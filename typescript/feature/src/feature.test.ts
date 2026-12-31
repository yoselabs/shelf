// @vitest-environment jsdom

import { progressText } from "@shelf/ui-contract/feature";
import { expect, test, vi } from "vitest";
import { featureBoard } from "./index";
import { featureCards } from "./sample";

test("the progress text comes from the counts and says what is stuck", () => {
  expect(progressText({ total: 8, merged: 5, running: 2, stuck: 1, waiting: 0 })).toBe("5 of 8 merged · 1 stuck · 2 running");
  expect(progressText({ total: 3, merged: 3, running: 0, stuck: 0, waiting: 0 })).toBe("3 of 3 merged");
});

test("one card per feature, in its phase column, with subtasks only as a bar inside", () => {
  const el = document.createElement("div");
  featureBoard(el, { cards: featureCards });
  expect(el.querySelectorAll(".yfb-card")).toHaveLength(featureCards.length);
  expect(el.querySelector('[data-phase="review"] .yfb-card')?.textContent).toContain("Badge for unusually costly runs");
  const bar = el.querySelector('[data-id="F-20261231-e5f6"] .yfb-bar');
  expect(bar?.getAttribute("aria-label")).toContain("1 stuck");
  expect(el.textContent).not.toContain("T6 title");
});

test("a feature in review shows how many promises are proven, and selecting reports the card", () => {
  const el = document.createElement("div");
  const onSelect = vi.fn();
  featureBoard(el, { cards: featureCards, onSelect });
  const card = el.querySelector<HTMLElement>('[data-id="F-20261231-a1b2"]');
  expect(card?.textContent).toContain("2 of 4 promises proven");
  card?.click();
  expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "F-20261231-a1b2" }));
});

test("cost shows only near the budget", () => {
  const el = document.createElement("div");
  featureBoard(el, { cards: featureCards });
  expect(el.querySelector('[data-id="F-20261231-e5f6"]')?.textContent).toContain("$6.40 / $8.00");
  expect(el.querySelector('[data-id="F-20261231-0a1b"]')?.textContent).not.toContain("$2.20");
});

test("mounting twice on one element and updating twice never stacks", () => {
  const el = document.createElement("div");
  const f = featureBoard(el, { cards: featureCards });
  const once = el.innerHTML;
  featureBoard(el, { cards: featureCards });
  expect(el.innerHTML).toBe(once);
  f.update(featureCards);
  f.update(featureCards);
  expect(el.innerHTML).toBe(once);
});
