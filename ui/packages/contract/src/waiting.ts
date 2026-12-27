import type { CapacityLane } from "./index";
import { must } from "./must";
import type { QuotaWait } from "./quota";

const pad = (n: number) => String(n).padStart(2, "0");

export function fmtClock(epochSec: number, now?: number): string {
  const d = new Date(epochSec * 1000);
  const t = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false });
  if (now !== undefined && new Date(now * 1000).toDateString() !== d.toDateString()) {
    return `${d.toLocaleDateString("en-US", { weekday: "short" })} ${t}`;
  }
  return t;
}

function span(sec: number): string {
  const m = Math.max(1, Math.floor(sec / 60));
  return m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${pad(m % 60)}m`;
}

export function waitText(w: QuotaWait, now: number): string {
  if (w.wakeAt === null) {
    return `Waiting · retry at ${fmtClock(w.retryAt ?? now + 1800, now)} · ${w.plan} gave no reset time`;
  }
  if (w.wakeAt < now) {
    return `Wake time passed ${span(now - w.wakeAt)} ago · rerun to continue`;
  }
  const left = w.wakeAt - now;
  return `Waiting until ${fmtClock(w.wakeAt, now)} · ${w.plan} resets${left < 3600 ? ` (in ${Math.max(1, Math.round(left / 60))}m)` : ""}`;
}

export function waitTone(w: QuotaWait, now: number): "calm" | "amber" {
  return w.wakeAt !== null && w.wakeAt < now ? "amber" : "calm";
}

function allUsedUp(waitingRuns: QuotaWait[], now: number): string {
  const n = waitingRuns.length;
  if (n === 0) {
    return "All plans used up. No runs waiting.";
  }
  const first = waitingRuns.filter((w) => w.wakeAt !== null).sort((a, b) => must(a.wakeAt) - must(b.wakeAt))[0];
  const wake = first ? `; first wake ${fmtClock(must(first.wakeAt), now)} (${first.plan})` : "";
  return `All plans used up. ${n} run${n === 1 ? "" : "s"} waiting${wake}.`;
}

export function capacitySummary(lanes: CapacityLane[], now: number, waitingRuns: QuotaWait[] = []): string {
  void now;
  const ordered = [...lanes].sort((a, b) => (a.order ?? 1e9) - (b.order ?? 1e9));
  if (ordered.length === 0) {
    return "No plans.";
  }
  const used = ordered.filter((l) => l.role === "exhausted");
  const live = ordered.filter((l) => l.role !== "exhausted");
  if (live.length === 0) {
    return allUsedUp(waitingRuns, now);
  }
  const cur = live.find((l) => l.role === "in-use") ?? live[0];
  if (!cur) {
    return "No plan is available.";
  }
  if (used.length > 0) {
    const u = must(used[0]);
    return `Now: ${cur.name} (${u.name} used up${u.exhaustedUntil ? `, back at ${fmtClock(u.exhaustedUntil, now)}` : ""}).`;
  }
  const next = live.find((l) => l !== cur && l.role === "next") ?? live.find((l) => l !== cur);
  return next ? `Now: ${cur.name}. Next: ${next.name} when it runs out.` : `Now: ${cur.name}. No other plan.`;
}
