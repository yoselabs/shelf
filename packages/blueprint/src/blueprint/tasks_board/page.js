const expanded = new Set();
const closedOpen = new Set();
const pick = document.getElementById("epic-pick");
const FIELDS = ["label", "pri", "status", "q"];
const state = Object.assign(
  { epic: pick.value, view: "tree", label: "", pri: "", status: "", q: "" },
  Object.fromEntries(new URLSearchParams(location.hash.slice(1))),
);
function control(name) {
  return document.getElementById(`f-${name}`);
}
function matches(el) {
  const d = el.dataset;
  if (state.status === "ready" ? d.ready !== "1" : state.status && d.status !== state.status) return false;
  if (state.pri && d.pri !== state.pri) return false;
  if (state.label && !d.labels.includes(` ${state.label} `)) return false;
  return !state.q || d.text.includes(state.q.toLowerCase());
}
function apply() {
  if (![...pick.options].some((o) => o.value === state.epic)) state.epic = pick.value;
  pick.value = state.epic;
  for (const f of FIELDS) control(f).value = state[f];
  document.body.className = `v-${state.view}`;
  for (const b of document.querySelectorAll("button[data-view]")) b.classList.toggle("on", b.dataset.view === state.view);
  for (const s of document.querySelectorAll("section.epic")) s.classList.toggle("on", s.dataset.epic === state.epic);
  for (const el of document.querySelectorAll(".row, .card")) el.classList.toggle("nomatch", !matches(el));
  for (const id of expanded) {
    for (const row of document.querySelectorAll(`.row[data-bead="${id}"]`)) row.nextElementSibling.classList.add("on");
  }
  for (const d of document.querySelectorAll("section.epic details")) d.open = closedOpen.has(d.closest("section").dataset.epic);
  const params = new URLSearchParams(Object.entries(state).filter(([, v]) => v));
  history.replaceState(null, "", `#${params.toString()}`);
}
document.addEventListener("click", (ev) => {
  const view = ev.target.closest("button[data-view]");
  if (view) {
    state.view = view.dataset.view;
    apply();
    return;
  }
  const row = ev.target.closest(".row");
  const d = row?.nextElementSibling;
  if (d?.classList.contains("detail")) {
    d.classList.toggle("on");
    if (d.classList.contains("on")) expanded.add(row.dataset.bead);
    else expanded.delete(row.dataset.bead);
  }
});
document.addEventListener(
  "toggle",
  (ev) => {
    if (ev.target.tagName !== "DETAILS") return;
    const epic = ev.target.closest("section").dataset.epic;
    if (ev.target.open) closedOpen.add(epic);
    else closedOpen.delete(epic);
  },
  true,
);
pick.addEventListener("change", () => {
  state.epic = pick.value;
  apply();
});
for (const f of FIELDS)
  control(f).addEventListener("input", () => {
    state[f] = control(f).value;
    apply();
  });
async function refresh() {
  try {
    const data = await (await fetch("/data")).json();
    pick.innerHTML = data.options;
    control("label").innerHTML = data.labels;
    document.querySelector("main").innerHTML = data.sections;
    apply();
  } catch {
    document.title = "Tasks (offline)";
  }
}
apply();
setInterval(refresh, 5000);
