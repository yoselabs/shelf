import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { Text } from "@shelf/ui-kit/Text";
import { useState } from "react";
import { Concern } from "./Concern";
import type { Plan } from "./limits";
import { type Reply, useReceipts } from "./Receipt";
import { type Known, RunDetail } from "./RunDetail";
import { concernSaid, stopSaid } from "./words";

export interface RunBodyProps {
  run: RunLine;
  warnings: Warning[];
  now: number;
  plans?: Plan[] | undefined;
  folded?: boolean | undefined;
  known?: Known[] | undefined;
  onWarning: (w: Warning, verdict: "expected" | "real", action?: "stop") => Reply;
  onOpen?: ((runId: string) => void) | undefined;
}

export function runConcern(run: RunLine, warnings: Warning[]) {
  const mine = warnings.filter((w) => w.run === run.id);
  const open = mine.filter((w) => !w.dismissed);
  const active = concernSaid(open, run);
  const left = concernSaid(
    mine.filter((w) => w.dismissed),
    run,
  );
  return { mine, open, active, left, stuck: mine.some((w) => w.kind === "stuck") };
}

export function RunBody({ run, warnings, now, plans, folded = false, known = [], onWarning, onOpen }: RunBodyProps) {
  const [asking, setAsking] = useState(false);
  const { receipts, track } = useReceipts();
  const { mine, open, active, left, stuck } = runConcern(run, warnings);
  const concern = active ?? left;
  const stopper = mine.find((w) => w.actions.includes("stop"));
  const leave = () => {
    for (const w of open) {
      track("decision", onWarning(w, "expected"));
    }
  };
  const detail = <RunDetail run={run} stuck={stuck} now={now} plans={plans} known={known} onOpen={onOpen} />;
  return (
    <>
      {concern ? (
        <Concern
          concern={concern}
          left={!(active && known.includes("concern"))}
          receipt={receipts.decision}
          onLeave={active ? leave : undefined}
          onStop={stopper ? () => setAsking(true) : undefined}
        />
      ) : null}
      {left && !active ? <Text tone="muted">You left this run running despite the warning above.</Text> : null}
      {folded ? <Details summary="Steps, tokens and slot">{detail}</Details> : detail}
      <Confirm
        open={asking}
        title={`Stop "${run.ticket.title}"?`}
        confirm="Stop the run"
        onConfirm={() => (stopper ? track("decision", onWarning(stopper, "real", "stop")) : undefined)}
        onClose={() => setAsking(false)}
      >
        {stopSaid(run)}
      </Confirm>
    </>
  );
}
