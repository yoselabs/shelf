import type { FeatureCard } from "@shelf/ui-contract/feature";

export const featureCards: FeatureCard[] = [
  {
    id: "F-20261231-c3d4",
    title: "Ask-and-wait for stuck runs",
    phase: "shaping",
    tasks: { total: 0, merged: 0, running: 0, stuck: 0, waiting: 0 },
    cost: null,
    needs: "2 questions for you",
  },
  {
    id: "F-20261231-e5f6",
    title: "Quota wait shown on the floor",
    phase: "building",
    tasks: { total: 8, merged: 5, running: 2, stuck: 1, waiting: 0 },
    cost: 6.4,
    budgetUsd: 8,
    needs: "T6 stuck: same gate failure twice",
  },
  {
    id: "F-20261231-0a1b",
    title: "Slot library switch-over",
    phase: "building",
    tasks: { total: 5, merged: 1, running: 1, stuck: 0, waiting: 3 },
    cost: 2.2,
    budgetUsd: 12,
  },
  {
    id: "F-20261231-7788",
    title: "Retry cap on the outbox",
    phase: "checking",
    tasks: { total: 3, merged: 3, running: 0, stuck: 0, waiting: 0 },
    cost: 3.9,
  },
  {
    id: "F-20261231-a1b2",
    title: "Badge for unusually costly runs",
    phase: "review",
    tasks: { total: 3, merged: 3, running: 0, stuck: 0, waiting: 0 },
    proven: { done: 2, total: 4 },
    cost: 4.2,
    needs: "2 promises not proven",
  },
  {
    id: "F-20261230-9911",
    title: "Warn on repeated gate failure",
    phase: "merged",
    tasks: { total: 4, merged: 4, running: 0, stuck: 0, waiting: 0 },
    proven: { done: 3, total: 3 },
    cost: 5.1,
  },
];
