export type StepState = "done" | "now" | "waiting" | "failed" | "todo";

export interface Step {
  id: string;
  label: string;
  state: StepState;
  attempts?: number | undefined;
}

const SAID: Record<StepState, string> = { done: "done", now: "in progress", waiting: "waiting", failed: "failed", todo: "not started" };

export const stepSummary = (steps: Step[]): string => {
  const at = steps.find((s) => s.state === "now" || s.state === "waiting" || s.state === "failed");
  const done = steps.filter((s) => s.state === "done").length;
  if (!at) {
    return `${done} of ${steps.length} steps done`;
  }
  return `Step ${steps.indexOf(at) + 1} of ${steps.length}, ${at.label}: ${SAID[at.state]}`;
};

export function Steps({ steps }: { steps: Step[] }) {
  return (
    <span className="k-steps" role="img" aria-label={stepSummary(steps)}>
      {steps.map((s) => (
        <span key={s.id} className="k-step" data-state={s.state} title={`${s.label}: ${SAID[s.state]}`} />
      ))}
    </span>
  );
}
