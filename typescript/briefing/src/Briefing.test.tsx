// @vitest-environment jsdom

import type { HoldQuestion } from "@shelf/ui-contract";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Briefing, type BriefingProps } from "./Briefing";
import { type Day, fullDay } from "./fixture";
import { headline, home, openNeeds } from "./model";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const NOW = 1_800_000_000;
const needs: HoldQuestion[] = [
  {
    id: "q1",
    run: "shf-641",
    prompt: "Use base `e7a82b8` or restart?",
    options: ["Restart", "Skip"],
    kind: "question",
    since: NOW - 42 * 60,
    context: "The scope check cannot pass.",
    effects: { Restart: "Replays the work on an older version." },
  },
  { id: "s1", run: "ogy-207", prompt: "may be stuck", options: ["Open"], kind: "stuck", since: NOW - 600 },
];

let host: HTMLElement;
let root: Root;
beforeEach(() => {
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

function mount(day: Day = fullDay(NOW), n: HoldQuestion[] = needs, more: Partial<BriefingProps> = {}) {
  const o = {
    onOpen: vi.fn(),
    onWarning: vi.fn((..._a: unknown[]) => undefined),
    onAnswer: vi.fn(() => Promise.resolve({ ok: true, note: "Waiting for the runner to take it." })),
    onRetry: vi.fn((..._a: unknown[]) => undefined),
    onUndo: vi.fn(),
    onTrials: vi.fn(),
  };
  act(() => root.render(<Briefing day={day} needs={n} sinceLabel="23:40" {...o} {...more} />));
  return o;
}
const all = (s: string, within: ParentNode = host) => [...within.querySelectorAll<HTMLElement>(s)];
const button = (text: string, within: ParentNode = document) => {
  const b = all("button, [role=radio]", within).find((x) => x.textContent?.startsWith(text));
  if (!b) {
    throw new Error(`no button ${text}`);
  }
  return b;
};
const section = (title: string) => {
  const s = all("section.k-section").find((x) => x.querySelector(".k-section-title")?.textContent?.startsWith(title));
  if (!s) {
    throw new Error(`no section ${title}`);
  }
  return s;
};
const unfold = (text: string, within: ParentNode = host) => {
  const item = all(".k-item", within).find((i) => i.textContent?.includes(text));
  if (!item) {
    throw new Error(`no item ${text}`);
  }
  if (!item.querySelector(".k-item-body")) {
    act(() => item.querySelector<HTMLElement>(".k-item-head")?.click());
  }
  return item;
};
const titles = (title: string) => all(".k-item-title", section(title)).map((t) => t.textContent);

test("the page opens with whose turn it is, in one or two sentences", () => {
  mount();
  expect(host.querySelector("h1")?.textContent).toBe("2 things are waiting for you. 2 more runs are worth a look.");
  expect(host.textContent).toContain("Since 23:40: 4 merged, 1 sent back.");
  expect(headline(0, 0, 3)).toBe("Nothing needs you. 3 runs are working.");
  expect(headline(0, 1, 3)).toBe("1 run is worth a look.");
  expect(headline(1, 0, 0)).toBe("1 thing is waiting for you.");
  expect(headline(0, 0, 0)).toBe("Nothing needs you. Nothing is running.");
});

test("every run appears once: under your turn, worth a look, or working", () => {
  const day = fullDay(NOW);
  const h = home(day, needs, "23:40");
  const ids = [...h.turn.map((t) => t.run?.id), ...h.look.map((l) => l.run.id), ...h.working.map((w) => w.run.id)];
  expect(new Set(ids).size).toBe(ids.length);
  expect(ids).toHaveLength(day.runs.filter((r) => !["landed", "stopped"].includes(r.position.stop)).length);
  expect(h.turn.map((t) => t.kind)).toEqual(["question", "review"]);
  expect(h.look.map((l) => l.run.id).sort()).toEqual(["ogy-207", "tdp-58"]);
  expect(h.wide.every((w) => !w.run)).toBe(true);
  mount(day);
  expect(titles("Worth a look").sort()).toEqual(["put loses YAML comments on round trip", "tide shader bake produces black texels"]);
  expect(titles("Working")).not.toContain("put keeps key order");
});

test("an answer is chosen, then sent, and the page says what became of it", async () => {
  const o = mount();
  const card = all(".k-item", section("Your turn"))[0] as HTMLElement;
  expect(card.textContent).toContain("stood still for 42m");
  expect(card.textContent).toContain("Before asking, the agent said: The scope check cannot pass.");
  expect(card.textContent).toContain("Replays the work on an older version.");
  expect(card.textContent).toContain("The agent did not say what this leads to.");
  expect(card.querySelector("code")?.textContent).toBe("e7a82b8");
  expect(card.querySelector(".k-input")).toBeNull();
  const send = button("Send answer", card) as HTMLButtonElement;
  expect(send.disabled).toBe(true);
  act(() => button("Restart", card).click());
  expect(o.onAnswer).not.toHaveBeenCalled();
  await act(async () => send.click());
  expect(o.onAnswer).toHaveBeenCalledWith(needs[0], "Restart");
  expect(card.querySelector("[role=status]")?.textContent).toContain("Sent to the factory: your answer");
  expect((button("Send answer", card) as HTMLButtonElement).disabled).toBe(true);
});

test("a refused answer says why and can be sent again", async () => {
  const onAnswer = vi.fn(() => Promise.resolve({ ok: false, note: "The server refused it (400)." }));
  mount(fullDay(NOW), needs, { onAnswer });
  const card = all(".k-item", section("Your turn"))[0] as HTMLElement;
  act(() => button("Skip", card).click());
  await act(async () => button("Send answer", card).click());
  expect(card.querySelector("[role=status]")?.textContent).toContain("Not sent: your answer The server refused it (400).");
  expect((button("Send answer", card) as HTMLButtonElement).disabled).toBe(false);
});

test("a question without options, or with free text allowed, takes typed words; an answered one shows the answer", () => {
  mount(fullDay(NOW), [{ ...needs[0], options: [] } as HoldQuestion]);
  expect(all(".k-input", section("Your turn"))).toHaveLength(1);
  mount(fullDay(NOW), needs, { freeText: true });
  expect(all(".k-input", section("Your turn"))).toHaveLength(1);
  mount(fullDay(NOW), [{ ...needs[0], answer: "Skip" } as HoldQuestion]);
  expect(section("Your turn").textContent).toContain("You answered: Skip");
  expect(openNeeds([{ ...needs[0], answer: "Skip" } as HoldQuestion, { ...needs[0], id: "q2" } as HoldQuestion])[0]?.id).toBe("q2");
});

test("a run worth a look says why in its line, and stopping it asks first and says what is known", () => {
  const o = mount();
  const closed = all(".k-item", section("Worth a look")).find((i) => i.textContent?.includes("tide shader"));
  expect(closed?.querySelector(".k-item-line")?.textContent).toContain("and 2 more");
  const item = unfold("tide shader", section("Worth a look"));
  expect(item.textContent).toContain("What it is based on");
  expect(item.textContent).toContain("Workflow");
  expect(item.textContent).toContain("usual new tokens");
  act(() => button("Stop the run", item).click());
  expect(o.onWarning).not.toHaveBeenCalled();
  const dialog = document.querySelector("[role=alertdialog]") as HTMLElement;
  expect(dialog.textContent).toContain("cannot tell yet whether unfinished edits are kept");
  act(() => button("Stop the run", dialog).click());
  expect(o.onWarning.mock.calls[0]?.slice(1)).toEqual(["real", "stop"]);
  act(() => button("Leave it running", item).click());
  expect(o.onWarning.mock.calls.slice(1).every((c) => c[1] === "expected")).toBe(true);
  expect(o.onWarning.mock.calls.length).toBeGreaterThan(2);
  act(() => button("Open the whole run", item).click());
  expect(o.onOpen).toHaveBeenCalledWith("tdp-58");
});

test("a run left running stays marked, and a failed run offers to run again", () => {
  const day = fullDay(NOW);
  const left = day.warnings.map((w) => (w.run === "tdp-58" ? { ...w, dismissed: { at: NOW, verdict: "expected" as const } } : w));
  const runs = day.runs.map((r) => (r.id === "shf-646" ? { ...r, position: { ...r.position, stop: "failed" as const } } : r));
  const o = mount({ ...day, warnings: left, runs });
  const line = all(".k-item", section("Working")).find((i) => i.textContent?.includes("tide shader"));
  expect(line?.textContent).toContain("you left it running despite a warning");
  const failed = unfold("Failed and will not continue", section("Your turn"));
  act(() => button("Run it again", failed).click());
  expect(o.onRetry).toHaveBeenCalledWith("shf-646");
});

test("a review opens the change; finished work is undone only after a confirm; buttons with nothing behind them are not drawn", () => {
  const o = mount();
  const review = unfold("put keeps key order");
  act(() => button("Review the change", review).click());
  expect(o.onOpen).toHaveBeenCalledWith("ogy-212");
  const fin = unfold("OGY-201", section("Finished"));
  act(() => button("Undo this change", fin).click());
  expect(o.onUndo).not.toHaveBeenCalled();
  act(() => button("Undo this change", document.querySelector("[role=alertdialog]") as HTMLElement).click());
  expect(o.onUndo).toHaveBeenCalled();
  act(() => button("Compare the trial runs").click());
  expect(o.onTrials).toHaveBeenCalled();
  act(() => button("Hide this warning").click());
  expect(o.onWarning.mock.calls.at(-1)?.[1]).toBe("expected");
  mount(fullDay(NOW), needs, { onUndo: undefined, onTrials: undefined, onRetry: undefined });
  expect(all("button").some((b) => /Undo this change|Compare the trial/.test(b.textContent ?? ""))).toBe(false);
});

test("an empty day says so and draws no empty sections", () => {
  const day: Day = { ...fullDay(NOW), runs: [], warnings: [], queue: [], landed: [], sentBack: [], experiment: undefined, plans: [] };
  mount(day, []);
  expect(host.querySelector("h1")?.textContent).toBe("Nothing needs you. Nothing is running.");
  expect(all(".k-section-title")).toHaveLength(0);
});
