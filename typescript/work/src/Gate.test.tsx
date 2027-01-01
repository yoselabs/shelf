// @vitest-environment jsdom

import { gateFailed, gateRunning, gateWaiting } from "@shelf/ui-contract/gateSample";
import { stage } from "@shelf/ui-kit/testing";
import { expect, test } from "vitest";
import { Gate } from "./Gate";
import { gateSaid } from "./gate";

const dom = stage();
const T = gateRunning.at;

test("a running check says the unusual thing first and lists only the steps that need a look", () => {
  dom.render(<Gate gate={gateRunning} now={T} />);
  expect(dom.host.querySelector("p")?.textContent).toBe("Step test is 3x its usual time");
  const rows = [...dom.host.querySelectorAll(".k-item")].map((r) => r.textContent);
  expect(rows).toEqual([
    "testRunning, 3m 05s so far, after waiting 15s. Usually 1m 00s over 18 runs",
    "docsWaiting for a free slot on the machine",
  ]);
  dom.press("Show the other steps (4)");
  expect(dom.host.textContent).toContain("Reused an earlier result: receipt 3fa9");
  dom.press("When each step ran");
  expect([...dom.host.querySelectorAll(".k-track")].map((t) => t.getAttribute("aria-label"))).toEqual(["Lane 1", "Lane 2", "Lane 3"]);
  expect(dom.host.querySelector(".k-span[data-waiting]")?.getAttribute("aria-label")).toBe("test: waited 15s");
});

test("a failed check names the step, keeps its output folded, and says why another step stopped", () => {
  dom.render(<Gate gate={gateFailed} now={T} />);
  expect(dom.host.querySelector("p")?.textContent).toBe("Failed at typescript::lint");
  expect(dom.host.querySelector(".k-code-block")).toBeNull();
  dom.press("typescript::lint");
  expect(dom.host.querySelector(".k-code-block")?.textContent).toContain("Forbidden non-null assertion.");
  dom.press("Show the other steps (1)");
  expect(dom.host.textContent).toContain("Stopped: a static step failed");
});

test("a check in the queue says who holds it, and a calm check says how far it is", () => {
  dom.render(<Gate gate={gateWaiting} now={T} />);
  expect(dom.host.textContent).toBe("Waiting for the check lock, held by run 7gq, gate in yosefactory, held for 4m");
  const calm = { ...gateRunning, steps: gateRunning.steps.filter((s) => s.state === "pass" || s.state === "pending") };
  expect(gateSaid(calm, T).headline).toBe("2 of 3 steps are done, nothing unusual");
  expect(gateSaid({ ...calm, steps: [] }, T).headline).toBe("The check has not started a step yet");
  const passed = { ...calm, done: true, verdict: "pass" as const, steps: calm.steps.filter((s) => s.state === "pass") };
  expect(gateSaid(passed, T)).toMatchObject({ headline: "All 2 steps passed in 3m 20s", tone: undefined, notable: [] });
  dom.render(<Gate gate={passed} now={T} />);
  expect(dom.host.textContent).toContain("Show all steps (2)");
  expect(gateSaid({ ...calm, done: true, verdict: "incomplete" }, T).headline).toBe("The check stopped after 2 of 3 steps");
});

test("a step without a time or with a state the page does not know is shown as it is, never as undefined", () => {
  const odd = {
    ...gateRunning,
    steps: [
      { step: "new", state: "paused", lane: 0 },
      { step: "old", state: "pass", lane: 0, ran: T - 5 },
    ],
  } as unknown as typeof gateRunning;
  const said = gateSaid(odd, T);
  expect(said.rest.map((r) => [r.step, r.said, r.time])).toEqual([
    ["new", "paused", ""],
    ["old", "Passed", ""],
  ]);
  expect(JSON.stringify(said)).not.toContain("undefined");
});
