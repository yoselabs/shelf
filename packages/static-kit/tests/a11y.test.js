import assert from "node:assert/strict";
import test from "node:test";
import { activateCard, tabState } from "../src/static_kit/a11y.js";

const fakeNode = () => {
  const handlers = {};
  return {
    attrs: {},
    handlers,
    setAttribute(k, v) {
      this.attrs[k] = v;
    },
    addEventListener(name, fn) {
      handlers[name] = fn;
    },
  };
};
const inside = (node) => ({ closest: () => node });
const nestedControl = (node) => ({ closest: () => ({ other: true }), node });

test("a card is a button answering click, Enter and Space, but not its nested controls", () => {
  const node = fakeNode();
  let activated = 0;
  activateCard(node, () => {
    activated += 1;
  });
  assert.equal(node.attrs.role, "button");
  assert.equal(node.tabIndex, 0);
  node.handlers.click({ target: node });
  node.handlers.click({ target: inside(node) });
  assert.equal(activated, 2);
  node.handlers.click({ target: nestedControl(node) });
  let prevented = 0;
  node.handlers.keydown({
    target: node,
    key: "Enter",
    repeat: false,
    preventDefault: () => {
      prevented += 1;
    },
  });
  node.handlers.keydown({
    target: node,
    key: " ",
    repeat: true,
    preventDefault: () => {
      prevented += 1;
    },
  });
  node.handlers.keydown({
    target: node,
    key: "a",
    preventDefault: () => {
      prevented += 1;
    },
  });
  assert.equal(activated, 3);
  assert.equal(prevented, 2);
});

test("tabState sets aria-selected and the roving tabindex", () => {
  const button = fakeNode();
  tabState(button, true);
  assert.deepEqual([button.attrs["aria-selected"], button.tabIndex], ["true", 0]);
  tabState(button, false);
  assert.deepEqual([button.attrs["aria-selected"], button.tabIndex], ["false", -1]);
});
