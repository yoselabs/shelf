import type { EvidenceArtifact, EvidenceItem, FeatureView, Hunk } from "@shelf/ui-contract/review";

const svg = (body: string, w: number, h: number): string =>
  `data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" font-family="system-ui,sans-serif" font-size="13">${body}</svg>`)}`;

function rowSvg(y: number, w: number, label: [string, string], shape: Shape): string {
  const [t, c] = label;
  const name = shape.view === "phone" ? t.slice(0, 15) : t;
  const pill =
    shape.badge === "with"
      ? `<rect x="${w - 112}" y="${y + 24}" width="98" height="17" rx="8" fill="#b26a00"/><text x="${w - 104}" y="${y + 37}" fill="#fff" font-size="11">2.4× usual cost</text>`
      : "";
  return `<rect x="10" y="${y}" width="${w - 20}" height="46" rx="6" fill="#fff" stroke="#dfe2e8"/><text x="22" y="${y + 20}" fill="#1d2230">${name}</text><text x="22" y="${y + 37}" fill="#69708a">${c}</text>${pill}`;
}

const RUNS: [string, string][] = [
  ["T-101 outbox retry cap", "$0.42"],
  ["T-102 gate summary parser", "$3.10"],
  ["T-103 spell check", "$0.18"],
];

interface Shape {
  badge: "with" | "without";
  view: "wide" | "empty" | "phone";
}

const SIZE = { wide: [420, 230], empty: [420, 230], phone: [220, 300] } as const;

function boardPicture(shape: Shape): string {
  const [w, h] = SIZE[shape.view];
  let body = `<rect width="${w}" height="${h}" fill="#f4f5f8"/><text x="14" y="30" font-weight="700" fill="#1d2230">Running</text>`;
  const rows = shape.view === "empty" ? [] : RUNS;
  if (rows.length === 0) {
    body += `<text x="14" y="78" fill="#69708a">No runs yet</text>`;
  }
  rows.forEach((r, i) => {
    body += rowSvg(54 + i * 54, w, r, { ...shape, badge: i === 1 ? shape.badge : "without" });
  });
  return svg(body, w, h);
}

const shot = (label: string, role: EvidenceArtifact["role"], pic: string, c?: string, viewport?: string): EvidenceArtifact => ({
  path: pic,
  mime: "image/svg+xml",
  role,
  label,
  ...(c ? { case: c } : {}),
  ...(viewport ? { viewport } : {}),
});

const a1: EvidenceItem = {
  id: "E1",
  acceptance: "A1",
  kind: "screenshot",
  status: "proven",
  commit: "9f3c2e1",
  summary: "Board with a run at 2.4× the median shows the badge",
  command: ["just", "proof-board", "out/"],
  exit: 0,
  artifacts: [
    shot("Run board before the feature: no badge on the $3.10 run", "before", boardPicture({ badge: "without", view: "wide" })),
    shot("Run board after: the $3.10 run carries a “2.4× usual cost” badge", "after", boardPicture({ badge: "with", view: "wide" })),
    shot("Empty board before", "before", boardPicture({ badge: "without", view: "empty" }), "empty"),
    shot("Empty board after: unchanged, no badge", "after", boardPicture({ badge: "with", view: "empty" }), "empty"),
    shot("Phone width before", "before", boardPicture({ badge: "without", view: "phone" }), "phone", "390x844"),
    shot("Phone width after: badge wraps under the cost", "after", boardPicture({ badge: "with", view: "phone" }), "phone", "390x844"),
  ],
};
const a2: EvidenceItem = {
  id: "E2",
  acceptance: "A2",
  kind: "test",
  status: "proven",
  commit: "9f3c2e1",
  summary: "Clicking the badge opens the costliest step",
  command: ["just", "test", "typescript/board"],
  exit: 0,
  receipt: { tests: { passed: 4, failed: 0 } },
  artifacts: [],
};
const a3: EvidenceItem = {
  id: "E3",
  acceptance: "A3",
  kind: "command",
  status: "stale",
  commit: "71ab0c4",
  summary: "Threshold read from yose.toml [cost] badge_ratio (made on an older commit)",
  command: ["yose", "config", "get", "cost.badge_ratio"],
  exit: 0,
  artifacts: [{ path: "A3/out.txt", mime: "text/plain", role: "after", text: "cost.badge_ratio = 2.0", label: "Command output" }],
};

const KIND: Record<string, "add" | "del"> = { "+": "add", "-": "del" };

const hunk = (header: string, spec: string[]): Hunk => ({
  header,
  lines: spec.map((s, i) => {
    const t = KIND[s.charAt(0)] ?? "ctx";
    return { t, text: s.slice(1), n: 10 + i };
  }),
});

export const reviewFixture: FeatureView = {
  id: "F-20261231-a1b2",
  title: "Badge for unusually costly runs",
  state: "ready_for_review",
  tip: "9f3c2e1",
  base: "5d0e77a",
  spec: {
    revision: 3,
    points: [
      {
        id: "A1",
        text: "A run card shows a badge when its cost is at least twice the median of the last ten runs.",
        proof_kind: "screenshot",
        status: "proven",
        evidence: ["E1"],
      },
      { id: "A2", text: "The badge opens the costliest step of that run.", proof_kind: "test", status: "proven", evidence: ["E2"] },
      { id: "A3", text: "The threshold is a setting, not a constant.", proof_kind: "command", status: "stale", evidence: ["E3"] },
      {
        id: "A4",
        text: "A run with fewer than five runs of history never gets a badge.",
        proof_kind: "test",
        status: "unproven",
        evidence: [],
      },
    ],
  },
  tasks: [
    { key: "T1", title: "Compute cost against history", state: "merged", serves: ["A1", "A4"], cost: 1.1 },
    { key: "T2", title: "Badge on the run card", state: "merged", serves: ["A1", "A2"], cost: 2.4 },
    { key: "T3", title: "Threshold setting", state: "merged", serves: ["A3"], cost: 0.7 },
  ],
  merges: [
    {
      task: "T1",
      merge_sha: "a41c9d0",
      commits: 3,
      files: [
        {
          path: "src/yosefactory/serve/model.py",
          adds: 7,
          dels: 1,
          hunks: [
            hunk("@@ def fold_run(run, history)", [
              " card = RunCard(id=run.id, cost=run.cost)",
              "-card.costly = False",
              "+ratio = cost_ratio(run.cost, history, window=10, floor=5)",
              "+card.cost_ratio = ratio",
              "+card.costly = ratio is not None and ratio >= settings.badge_ratio",
              " return card",
            ]),
            hunk("@@ def cost_ratio", [
              "+def cost_ratio(cost, history, window, floor):",
              "+    if cost is None or len(history) < floor:",
              "+        return None",
              "+    return cost / statistics.median(history[-window:])",
            ]),
          ],
        },
        {
          path: "tests/serve/test_cost_ratio.py",
          adds: 3,
          dels: 0,
          hunks: [
            hunk("@@ new file", [
              "+def test_no_badge_without_history():",
              "+    assert cost_ratio(3.0, [1.0] * 4, 10, 5) is None",
              "+    assert cost_ratio(3.0, [1.0] * 5, 10, 5) == 3.0",
            ]),
          ],
        },
      ],
    },
    {
      task: "T2",
      merge_sha: "b77e120",
      commits: 2,
      changed: true,
      files: [
        {
          path: "typescript/board/src/index.ts",
          adds: 4,
          dels: 0,
          hunks: [
            hunk("@@ function metaEl", [
              " const parts = [c.id, c.slot];",
              "+if (c.costly) {",
              "+  parts.push(badgeText(c.costRatio));",
              "+}",
              "+m.dataset.costly = String(Boolean(c.costly));",
            ]),
          ],
        },
        {
          path: "typescript/board/src/board.css",
          adds: 5,
          dels: 0,
          hunks: [
            hunk("@@ .yb-meta", ["+.yb-badge {", "+  background: var(--yose-warn);", "+  border-radius: 8px;", "+  padding: 0 6px;", "+}"]),
          ],
        },
      ],
    },
    {
      task: "T3",
      merge_sha: "c02f6a3",
      commits: 1,
      files: [{ path: "yose.toml", adds: 2, dels: 0, hunks: [hunk("@@ [cost]", ["+[cost]", "+badge_ratio = 2.0"])] }],
    },
  ],
  evidence: { tip: "9f3c2e1", items: [a1, a2, a3] },
  findings: [
    {
      source: "signal",
      layer: 2,
      kind: "behavior",
      text: "Run cards now show a badge when cost is at least twice the median.",
      why: "board card output changed",
      file: "typescript/board/src/index.ts",
    },
    {
      source: "signal",
      layer: 2,
      kind: "data",
      text: "The snapshot carries cost_ratio per run (a number or null).",
      why: "snapshot schema changed",
      file: "src/yosefactory/serve/model.py",
    },
    {
      source: "signal",
      layer: 2,
      kind: "interface",
      text: "New setting cost.badge_ratio in yose.toml, default 2.0.",
      why: "config surface changed",
      file: "yose.toml",
    },
    {
      source: "reviewer",
      layer: 3,
      level: "high",
      text: "A run that fails early is cheap, so it never gets a badge, though it may be the most wasteful.",
      why: "ratio looks at cost only, not at cost per useful step",
      file: "src/yosefactory/serve/model.py",
      line: 14,
    },
    {
      source: "signal",
      layer: 3,
      level: "medium",
      text: "Median of an unsorted slice: window is the last ten by position, not by finish time.",
      why: "ordering of history is not checked",
      file: "src/yosefactory/serve/model.py",
      line: 21,
    },
    {
      source: "reviewer",
      layer: 3,
      level: "low",
      text: "Badge colour reuses the warning token and may clash with the stuck marker.",
      why: "same colour, different meaning",
      file: "typescript/board/src/board.css",
    },
  ],
  review: { comments: [], waivers: [] },
};
