import { expect, test } from "vitest";
import { featureAddress, featureAt } from "./address";

test("a feature's review has its own address, and anything else in the address opens nothing", () => {
  expect(featureAddress("F-20261231-c21c")).toBe("#feature/F-20261231-c21c");
  expect(featureAt(featureAddress("F-20261231-c21c"))).toBe("F-20261231-c21c");
  expect(featureAt("")).toBeUndefined();
  expect(featureAt("#other")).toBeUndefined();
  expect(featureAt("#feature/")).toBeUndefined();
  expect(featureAt("#feature/a%2F..%2Fb")).toBeUndefined();
});
