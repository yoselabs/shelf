// @vitest-environment jsdom

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Against, heatOf } from "./Against";
import { Boundary } from "./Boundary";
import { Button, ShowMore } from "./Button";
import { Card } from "./Card";
import { Confirm } from "./Confirm";
import { Facts, Fields } from "./Facts";
import { Gauge } from "./Gauge";
import { Section } from "./Section";
import { Grid, Inline, Page, Stack } from "./Stack";
import { Badge, Status, Unknown } from "./Status";
import { Steps, stepSummary } from "./Steps";
import { type Column, Table } from "./Table";
import { Code, Headline, Text } from "./Text";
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
  { id: "name", header: "Name", opens: true, cell: (f) => f.name },
  { id: "price", header: "Price", about: "What one costs", align: "end", width: "80px", extra: true, cell: (f) => f.price },
  { id: "stock", header: "Stock", showWhen: (rows) => rows.some((f) => f.price > 5), cell: () => "many" },
];

test("a table is a real table: caption, column headers, one row per item, a label on every cell", () => {
  render(<Table caption="Fruit" columns={COLUMNS} rows={FRUIT} rowKey={(f) => f.id} rowTone={(f) => (f.price > 2 ? "warn" : undefined)} />);
  expect(one("caption").textContent).toBe("Fruit");
  expect([...host.querySelectorAll("thead th")].map((h) => h.textContent)).toEqual(["Name", "Price"]);
  expect(host.querySelectorAll("tbody tr")).toHaveLength(2);
  expect(one("tbody tr:last-child").dataset.tone).toBe("warn");
  expect(one("tbody td:last-child").dataset.label).toBe("Price");
  expect(one("tbody td:last-child").dataset.extra).toBe("true");
  expect(one("th:last-child button").textContent).toBe("Price");
});

test("a row opens from its first cell by keyboard, or by a click anywhere that is not a control or a selection", () => {
  const onOpen = vi.fn();
  const inner = vi.fn();
  const columns: Column<Fruit>[] = [
    ...COLUMNS.slice(0, 2),
    {
      id: "act",
      header: "Act",
      cell: () => (
        <button type="button" className="inner" onClick={inner}>
          Eat
        </button>
      ),
    },
  ];
  render(<Table caption="Fruit" columns={columns} rows={FRUIT} rowKey={(f) => f.id} onOpen={onOpen} openLabel={(f) => `Open ${f.name}`} />);
  expect(one("tbody td:first-child button").getAttribute("aria-label")).toBe("Open Apple");
  act(() => one("tbody td:first-child button").click());
  expect(onOpen).toHaveBeenCalledTimes(1);
  act(() => one("tbody tr td:nth-child(2)").click());
  expect(onOpen).toHaveBeenCalledTimes(2);
  act(() => one(".inner").click());
  expect(inner).toHaveBeenCalled();
  expect(onOpen).toHaveBeenCalledTimes(2);
  const selection = vi.spyOn(window, "getSelection").mockReturnValue({ toString: () => "Apple" } as Selection);
  act(() => one("tbody tr td:nth-child(2)").click());
  expect(onOpen).toHaveBeenCalledTimes(2);
  selection.mockRestore();
});

test("a table can be grouped and cut short, and a column decides on all rows, not only the shown ones", () => {
  const more = [...FRUIT, { id: "m", name: "Mango", price: 9 }];
  render(<Table caption="Fruit" columns={COLUMNS} rows={more} limit={2} rowKey={(f) => f.id} />);
  expect(host.querySelectorAll("tbody tr")).toHaveLength(2);
  expect([...host.querySelectorAll("thead th")].map((h) => h.textContent)).toContain("Stock");
  render(
    <Table
      caption="Fruit"
      columns={COLUMNS}
      groups={[
        { id: "cheap", label: "Cheap", rows: FRUIT },
        { id: "dear", label: "Dear", rows: more.slice(2) },
      ]}
      rowKey={(f) => f.id}
      fit
      stackBelow="never"
    />,
  );
  expect(host.querySelectorAll("tbody")).toHaveLength(2);
  expect([...host.querySelectorAll(".k-group th")].map((h) => h.textContent)).toEqual(["Cheap", "Dear"]);
  expect(one("table").dataset.stack).toBe("never");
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
    <Page>
      <Section title="Needs you" count={2} tone="bad" note="note" action={<Button onClick={onClick}>Go</Button>}>
        <Card tone="warn" className="mine">
          <Badge tone="ok">Landed</Badge>
          <Status tone="bad">Waiting</Status>
          <Text lines={2} tone="muted" size="caption" strong num title="full name">
            full
          </Text>
          <Headline>All quiet.</Headline>
          <Code>abc</Code>
          <Unknown why="Cost not reported" />
          <Facts items={[{ id: "q", label: "Queued", value: "3", note: "soon" }]} />
          <Fields items={[{ id: "l", label: "Landed", value: "2" }]} />
          <Stack gap={1}>
            <Inline justify="end" align="baseline" nowrap>
              <Grid min="10px">x</Grid>
            </Inline>
          </Stack>
        </Card>
      </Section>
      <Section title="Deeper" level={3}>
        x
      </Section>
    </Page>,
  );
  expect(one(".k-root").className).toContain("k-page");
  expect(one(".k-section").dataset.tone).toBe("bad");
  expect(one(".k-section").getAttribute("aria-labelledby")).toBe(one("h2").id);
  expect(host.querySelector("h3")?.textContent).toBe("Deeper");
  expect(one(".k-section-count").textContent).toBe("2");
  expect(one(".k-card").dataset.tone).toBe("warn");
  expect(one(".k-card").className).toContain("mine");
  expect(one(".k-badge").dataset.tone).toBe("ok");
  expect(one(".k-dot").dataset.tone).toBe("bad");
  expect(one(".k-text").title).toBe("full name");
  expect(one(".k-text").dataset.lines).toBe("2");
  expect(one(".k-fact").textContent).toBe("Queued3soon");
  expect(one(".k-field-row").textContent).toBe("Landed2");
  expect(one(".k-inline").dataset.justify).toBe("end");
  act(() => one(".k-button").click());
  expect(onClick).toHaveBeenCalled();
});

test("a button that is sending cannot be pressed twice, and a long list says how much it hides", () => {
  const onClick = vi.fn();
  const onToggle = vi.fn();
  render(
    <>
      <Button pending onClick={onClick}>
        Send
      </Button>
      <ShowMore hidden={3} open={false} onToggle={onToggle} what="queued" />
      <ShowMore hidden={0} open={false} onToggle={onToggle} what="never" />
    </>,
  );
  const [send, more] = [...host.querySelectorAll<HTMLButtonElement>("button")];
  act(() => send?.click());
  expect(onClick).not.toHaveBeenCalled();
  expect(more?.textContent).toBe("Show 3 more queued");
  expect(more?.getAttribute("aria-expanded")).toBe("false");
  act(() => more?.click());
  expect(onToggle).toHaveBeenCalled();
  expect(host.textContent).not.toContain("never");
});

test("a dangerous step asks first, names the step on its button, and does nothing on cancel", () => {
  const onConfirm = vi.fn();
  const onClose = vi.fn();
  render(
    <Confirm open title="Stop the run?" confirm="Stop the run" onConfirm={onConfirm} onClose={onClose}>
      It has used 3 times the usual tokens.
    </Confirm>,
  );
  const dialog = document.querySelector<HTMLElement>("[role=alertdialog]");
  expect(dialog?.textContent).toContain("Stop the run?");
  const press = (text: string) => act(() => [...(dialog?.querySelectorAll("button") ?? [])].find((b) => b.textContent === text)?.click());
  press("Cancel");
  expect(onConfirm).not.toHaveBeenCalled();
  expect(onClose).toHaveBeenCalledTimes(1);
  press("Stop the run");
  expect(onConfirm).toHaveBeenCalledTimes(1);
});

const Bad = (): never => {
  throw new Error("no stages");
};

test("a part that cannot draw its data says so instead of blanking the page", () => {
  const quiet = vi.spyOn(console, "error").mockImplementation(() => undefined);
  render(
    <Boundary what="The briefing">
      <Bad />
    </Boundary>,
  );
  expect(one("[role=alert]").textContent).toContain("The briefing could not be shown.");
  expect(one("[role=alert]").textContent).toContain("no stages");
  quiet.mockRestore();
});
