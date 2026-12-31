import { fmtDur, fmtFresh, type RunLine } from "@shelf/ui-contract/briefing";
import { Button } from "@shelf/ui-kit/Button";
import { Fields } from "@shelf/ui-kit/Facts";
import { Stack } from "@shelf/ui-kit/Stack";
import { STEP_SAID, Steps } from "@shelf/ui-kit/Steps";
import { Text } from "@shelf/ui-kit/Text";
import { type Plan, runLimit } from "./limits";
import { Term } from "./Term";
import { Usage } from "./Usage";
import { runSteps, type StepRow, slotText, stepRows, when } from "./words";

const AGAIN = { failed: "Failed, so the run went back. It runs again later", ran: "Ran once and runs again later" };

function stepLine(s: StepRow): string {
  const bits = [s.again ? AGAIN[s.again] : STEP_SAID[s.state]];
  if (s.attempts > 1) {
    bits.push(`${s.attempts} attempts`);
  }
  if (s.activeSec !== null) {
    bits.push(s.usualSec ? `${fmtDur(s.activeSec)} of about ${fmtDur(s.usualSec)}` : fmtDur(s.activeSec));
  }
  if (s.freshTokens !== null) {
    bits.push(`${fmtFresh(s.freshTokens)} new tokens`);
  }
  return bits.join(" · ");
}

function planFact(run: RunLine, plans: Plan[], now: number) {
  const limit = runLimit(run, plans, now);
  if (!limit) {
    return [];
  }
  return [{ id: "plan", label: "Plan", value: <Text tone={limit.tone === "neutral" ? undefined : limit.tone}>{limit.text}</Text> }];
}

export interface RunDetailProps {
  run: RunLine;
  stuck: boolean;
  now: number;
  onOpen?: ((runId: string) => void) | undefined;
  plans?: Plan[] | undefined;
  known?: Known[] | undefined;
}

export type Known = "path" | "concern" | "slot";

function StepsSpent({ run, stuck, known }: { run: RunLine; stuck: boolean; known: Known[] }) {
  const spent = stepRows(run, stuck).filter((s) => s.used);
  const path = known.includes("path") ? null : <Steps steps={runSteps(run, stuck)} />;
  if (!path && spent.length === 0) {
    return null;
  }
  return (
    <Stack gap={2}>
      {path}
      {spent.length > 0 ? <Fields items={spent.map((s) => ({ id: s.id, label: s.label, value: stepLine(s) }))} /> : null}
    </Stack>
  );
}

export function RunDetail({ run, stuck, now, onOpen, plans = [], known = [] }: RunDetailProps) {
  const w = run.workflow;
  const doing = run.doing
    ? [
        { id: "now", label: "Doing now", value: run.doing.now },
        ...(run.doing.said ? [{ id: "said", label: "Last said", value: run.doing.said }] : []),
      ]
    : [];
  const facts = [
    ...doing,
    { id: "tokens", label: <Term word="new tokens">New tokens</Term>, value: <Usage run={run} /> },
    ...(known.includes("slot")
      ? []
      : [
          {
            id: "slot",
            label: <Term word="slot">Slot</Term>,
            value: `${slotText(run) || "No slot yet"}${run.mode === "fresh" ? " (fresh sandbox, built for this run)" : ""}`,
          },
        ]),
    ...planFact(run, plans, now),
    { id: "how", label: "Workflow", value: `${w.name}, version ${w.version}${w.experiment ? `, trial ${w.experiment.name}` : ""}` },
    ...(run.startedAt ? [{ id: "start", label: "Started", value: when(run.startedAt, now) }] : []),
    { id: "id", label: "Ticket", value: run.ticket.id },
  ];
  return (
    <Stack gap={4}>
      <StepsSpent run={run} stuck={stuck} known={known} />
      <Fields items={facts} />
      {onOpen ? (
        <div>
          <Button small onClick={() => onOpen(run.id)}>
            Open the whole run
          </Button>
        </div>
      ) : null}
    </Stack>
  );
}
