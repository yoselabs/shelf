// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Against, Gauge, heatOf } from "./Against";
import { Badge, Status, Unknown } from "./Badge";
import { Button } from "./Button";
import { Card, Clip, Facts, Section } from "./layout";
import { Steps, stepSummary } from "./Steps";
import { type Column, Table } from "./Table";
import { TextAnswer } from "./TextAnswer";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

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
const render = (node: React.ReactNode) => act(() => root.render(node));
const one = (s: string) => {
  const e = host.querySelector<HTMLElement>(s);
  if (!e) {
    throw new Error(`nothing matches ${s}`);
  }
  return e;
};

interface Fruit {
  id: string;
  name: string;
  price: number;
}
const FRUIT: Fruit[] = [
  { id: "a", name: "Apple", price: 2 },
  { id: "p", name: "Pear", price: 3 },
];
const COLUMNS: Column<Fruit>[] = [
  { id: "name", header: "Name", cell: (f) => <button type="button">{f.name}</button> },
  { id: "price", header: "Price", about: "What one costs", align: "end", width: "80px", extra: true, cell: (f) => f.price },
  { id: "stock", header: "Stock", showWhen: (rows) => rows.some((f) => f.price > 5), cell: () => "many" },
];

test("a table is a real table: caption, column headers, one row per item, a label on every cell", () => {
  render(<Table caption="Fruit" columns={COLUMNS} rows={FRUIT} rowKey={(f) => f.id} rowTone={(f) => (f.price > 2 ? "warn" : undefined)} />);
  expect(one("caption").textContent).toBe("Fruit");
  expect([...host.querySelectorAll("th[scope=col]")].map((h) => h.textContent)).toEqual(["Name", "Price"]);
  expect(host.querySelectorAll("tbody tr")).toHaveLength(2);
  expect(one("tbody tr:last-child").dataset.tone).toBe("warn");
  expect(one("tbody td:last-child").dataset.label).toBe("Price");
  expect(one("tbody td:last-child").dataset.extra).toBe("true");
  expect(one("th:last-child button").textContent).toBe("Price");
});

test("a row opens on a click, but not when the click was on a control inside it", () => {
  const onOpen = vi.fn();
  render(<Table caption="Fruit" columns={COLUMNS} rows={FRUIT} rowKey={(f) => f.id} onOpen={onOpen} />);
  act(() => one("tbody tr td:last-child").click());
  expect(onOpen).toHaveBeenCalledWith(FRUIT[0]);
  act(() => one("tbody button").click());
  expect(onOpen).toHaveBeenCalledTimes(1);
});

test("an empty table says so in words", () => {
  render(<Table caption="Fruit" columns={COLUMNS} rows={[]} rowKey={(f) => f.id} empty="No fruit." />);
  expect(host.textContent).toBe("No fruit.");
  expect(host.querySelector("table")).toBeNull();
});

test("steps read as one sentence and draw one mark per step", () => {
  const steps = [
    { id: "a", label: "Reproduce", state: "done" as const },
    { id: "b", label: "Fix", state: "waiting" as const },
    { id: "c", label: "Gate", state: "todo" as const },
  ];
  render(<Steps steps={steps} />);
  expect(one(".k-steps").getAttribute("aria-label")).toBe("Step 2 of 3, Fix: waiting");
  expect(host.querySelectorAll(".k-step")).toHaveLength(3);
  expect(stepSummary(steps.map((s) => ({ ...s, state: "done" as const })))).toBe("3 of 3 steps done");
});

test("a value against its usual shows the value, a meter and the ratio; heat rises with the ratio", () => {
  render(<Against label="Tokens" value={300} usual={100} format={(n) => `${n}t`} high={160} />);
  expect(one(".k-against").dataset.heat).toBe("hot");
  expect(one(".k-against").textContent).toContain("300t");
  expect(one(".k-against-ratio").textContent).toBe("3.0×");
  expect(one("[role=meter]").getAttribute("aria-valuetext")).toBe("300t, 3.0 times the usual 100t");
  expect([heatOf(1), heatOf(1.6), heatOf(2)]).toEqual(["calm", "warm", "hot"]);
});

test("an unknown value is never a bare question mark: it says what is missing", () => {
  render(<Against label="Tokens" value={null} format={String} />);
  expect(one(".k-unknown .k-sr").textContent).toBe("Tokens not reported");
  render(<Against label="Tokens" value={18} format={String} />);
  expect(one(".k-against").textContent).toBe("18");
  expect(host.querySelector("[role=meter]")).toBeNull();
  render(<Gauge label="This week" percent={null} />);
  expect(one(".k-unknown").title).toBe("This week not reported");
});

test("a gauge warns as it fills", () => {
  render(<Gauge label="Window" percent={91} />);
  expect(one(".k-gauge").dataset.heat).toBe("hot");
  expect(one(".k-gauge").textContent).toContain("91%");
  render(<Gauge label="Window" percent={80} />);
  expect(one(".k-gauge").dataset.heat).toBe("warm");
  render(<Gauge label="Window" percent={10} />);
  expect(one(".k-gauge").dataset.heat).toBe("calm");
});

test("a text answer sends trimmed text once, and nothing when empty", () => {
  const onSend = vi.fn();
  render(<TextAnswer label="Answer" placeholder="Write" send="Send" onSend={onSend} />);
  const input = one("input") as HTMLInputElement;
  const form = one("form") as HTMLFormElement;
  act(() => form.requestSubmit());
  expect(onSend).not.toHaveBeenCalled();
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, "  both  ");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  act(() => form.requestSubmit());
  expect(onSend).toHaveBeenCalledWith("both");
  expect(input.value).toBe("");
});

test("small parts carry their meaning as data, not as colour names", () => {
  const onClick = vi.fn();
  render(
    <Section title="Needs you" count={2} tone="bad" note="note" action={<Button onClick={onClick}>Go</Button>}>
      <Card tone="warn">
        <Badge tone="ok">Landed</Badge>
        <Status tone="bad">Waiting</Status>
        <Clip title="full name" lines={2}>
          full
        </Clip>
        <Unknown why="Cost not reported" />
        <Facts items={[{ label: "Queued", value: "3", note: "soon" }]} />
      </Card>
    </Section>,
  );
  expect(one(".k-section").dataset.tone).toBe("bad");
  expect(one(".k-section-count").textContent).toBe("2");
  expect(one(".k-card").dataset.tone).toBe("warn");
  expect(one(".k-badge").dataset.tone).toBe("ok");
  expect(one(".k-dot").dataset.tone).toBe("bad");
  expect(one(".k-clip").title).toBe("full name");
  expect(one(".k-fact").textContent).toBe("Queued3soon");
  act(() => one(".k-button").click());
  expect(onClick).toHaveBeenCalled();
});
