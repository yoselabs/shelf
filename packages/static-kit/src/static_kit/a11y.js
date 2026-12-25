// DOM-only keyboard, tab and modal-dialog behaviour: no styling, no page ids. A page styles the nodes through the `className`
// options and names its own fallbacks.
import { el } from "./dom.js";

const controls = "button, [href], input, select, textarea, summary, [tabindex]";
let invoker = null;
let background = [];

// A clickable card that also answers Enter and Space; a click or key on a control nested inside it is the control's own.
export function activateCard(node, activate) {
  node.setAttribute("role", "button");
  node.tabIndex = 0;
  const nested = (target) => target !== node && target.closest(`${controls}, [role="button"], [contenteditable="true"]`) !== node;
  node.addEventListener("click", (event) => {
    if (!nested(event.target)) activate();
  });
  node.addEventListener("keydown", (event) => {
    if (nested(event.target) || !["Enter", " "].includes(event.key)) return;
    event.preventDefault();
    if (!event.repeat) activate();
  });
}

export function tabState(button, selected) {
  button.setAttribute("aria-selected", String(selected));
  button.tabIndex = selected ? 0 : -1;
}

// Roving tabindex for a tablist: arrows, Home and End move the selection by clicking the target tab, then focus it again by id
// (a selection may have rebuilt the bar).
export function initTabList(bar) {
  if (!bar) return;
  bar.setAttribute("role", "tablist");
  bar.addEventListener("keydown", (event) => {
    const tabs = [...bar.querySelectorAll('[role="tab"]')];
    const index = tabs.indexOf(event.target);
    if (index < 0 || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next =
      event.key === "Home"
        ? 0
        : event.key === "End"
          ? tabs.length - 1
          : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
    const id = tabs[next].id;
    tabs[next].click();
    document.getElementById(id)?.focus();
  });
}

// A tab bar plus a hidden empty panel for each unselected tab, so every tab controls an existing panel. `items` is [[id, text]].
// The selected tab's panel is the caller's: wrap its content with `tabPanel(node, group, selected)`.
export function tabBar(group, label, items, selected, choose, { barClass = "", tabClass = "" } = {}) {
  const bar = el("div", barClass);
  bar.setAttribute("aria-label", label);
  for (const [id, text] of items) {
    const button = el("button", tabClass, text);
    button.type = "button";
    button.id = `${group}-tab-${id}`;
    button.setAttribute("role", "tab");
    button.setAttribute("aria-controls", `${group}-panel-${id}`);
    tabState(button, id === selected);
    button.addEventListener("click", () => choose(id));
    bar.append(button);
  }
  initTabList(bar);
  const fragment = document.createDocumentFragment();
  fragment.append(bar);
  for (const [id] of items) {
    if (id === selected) continue;
    const panel = tabPanel(el("div"), group, id);
    panel.hidden = true;
    fragment.append(panel);
  }
  return fragment;
}

// Make `node` the panel of tab `selected`. A node that has an id of its own keeps it, inside a wrapper that takes the panel's.
export function tabPanel(node, group, selected, { wrapClass = "" } = {}) {
  if (node.id) {
    const wrap = el("div", wrapClass);
    wrap.append(node);
    node = wrap;
  }
  node.id = `${group}-panel-${selected}`;
  node.setAttribute("role", "tabpanel");
  node.setAttribute("aria-labelledby", `${group}-tab-${selected}`);
  node.tabIndex = 0;
  return node;
}

const available = (node) => !node.disabled && !node.closest('[hidden], [inert], [aria-hidden="true"]') && node.getClientRects().length > 0;
const focusable = (dialog) => [...dialog.querySelectorAll(controls)].filter((node) => node.tabIndex >= 0 && available(node));

// Escape closes; Tab and Shift+Tab wrap inside the dialog.
export function initDialog(dialog, close) {
  dialog.tabIndex = -1;
  dialog.onkeydown = (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
    if (event.key !== "Tab") return;
    const nodes = focusable(dialog);
    const index = nodes.indexOf(document.activeElement);
    if (!nodes.length || index < 0 || (!event.shiftKey && index === nodes.length - 1) || (event.shiftKey && index === 0)) {
      event.preventDefault();
      (event.shiftKey ? (nodes.at(-1) ?? dialog) : (nodes[0] ?? dialog)).focus();
    }
  };
}

// Reveal a modal dialog: the rest of the page turns `inert` (`keep` ids stay live, such as a backdrop), the invoker is remembered.
export function openDialog(dialog, { keep = [] } = {}) {
  if (!dialog.inert && dialog.getAttribute("aria-hidden") === "false") return;
  invoker = document.activeElement;
  background = [...document.body.children]
    .filter((node) => node !== dialog && !node.contains(dialog) && !keep.includes(node.id))
    .map((node) => [node, node.inert]);
  background.forEach(([node]) => {
    node.inert = true;
  });
  dialog.inert = false;
  dialog.setAttribute("aria-hidden", "false");
  dialog.focus();
}

// Hide it again and give focus back to the invoker, or to `fallback` (an element or a selector) when the invoker is gone.
export function closeDialog(dialog, { fallback = null } = {}) {
  dialog.inert = true;
  dialog.setAttribute("aria-hidden", "true");
  background.forEach(([node, inert]) => {
    node.inert = inert;
  });
  background = [];
  const next = typeof fallback === "string" ? document.querySelector(fallback) : fallback;
  (invoker?.isConnected && available(invoker) ? invoker : next)?.focus();
  invoker = null;
}

const focusKey = (node) =>
  node.id || [node.tagName, node.getAttribute("aria-label") ?? node.textContent, node.closest("[data-run]")?.dataset.run ?? ""].join("|");

// Run a redraw of the dialog's content and put focus back on the control that replaced the focused one.
export function preserveDialogFocus(dialog, update) {
  const active = document.activeElement;
  const key = dialog.contains(active) ? focusKey(active) : null;
  update();
  if (key && !dialog.inert && dialog.getAttribute("aria-hidden") === "false") {
    const replacement = [...dialog.querySelectorAll(controls)].find((node) => focusKey(node) === key && available(node));
    (replacement ?? dialog).focus({ preventScroll: true });
  }
}
