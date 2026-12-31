import { act, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach } from "vitest";

export interface Stage {
  readonly host: HTMLElement;
  readonly root: Root;
  render(node: ReactNode): void;
  press(label: string): void;
  write(text: string): void;
  settle(): Promise<void>;
}

function there<T>(value: T | undefined): T {
  if (value === undefined) {
    throw new Error("the stage is only set up inside a test");
  }
  return value;
}

export function stage(): Stage {
  Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
  const at: { host?: HTMLElement; root?: Root } = {};
  beforeEach(() => {
    at.host = document.createElement("div");
    document.body.append(at.host);
    at.root = createRoot(at.host);
  });
  afterEach(() => {
    act(() => there(at.root).unmount());
    there(at.host).remove();
  });
  return {
    get host() {
      return there(at.host);
    },
    get root() {
      return there(at.root);
    },
    render(node) {
      act(() => there(at.root).render(node));
    },
    press(label) {
      const found = [...document.body.querySelectorAll<HTMLElement>("button, [role=radio]")].find((b) => b.textContent?.includes(label));
      if (!found) {
        throw new Error(`no button ${label}`);
      }
      act(() => found.click());
    },
    write(text) {
      const area = document.body.querySelector<HTMLTextAreaElement>("textarea");
      const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set;
      act(() => {
        set?.call(area, text);
        area?.dispatchEvent(new Event("input", { bubbles: true }));
      });
    },
    settle() {
      return act(async () => {
        for (let tick = 0; tick < 20; tick++) {
          await Promise.resolve();
        }
      });
    },
  };
}
