import { expect, test } from "vitest";
import { totalSpent } from "./index";

test("unknown spend is counted apart and never added as zero", () => {
  expect(totalSpent([{ run: "a", spent: null }, { run: "b", spent: 1.5 }, { run: "c", spent: 2 }])).toEqual({ known: 3.5, unknown: 1 });
});
