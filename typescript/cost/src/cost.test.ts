// @vitest-environment jsdom
import { expect, test } from "vitest";
import { cost } from "./index";

test("unknown usage is ? and counted apart; over-budget is flagged", () => {
  const el = document.createElement("div");
  cost(el, [
    { run: "a", spent: null },
    { run: "b", spent: 1.1, budgetUsd: 1 },
  ]);
  expect(el.textContent).toContain("total $1.10 + 1 unknown");
  expect(el.querySelector('[data-unknown="true"]')).not.toBeNull();
  expect(el.querySelector('[data-over="true"]')).not.toBeNull();
  expect(el.textContent).not.toContain("$0.00");
});

test("mounting twice on one element and updating twice never stacks", () => {
  const el = document.createElement("div");
  const rows = [{ run: "a", spent: 1 }];
  const c = cost(el, rows);
  const once = el.innerHTML;
  cost(el, rows);
  expect(el.innerHTML).toBe(once);
  c.update(rows);
  c.update(rows);
  expect(el.innerHTML).toBe(once);
});
