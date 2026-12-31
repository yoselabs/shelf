import type { Day } from "@shelf/ui-briefing/fixture";
import type { CapacityLane, RunCard } from "@shelf/ui-contract";
import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import type { Snapshot, Spend } from "./live";

const LANE_ICON: Record<string, string> = { locked: "🔴", watch: "🟠" };

const GENERIC = { name: "run", version: 1, isDefault: true, stages: [{ id: "work", label: "Work" }] };

const spent = (s: Spend): Day["today"] => ({
  costUsd: s.launches > s.unpriced ? s.usd : null,
  freshTokens: s.launches > s.usageUnknown ? s.workTokens : null,
  launches: s.launches,
  unpriced: s.unpriced,
  usageUnknown: s.usageUnknown,
});

export function dayFromSnapshot(d: Snapshot & { runLines?: RunLine[] | undefined; warnings?: Warning[] | undefined }, now: number): Day {
  const line = (c: RunCard): RunLine => ({
    id: c.id,
    ticket: { id: c.id, title: c.title },
    slot: c.slot,
    mode: "pool",
    workflow: GENERIC,
    position: { stop: c.lane === "hold" ? "answer" : "stage", stage: "work", attempt: 1, since: now - (c.elapsedSec ?? 0) },
    startedAt: c.elapsedSec ? now - c.elapsedSec : undefined,
    activeSec: c.elapsedSec ?? null,
    freshTokens: null,
    costUsd: c.cost,
  });
  const sent = d.runLines?.filter((r) => r.position.stop !== "replaced").map((r) => ({ ...r, freshTokens: r.workTokens ?? r.freshTokens }));
  const runs = sent ?? d.cards.filter((c) => !["done", "ready", "old"].includes(c.lane)).map(line);
  const icon = (l: CapacityLane) => LANE_ICON[l.state] ?? "🟢";
  const items = d.landing?.items ?? [];
  const costSum = d.costs.reduce((a, r) => a + (r.spent ?? 0), 0);
  return {
    now,
    runs,
    warnings: d.warnings ?? [],
    lastSeen: now - 8 * 3600,
    queue: d.queue.map((q) => ({ id: q.id, title: q.title, waitsOn: "a slot" })),
    landed: items.filter((i) => i.state === "landed").map((i) => ({ pr: i.pr, id: i.ticket ?? String(i.pr), at: i.since })),
    sentBack: items
      .filter((i) => i.state === "sent_back")
      .map((i) => ({ pr: i.pr, id: i.ticket ?? String(i.pr), reason: i.detail ?? "sent back" })),
    slots: d.slots.map((s) => ({ id: s.id, name: s.name, mode: "pool" as const, idleWhy: s.idleWhy, look: s.state === "look" })),
    plans: d.lanes.map((l) => ({
      id: l.id,
      name: l.name,
      icon: icon(l),
      pct: l.windowPct,
      weekPct: l.weekPct ?? null,
      resetsAt: l.lockedUntil ?? l.resetsAt,
      harness: l.harness,
      locked: l.state === "locked",
      windows: l.windows,
      meters: l.meters,
      unused: l.unused,
      unavailable: l.state === "unavailable" ? (l.note ?? "its program is missing") : undefined,
    })),
    today: d.spend
      ? spent(d.spend)
      : {
          costUsd: d.costs.some((r) => r.spent !== null) ? costSum : null,
          freshTokens: runs.some((r) => r.freshTokens !== null) ? runs.reduce((a, r) => a + (r.freshTokens ?? 0), 0) : null,
        },
  };
}
