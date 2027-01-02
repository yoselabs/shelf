import "../kit.css";

export type StepState = "done" | "now" | "waiting" | "failed" | "todo";

export interface Step {
  id: string;
  label: string;
  state: StepState;
  attempts?: number | undefined;
}

export const STEP_SAID: Record<StepState, string> = {
  done: "Done",
  now: "In progress",
  waiting: "Waiting",
  failed: "Failed",
  todo: "Not started",
};

export const stepSummary = (steps: Step[]): string => {
  const at = steps.find((s) => s.state === "now" || s.state === "waiting" || s.state === "failed");
  const done = steps.filter((s) => s.state === "done").length;
  if (!at) {
    return `${done} of ${steps.length} steps done`;
  }
  return `Step ${steps.indexOf(at) + 1} of ${steps.length}, ${at.label}: ${STEP_SAID[at.state].toLowerCase()}`;
};

function Named({ steps }: { steps: Step[] }) {
  const at = steps.findIndex((s) => s.state === "now" || s.state === "waiting" || s.state === "failed");
  return (
    <span className="k-path-box">
      <span className="k-path" role="img" aria-label={stepSummary(steps)} data-few={steps.length <= 4 || undefined}>
        {steps.map((s, i) => (
          <span key={s.id} className="k-path-step" data-state={s.state} data-here={i === at || undefined}>
            <span className="k-path-bar" />
            <span className="k-path-name">
              {s.label}
              {i === at && s.attempts && s.attempts > 1 ? `, attempt ${s.attempts}` : ""}
            </span>
          </span>
        ))}
        {at >= 0 ? (
          <span className="k-path-short">
            {steps[at]?.label}, step {at + 1} of {steps.length}
          </span>
        ) : null}
      </span>
    </span>
  );
}

export function Steps({ steps, named = false }: { steps: Step[]; named?: boolean }) {
  if (named) {
    return <Named steps={steps} />;
  }
  return (
    <span className="k-steps" role="img" aria-label={stepSummary(steps)} data-many={steps.length > 12 || undefined}>
      {steps.map((s) => (
        <span key={s.id} className="k-step" data-state={s.state} title={`${s.label}: ${STEP_SAID[s.state].toLowerCase()}`} />
      ))}
    </span>
  );
}
