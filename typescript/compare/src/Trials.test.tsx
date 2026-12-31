// @vitest-environment jsdom

import { stage } from "@shelf/ui-kit/testing";
import { expect, test, vi } from "vitest";
import { compareFixture } from "./fixture";
import type { Trial } from "./index";
import { trialsSaid } from "./model";
import { Trials } from "./Trials";

const dom = stage();
const { a, b } = compareFixture;
const one = [{ caseId: "c-1", title: "Fix retry backoff", trials: [a, b] }];

test("a comparison opens with which way did better and why", () => {
  const said = trialsSaid(one);
  expect(said.headline).toBe("1 task was run two ways.");
  const c = said.cases[0];
  expect(c?.names).toEqual({ a: "Plan, change, verify", b: "Change, verify" });
  expect(c?.verdict).toBe("Plan, change, verify did better: it was merged and the other failed at Verify.");
  expect(c?.measures.map((m) => m.label)).toEqual([
    "Outcome",
    "Time",
    "Cost",
    "New tokens",
    "Failed commands",
    "Attempts",
    "Files changed",
    "Steps",
  ]);
  expect(c?.measures.find((m) => m.id === "time")).toMatchObject({
    a: "14m",
    b: "22m",
    better: "a",
    note: "Plan, change, verify: 8m less time",
  });
  expect(c?.measures.find((m) => m.id === "files")).toMatchObject({ better: null, note: "Plan, change, verify: 4 fewer" });
  expect(c?.measures.at(-1)?.b).toBe("Change, Verify (retried)");
});

test("the verdict says when nothing separates two runs, when one is still going, and names runs of one workflow by number", () => {
  const same: Trial = { ...a, id: "run-43", n: 3 };
  const c = trialsSaid([{ caseId: "c", title: "t", trials: [b, a, same] }]).cases[0];
  expect(c?.names).toEqual({ a: "Run 1", b: "Run 3" });
  expect(c?.verdict).toBe("Nothing clear separates the two runs.");
  expect(c?.more).toBe("This task has run 3 times. The two latest runs are compared.");
  expect(c?.measures.find((m) => m.id === "cost")).toMatchObject({ better: null, note: "The same" });
  const going = trialsSaid([{ caseId: "c", title: "t", trials: [a, { ...b, outcome: "running", costUsd: null, filesChanged: undefined }] }])
    .cases[0];
  expect(going?.verdict).toBe(
    "Plan, change, verify did better: it was merged and the other still running. One run is still going, so this can change.",
  );
  expect(going?.measures.find((m) => m.id === "cost")).toMatchObject({ b: "Not reported", better: null, note: "" });
  const stopped = trialsSaid([
    {
      caseId: "c",
      title: "t",
      trials: [
        { ...a, outcome: "stopped" },
        { ...b, failedAt: undefined },
      ],
    },
  ]).cases[0];
  expect(stopped?.measures[0]).toMatchObject({ a: "Stopped", b: "Failed" });
  expect(stopped?.verdict).toBe("Plan, change, verify did better: 1 of its commands failed against 4.");
  const cheaper = trialsSaid([{ caseId: "c", title: "t", trials: [{ ...a, failedCommands: 4, outcome: "failed" }, b] }]).cases[0];
  expect(cheaper?.verdict).toBe("Plan, change, verify did better: it cost $0.42 against $0.61.");
  const both = trialsSaid([
    {
      caseId: "c",
      title: "t",
      trials: [
        { ...a, outcome: "running" },
        { ...a, id: "x", n: 2, outcome: "running" },
      ],
    },
  ]).cases[0];
  expect(both?.verdict).toBe("One run is still going, and nothing separates them yet.");
});

test("the screen is a table per task, offers only runs that can be opened, and says when there is nothing", () => {
  const onOpen = vi.fn();
  dom.render(<Trials cases={one} note="Trial gate-first: v4 beat v3" canOpen={(id) => id === "run-42"} onOpen={onOpen} />);
  expect(dom.host.querySelector("caption")?.textContent).toBe("Plan, change, verify against Change, verify");
  expect(dom.host.querySelectorAll("tbody tr")).toHaveLength(8);
  expect(dom.host.textContent).toContain("Trial gate-first: v4 beat v3");
  expect([...dom.host.querySelectorAll("button")].map((x) => x.textContent)).toEqual(["Open the run of Change, verify"]);
  dom.press("Open the run of Change, verify");
  expect(onOpen).toHaveBeenCalledWith("run-42");
  dom.render(<Trials cases={[{ caseId: "c", title: "t", trials: [a] }]} />);
  expect(dom.host.textContent).toContain("No task has been run two ways yet.");
  expect(dom.host.textContent).toContain("No trials yet.");
  expect(dom.host.querySelector("button")).toBeNull();
});
