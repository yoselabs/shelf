import type { LimitMeter, LimitWindow } from "@shelf/ui-contract";
import type { RunLine, StageUse, Warning, WorkflowRef } from "@shelf/ui-contract/briefing";

const wf = (name: string, version: number, ids: string[], o: Partial<WorkflowRef> = {}): WorkflowRef => ({
  name,
  version,
  isDefault: true,
  stages: ids.map((id) => ({ id, label: id.charAt(0).toUpperCase() + id.slice(1) })),
  ...o,
});
const BUGFIX = wf("bugfix", 3, ["reproduce", "fix", "gate", "review"]);
const BUGFIX4 = wf("bugfix", 4, ["reproduce", "fix", "gate", "review"], {
  isDefault: false,
  parent: 3,
  experiment: { id: "gate-first", name: "gate-first", arm: "v4" },
});
const DIRECT = wf("direct", 1, ["implement", "gate"]);

export interface Day {
  now: number;
  runs: RunLine[];
  warnings: Warning[];
  queue: { id: string; title: string; waitsOn: string; preflight?: boolean | undefined }[];
  landed: { pr: number; id: string; at: number }[];
  sentBack: { pr: number; id: string; reason: string }[];
  experiment?: { name: string; text: string } | undefined;
  slots: { id: string; name: string; mode: "pool" | "fresh"; idleWhy?: string | undefined; look?: boolean | undefined }[];
  plans: {
    id: string;
    name: string;
    icon: string;
    pct: number | null;
    weekPct: number | null;
    resetsAt?: number | undefined;
    harness?: string | undefined;
    locked?: boolean | undefined;
    windows?: LimitWindow[] | undefined;
    meters?: LimitMeter[] | undefined;
  }[];
  today: {
    costUsd: number | null;
    freshTokens: number | null;
    launches?: number | undefined;
    unpriced?: number | undefined;
    usageUnknown?: number | undefined;
  };
  lastSeen: number;
}

const use = (
  stage: string,
  attempt: number,
  [from, to]: [number, number | undefined],
  tok: number,
  state: StageUse["state"] = "ok",
): StageUse => ({
  stage,
  attempt,
  state: to === undefined ? "running" : state,
  from,
  to,
  activeSec: Math.trunc((to ?? from) - from),
  freshTokens: tok,
  costUsd: null,
});

export function sampleDay(now: number): Day {
  const m = 60;
  const base = (o: Partial<RunLine> & Pick<RunLine, "id" | "ticket" | "workflow" | "position">): RunLine => ({
    activeSec: null,
    freshTokens: null,
    costUsd: null,
    ...o,
  });
  const bl = (tok: number, sec: number) => ({
    basis: "version" as const,
    n: 8,
    run: { freshTokens: { p50: tok, p90: tok * 1.6 }, activeSec: { p50: sec, p90: sec * 1.6 } },
    stages: {},
  });
  const s207 = now - 41 * m;
  const runs: RunLine[] = [
    base({
      id: "ogy-207",
      ticket: { id: "OGY-207", title: "put loses YAML comments on round trip" },
      slot: "ogy-2",
      mode: "pool",
      plan: "ChatGPT Pro",
      model: "codex-high",
      workflow: BUGFIX,
      position: { stop: "stage", stage: "fix", attempt: 2, since: now - 11 * m, done: ["reproduce"], wentBack: 1 },
      startedAt: s207,
      activeSec: 41 * m,
      freshTokens: 412_000,
      costUsd: null,
      baseline: bl(180_000, 25 * m),
      expectedEndAt: s207 + 25 * m,
      stagesUsed: [
        use("reproduce", 1, [s207, s207 + 6 * m], 38_000),
        use("fix", 1, [s207 + 6 * m, s207 + 20 * m], 190_000, "failed"),
        use("fix", 2, [s207 + 20 * m, undefined], 184_000),
      ],
      waits: [{ kind: "silent", from: now - 11 * m }],
      warnings: ["w-stuck", "w-slow"],
    }),
    base({
      id: "tdp-58",
      ticket: { id: "TDP-58", title: "tide shader bake produces black texels" },
      slot: "unity-1",
      mode: "pool",
      plan: "Claude Max",
      model: "claude-sonnet",
      workflow: DIRECT,
      position: { stop: "stage", stage: "gate", attempt: 3, since: now - 14 * m, done: ["implement"], wentBack: 2 },
      startedAt: now - 72 * m,
      activeSec: 72 * m,
      freshTokens: 1_900_000,
      costUsd: null,
      baseline: bl(600_000, 40 * m),
      expectedEndAt: now - 72 * m + 40 * m,
      stagesUsed: [
        use("implement", 1, [now - 72 * m, now - 50 * m], 700_000),
        use("gate", 1, [now - 50 * m, now - 40 * m], 400_000, "failed"),
        use("gate", 2, [now - 40 * m, now - 14 * m], 500_000, "failed"),
        use("gate", 3, [now - 14 * m, undefined], 300_000),
      ],
      warnings: ["w-burn", "w-retry", "w-fail"],
    }),
    base({
      id: "shf-644",
      ticket: { id: "SHF-644", title: "any-tracker pagination" },
      slot: "sbx-7f2",
      mode: "fresh",
      plan: "ChatGPT Pro",
      model: "codex-high",
      workflow: BUGFIX4,
      position: { stop: "stage", stage: "fix", attempt: 1, since: now - 6 * m, done: ["reproduce"] },
      startedAt: now - 12 * m,
      activeSec: 9 * m,
      freshTokens: 110_000,
      costUsd: null,
      baseline: bl(170_000, 14 * m),
      expectedEndAt: now - 12 * m + 14 * m,
      stagesUsed: [use("reproduce", 1, [now - 9 * m, now - 6 * m], 30_000), use("fix", 1, [now - 6 * m, undefined], 80_000)],
      waits: [{ kind: "setup", from: now - 12 * m, to: now - 9 * m }],
    }),
    base({
      id: "shf-641",
      ticket: { id: "SHF-641", title: "filter for the beads adapter list" },
      slot: "shelf-1",
      mode: "pool",
      plan: "Claude Max",
      model: "claude-sonnet",
      workflow: DIRECT,
      position: { stop: "answer", stage: "implement", attempt: 1, since: now - 42 * m, waitsOn: "your answer" },
      startedAt: now - 48 * m,
      activeSec: 6 * m,
      freshTokens: 52_000,
      costUsd: null,
      baseline: bl(170_000, 14 * m),
      expectedEndAt: now - 48 * m + 14 * m,
      stagesUsed: [use("implement", 1, [now - 48 * m, now - 42 * m], 52_000)],
      waits: [{ kind: "answer", from: now - 42 * m }],
    }),
    base({
      id: "ogy-212",
      ticket: { id: "OGY-212", title: "put keeps key order" },
      slot: "ogy-1",
      mode: "pool",
      plan: "ChatGPT Pro",
      model: "codex-high",
      workflow: BUGFIX,
      position: { stop: "look", attempt: 1, since: now - 18 * m, done: ["reproduce", "fix", "gate", "review"] },
      startedAt: now - 40 * m,
      activeSec: 22 * m,
      freshTokens: 180_000,
      costUsd: null,
      baseline: bl(200_000, 25 * m),
      expectedEndAt: now - 40 * m + 25 * m,
      stagesUsed: [
        use("reproduce", 1, [now - 40 * m, now - 34 * m], 30_000),
        use("fix", 1, [now - 34 * m, now - 26 * m], 90_000),
        use("gate", 1, [now - 26 * m, now - 21 * m], 40_000),
        use("review", 1, [now - 21 * m, now - 18 * m], 20_000),
      ],
    }),
    base({
      id: "shf-646",
      ticket: { id: "SHF-646", title: "any-tracker label filters" },
      slot: "sbx-a91",
      mode: "fresh",
      plan: "ChatGPT Pro",
      model: "codex-high",
      workflow: DIRECT,
      position: { stop: "quota", stage: "implement", attempt: 1, since: now - 5 * m, waitsOn: "ChatGPT Pro quota" },
      startedAt: now - 9 * m,
      activeSec: 2 * m,
      freshTokens: 18_000,
      costUsd: null,
      baseline: bl(170_000, 14 * m),
      expectedEndAt: now - 9 * m + 14 * m,
      stagesUsed: [use("implement", 1, [now - 5 * m - 2 * m, now - 5 * m], 18_000)],
      waits: [
        { kind: "setup", from: now - 9 * m, to: now - 7 * m },
        { kind: "quota", from: now - 5 * m },
      ],
    }),
  ];
  const warnings: Warning[] = [
    {
      id: "w-stuck",
      kind: "stuck",
      severity: "bad",
      scope: "run",
      run: "ogy-207",
      since: now - 11 * m,
      value: 11 * m,
      usual: 90,
      unit: "sec",
      text: "OGY-207 silent 11m in pytest tests/kb, usually about 1m 30s",
      score: 9,
      evidence: [{ label: "pytest tests/kb -x · no output for 11m", run: "ogy-207", stage: "fix", attempt: 2, chip: "time" }],
      actions: ["stop"],
    },
    {
      id: "w-slow",
      kind: "slow",
      severity: "warn",
      scope: "run",
      run: "ogy-207",
      stage: "fix",
      since: now - 16 * m,
      value: 31 * m,
      usual: 12 * m,
      p90: 19 * m,
      unit: "sec",
      text: "fix is 31m against ~12m",
      score: 4,
      evidence: [{ label: "fix attempt 2 · 31m", run: "ogy-207", stage: "fix", chip: "time" }],
      actions: ["stop"],
    },
    {
      id: "w-burn",
      kind: "burn",
      severity: "bad",
      scope: "run",
      run: "tdp-58",
      stage: "gate",
      since: now - 25 * m,
      value: 1_900_000,
      usual: 600_000,
      p90: 960_000,
      unit: "tokens",
      text: "TDP-58 gate: 1.9M fresh tokens against ~600k",
      score: 8,
      evidence: [{ label: "gate used 1.2M over 3 attempts", run: "tdp-58", stage: "gate", chip: "tokens" }],
      actions: ["stop"],
    },
    {
      id: "w-retry",
      kind: "retry_loop",
      severity: "warn",
      scope: "run",
      run: "tdp-58",
      stage: "gate",
      since: now - 14 * m,
      value: 3,
      usual: 1,
      unit: "attempts",
      text: "TDP-58 gate: attempt 3 of 4",
      score: 6,
      evidence: [{ label: "gate failed twice with the same error", run: "tdp-58", stage: "gate", chip: "attempts" }],
      actions: ["park"],
    },
    {
      id: "w-fail",
      kind: "same_failure",
      severity: "warn",
      scope: "factory",
      run: "tdp-58",
      runs: ["tdp-58", "ogy-207", "shf-644"],
      since: now - 60 * m,
      value: 3,
      unit: "count",
      text: "just check fails the same way in 3 runs",
      score: 5,
      evidence: [{ label: "just check · exit 2 · uv version pin", chip: "failed" }],
      actions: ["hold_queue"],
    },
    {
      id: "w-quota",
      kind: "quota",
      severity: "warn",
      scope: "plan",
      plan: "ChatGPT Pro",
      since: now - 5 * m,
      value: 91,
      unit: "pct",
      text: "ChatGPT Pro out in ~25m, resets 10:05, 2 runs on it",
      score: 3,
      evidence: [{ label: "91% of the 5-hour window" }],
      actions: ["hold_queue"],
    },
    {
      id: "w-pre",
      kind: "preflight",
      severity: "warn",
      scope: "run",
      run: "shf-651",
      since: now - 3 * m,
      text: "SHF-651 has no token cap and no baseline",
      score: 1,
      evidence: [],
      actions: ["open_workflow"],
    },
  ];
  return {
    now,
    runs,
    warnings,
    lastSeen: now - 8 * 3600,
    queue: [
      { id: "OGY-215", title: "journal export flag", waitsOn: "Pro quota" },
      { id: "SHF-650", title: "lean-wire byte cap", waitsOn: "slot" },
      { id: "SHF-651", title: "beads probe", waitsOn: "slot", preflight: true },
    ],
    landed: [
      { pr: 633, id: "OGY-201", at: now - 3 * 3600 },
      { pr: 634, id: "OGY-204", at: now - 2 * 3600 },
      { pr: 627, id: "SHF-633", at: now - 90 * m },
      { pr: 631, id: "SHF-638", at: now - 40 * m },
    ],
    sentBack: [{ pr: 640, id: "SHF-636", reason: "conflict, retrying" }],
    experiment: { name: "gate-first", text: "v4 beat v3 on 7 of 10 · −31% tokens" },
    slots: [
      { id: "ogy-1", name: "ogy-1", mode: "pool" },
      { id: "ogy-2", name: "ogy-2", mode: "pool" },
      { id: "shelf-1", name: "shelf-1", mode: "pool" },
      { id: "unity-1", name: "unity-1", mode: "pool" },
      { id: "ogy-3", name: "ogy-3", mode: "pool", idleWhy: "next OGY-215 waits for 🟢 Pro" },
      { id: "sbx-7f2", name: "sbx-7f2", mode: "fresh" },
      { id: "sbx-a91", name: "sbx-a91", mode: "fresh" },
    ],
    plans: [
      { id: "max", name: "Max", icon: "🟠", pct: 62, weekPct: 41, resetsAt: now + 3 * 3600 },
      { id: "pro", name: "Pro", icon: "🟢", pct: 91, weekPct: 55, resetsAt: now + 25 * m },
    ],
    today: { costUsd: 4.87, freshTokens: 3_100_000 },
  };
}

export function fullDay(now: number): Day {
  const m = 60;
  const day = sampleDay(now);
  const added: RunLine[] = [
    {
      id: "F-20261231-c21c-T1-1",
      ticket: {
        id: "F-20261231-c21c-T1-1",
        title: "Server data for unusually costly runs: flag a run whose fresh tokens exceed the usual range",
      },
      slot: "slot-1",
      pool: "features",
      mode: "pool",
      plan: "Max",
      model: "sonnet",
      workflow: wf("subtask", 1, ["install", "seal", "implement", "scope", "checks", "findings"]),
      position: { stop: "answer", stage: "implement", attempt: 2, since: now - 11 * m, waitsOn: "your answer", done: ["install", "seal"] },
      startedAt: now - 19 * m,
      activeSec: 2 * m,
      freshTokens: null,
      costUsd: null,
      stagesUsed: [
        { stage: "install", attempt: 1, state: "ok", from: now - 19 * m, to: now - 19 * m, activeSec: 0, freshTokens: null, costUsd: null },
        {
          stage: "seal",
          attempt: 1,
          state: "ok",
          from: now - 19 * m,
          to: now - 19 * m + 1,
          activeSec: 1,
          freshTokens: null,
          costUsd: null,
        },
        { stage: "implement", attempt: 2, state: "running", from: now - 18 * m, activeSec: 2 * m, freshTokens: 26, costUsd: null },
      ],
    },
    {
      id: "t-1-1",
      ticket: { id: "t-1-1", title: "Name the harness in the header of a live run" },
      slot: "slot-1",
      pool: "tickets",
      mode: "pool",
      plan: "Max",
      model: "sonnet",
      workflow: wf("direct", 1, ["implement", "gate"]),
      position: { stop: "stage", stage: "gate", attempt: 1, since: now - m, done: ["implement"] },
      startedAt: now - 4 * m,
      activeSec: m,
      freshTokens: 18,
      costUsd: 0.41,
    },
  ];
  const plans: Day["plans"] = [
    {
      id: "max",
      name: "Claude Max",
      icon: "",
      harness: "claude",
      pct: null,
      weekPct: null,
      meters: [{ window: "5-hour window", usedPct: 62, at: now - 4 * m, resetsAt: now + 3 * 3600 }],
    },
    {
      id: "pro",
      name: "ChatGPT Pro",
      icon: "",
      harness: "codex",
      pct: null,
      weekPct: null,
      locked: true,
      resetsAt: now + 25 * m,
      windows: [{ scope: "plan", label: "5-hour window", resetsAt: now + 25 * m }],
    },
  ];
  return { ...day, plans, runs: [...added, ...day.runs] };
}
