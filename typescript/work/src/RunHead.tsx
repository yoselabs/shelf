import type { HoldQuestion } from "@shelf/ui-contract";
import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import { Card } from "@shelf/ui-kit/Card";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Status } from "@shelf/ui-kit/Status";
import { Steps } from "@shelf/ui-kit/Steps";
import { Text } from "@shelf/ui-kit/Text";
import type { Plan } from "./limits";
import { Prose, Question } from "./Question";
import { type Reply, useReceipts } from "./Receipt";
import { RunBody, runConcern } from "./RunBody";
import type { Known } from "./RunDetail";
import { runStatus, runSteps, silentStatus, timeSaid } from "./words";

export interface RunHeadProps {
  run: RunLine;
  warnings: Warning[];
  now: number;
  plans?: Plan[] | undefined;
  need?: HoldQuestion | undefined;
  freeText?: boolean | undefined;
  onWarning: (w: Warning, verdict: "expected" | "real", action?: "stop") => Reply;
  onAnswer?: ((q: HoldQuestion, answer: string) => Reply) | undefined;
}

function Asked({
  need,
  freeText,
  onAnswer,
}: {
  need: HoldQuestion;
  freeText?: boolean | undefined;
  onAnswer: (q: HoldQuestion, a: string) => Reply;
}) {
  const { receipts, track } = useReceipts();
  return (
    <Stack gap={2}>
      <Text strong dir="auto">
        <Prose text={need.prompt} />
      </Text>
      <Question q={need} receipt={receipts.answer} freeText={freeText} onSend={(a) => track("answer", onAnswer(need, a))} />
    </Stack>
  );
}

const KNOWN: Known[] = ["path"];

export function RunHead({ run, warnings, now, plans, need, freeText, onWarning, onAnswer }: RunHeadProps) {
  const { active, stuck } = runConcern(run, warnings);
  const status = stuck ? silentStatus(run) : runStatus(run);
  return (
    <Card tone={active?.tone} className="k-root">
      <Stack gap={1}>
        <Text size="title" strong>
          {run.ticket.title}
        </Text>
        <Inline gap={3}>
          <Status tone={status.tone}>{status.label}</Status>
          <Text tone="muted">{timeSaid(run)}</Text>
        </Inline>
      </Stack>
      <Steps named steps={runSteps(run, stuck)} />
      {need && onAnswer ? <Asked need={need} freeText={freeText} onAnswer={onAnswer} /> : null}
      <RunBody run={run} warnings={warnings} now={now} plans={plans} folded known={KNOWN} onWarning={onWarning} />
    </Card>
  );
}
