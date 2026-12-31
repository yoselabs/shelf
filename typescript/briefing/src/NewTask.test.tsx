// @vitest-environment jsdom

import { NewTask } from "@shelf/ui-work/NewTask";
import type { Sent } from "@shelf/ui-work/Receipt";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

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

const area = (): HTMLTextAreaElement => {
  const found = document.body.querySelector("textarea");
  if (!found) {
    throw new Error("no text area");
  }
  return found;
};

const saveButton = (): HTMLButtonElement => {
  const found = [...document.body.querySelectorAll("button")].find((b) => b.textContent?.includes("Save the idea"));
  if (!found) {
    throw new Error("no save button");
  }
  return found;
};

const write = (text: string) => {
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
  act(() => {
    setter?.call(area(), text);
    area().dispatchEvent(new Event("input", { bubbles: true }));
  });
};

const show = (onSave: (text: string) => Promise<Sent>) => {
  act(() => root.render(<NewTask open onClose={() => undefined} onSave={onSave} />));
};

test("an idea is saved once, trimmed, with what the factory said about it", async () => {
  const onSave = vi.fn(() => Promise.resolve({ ok: true, note: "Saved, not planned yet." }));
  show(onSave);
  expect(saveButton().disabled).toBe(true);
  write("  flag costly runs  ");
  await act(async () => {
    saveButton().click();
    await Promise.resolve();
  });
  expect(onSave).toHaveBeenCalledWith("flag costly runs");
  expect(document.body.textContent).toContain("Saved, not planned yet.");
  expect(area().value).toBe("");
});

test("a refused idea keeps the words", async () => {
  show(() => Promise.resolve({ ok: false, note: "The factory refused it (400)." }));
  write("x");
  await act(async () => {
    saveButton().click();
    await Promise.resolve();
  });
  expect(document.body.textContent).toContain("refused it");
  expect(area().value).toBe("x");
});
