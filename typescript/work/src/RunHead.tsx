import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import { Card } from "@shelf/ui-kit/Card";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Status } from "@shelf/ui-kit/Status";
import { Text } from "@shelf/ui-kit/Text";
import type { Plan } from "./limits";
import type { Reply } from "./Receipt";
import { RunBody, runConcern } from "./RunBody";
import { progressSaid, runStatus, silentStatus, timeSaid } from "./words";

export interface RunHeadProps {
  run: RunLine;
  warnings: Warning[];
  now: number;
  plans?: Plan[] | undefined;
  onWarning: (w: Warning, verdict: "expected" | "real", action?: "stop") => Reply;
}

export function RunHead({ run, warnings, now, plans, onWarning }: RunHeadProps) {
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
          <Text tone="muted">{[progressSaid(run, stuck), timeSaid(run)].filter(Boolean).join(" · ")}</Text>
        </Inline>
      </Stack>
      <RunBody run={run} warnings={warnings} now={now} plans={plans} folded onWarning={onWarning} />
    </Card>
  );
}
