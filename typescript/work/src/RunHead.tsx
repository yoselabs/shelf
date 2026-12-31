import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import { Card } from "@shelf/ui-kit/Card";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Status } from "@shelf/ui-kit/Status";
import { Text } from "@shelf/ui-kit/Text";
import { useState } from "react";
import { Concern } from "./Concern";
import type { Plan } from "./limits";
import { type Reply, useReceipts } from "./Receipt";
import { RunDetail } from "./RunDetail";
import { concernSaid, progressSaid, runStatus, stopSaid, timeSaid } from "./words";

export interface RunHeadProps {
  run: RunLine;
  warnings: Warning[];
  now: number;
  plans?: Plan[] | undefined;
  onWarning: (w: Warning, verdict: "expected" | "real", action?: "stop") => Reply;
}

export function RunHead({ run, warnings, now, plans, onWarning }: RunHeadProps) {
  const [asking, setAsking] = useState(false);
  const { receipts, track } = useReceipts();
  const mine = warnings.filter((w) => w.run === run.id);
  const open = mine.filter((w) => !w.dismissed);
  const stuck = mine.some((w) => w.kind === "stuck");
  const active = concernSaid(open, run);
  const left = concernSaid(
    mine.filter((w) => w.dismissed),
    run,
  );
  const concern = active ?? left;
  const status = runStatus(run, stuck);
  const stopper = mine.find((w) => w.actions.includes("stop"));
  const leave = () => {
    for (const w of open) {
      track("decision", onWarning(w, "expected"));
    }
  };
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
      {concern ? (
        <Concern
          concern={concern}
          left
          receipt={receipts.decision}
          onLeave={active ? leave : undefined}
          onStop={stopper ? () => setAsking(true) : undefined}
        />
      ) : null}
      {left && !active ? <Text tone="muted">You left this run running despite the warning above.</Text> : null}
      <Details summary="Steps, tokens and slot">
        <RunDetail run={run} stuck={stuck} now={now} plans={plans} />
      </Details>
      <Confirm
        open={asking}
        title={`Stop "${run.ticket.title}"?`}
        confirm="Stop the run"
        onConfirm={() => (stopper ? track("decision", onWarning(stopper, "real", "stop")) : undefined)}
        onClose={() => setAsking(false)}
      >
        {stopSaid(run)}
      </Confirm>
    </Card>
  );
}
