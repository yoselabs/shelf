import { expect, test } from "vitest";
import { type GateRun, gateSentence } from "./gate";
import { gateFailed, gateRunning, gateWaiting } from "./gateSample";

test("the sentence names what a queued check waits for and who holds it", () => {
  expect(gateSentence(gateWaiting, gateWaiting.at)).toBe("Waiting for the check lock, held by run 7gq, gate in yosefactory, held for 4m");
});

test("the sentence names a failure before a slow step, and a slow step before nothing", () => {
  expect(gateSentence(gateFailed, gateFailed.at)).toBe("Failed at typescript::lint");
  expect(gateSentence(gateRunning, gateRunning.at)).toBe("Step test is 3x its usual time");
  const calm: GateRun = { ...gateRunning, steps: gateRunning.steps.filter((s) => s.state === "pass") };
  expect(gateSentence(calm, calm.at)).toBeNull();
});

test("a step waiting for a heavy slot is said when nothing else is wrong", () => {
  const steps = gateRunning.steps.filter((s) => s.state === "waiting");
  expect(gateSentence({ ...gateRunning, steps }, 0)).toBe("Step docs waits for a heavy slot");
});
