import type { GateRun } from "./gate";

const T = 1_767_200_000;

export const gateWaiting: GateRun = {
  node: "gate",
  attempt: 1,
  at: T,
  done: false,
  label: "subtask",
  verdict: "running",
  queue: { state: "waiting", for: "check lock", since: T - 90, holder: { who: "run 7gq, gate in yosefactory", pid: 4121, since: T - 240 } },
  steps: [],
};

export const gateRunning: GateRun = {
  node: "gate",
  attempt: 1,
  at: T,
  done: false,
  verdict: "running",
  steps: [
    { step: "lint", state: "pass", began: T - 200, ran: T - 200, ended: T - 190, seconds: 10, lane: 0, usualSec: 9, usualRuns: 20 },
    { step: "types", state: "pass", began: T - 200, ran: T - 200, ended: T - 170, seconds: 30, lane: 1, usualSec: 28, usualRuns: 20 },
    {
      step: "test",
      state: "running",
      began: T - 200,
      ran: T - 185,
      seconds: 185,
      wait: 15,
      lane: 0,
      usualSec: 60,
      usualRuns: 18,
      slow: true,
    },
    { step: "docs", state: "waiting", began: T - 200, seconds: 0, lane: 2 },
    { step: "spell", state: "pending", seconds: 0, lane: 0 },
    { step: "size", state: "reused", seconds: 0, lane: 0, why: "receipt 3fa9" },
  ],
};

export const gateFailed: GateRun = {
  node: "gate",
  attempt: 2,
  at: T,
  done: true,
  verdict: "fail",
  steps: [
    {
      step: "typescript::lint",
      state: "fail",
      began: T - 80,
      ran: T - 80,
      ended: T - 60,
      seconds: 20,
      lane: 0,
      usualSec: 18,
      usualRuns: 20,
      tail: "src/Gate.tsx:12:5 lint/style/noNonNullAssertion\n  Forbidden non-null assertion.\n",
    },
    {
      step: "test",
      state: "stopped",
      began: T - 80,
      ran: T - 80,
      ended: T - 60,
      seconds: 20,
      lane: 1,
      why: "stopped: a static step failed",
    },
  ],
};
