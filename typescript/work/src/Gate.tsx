import type { GateRun } from "@shelf/ui-contract/gate";
import { Details } from "@shelf/ui-kit/Details";
import { CodeBlock } from "@shelf/ui-kit/Diff";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Stack } from "@shelf/ui-kit/Stack";
import { Text } from "@shelf/ui-kit/Text";
import { Track } from "@shelf/ui-kit/Track";
import { type GateRow, type GateSaid, gateSaid } from "./gate";

const lineOf = (r: GateRow): string =>
  [[r.said, r.time].filter((x) => x !== "").join(", "), r.usual === "" ? "" : `Usually ${r.usual}`].filter((x) => x !== "").join(". ");

function StepList({ label, rows }: { label: string; rows: GateRow[] }) {
  return (
    <Items label={label}>
      {rows.map((r) => (
        <Item key={r.id} title={r.step} line={lineOf(r)} tone={r.tone}>
          {r.tail === undefined ? null : <CodeBlock label={`The end of the output of ${r.step}`} text={r.tail} />}
        </Item>
      ))}
    </Items>
  );
}

function Lanes({ said }: { said: GateSaid }) {
  return (
    <div className="k-wide-only">
      <Details summary="When each step ran">
        <Stack gap={1}>
          {said.lanes.map((l) => (
            <Track key={l.id} label={l.label} from={said.from} to={said.to} spans={l.spans} />
          ))}
          <Text tone="muted" size="caption">
            One line for each set of steps that ran side by side. A striped part is a step waiting for a free slot.
          </Text>
        </Stack>
      </Details>
    </div>
  );
}

export function Gate({ gate, now }: { gate: GateRun; now: number }) {
  const said = gateSaid(gate, now);
  return (
    <Stack gap={2}>
      <Text as="p" strong tone={said.tone}>
        {said.headline}
      </Text>
      {said.notable.length > 0 ? <StepList label="Steps that need a look" rows={said.notable} /> : null}
      {said.rest.length > 0 ? (
        <Details summary={said.notable.length > 0 ? `Show the other steps (${said.rest.length})` : `Show all steps (${said.rest.length})`}>
          <StepList label="The other steps" rows={said.rest} />
        </Details>
      ) : null}
      {said.lanes.length > 1 ? <Lanes said={said} /> : null}
    </Stack>
  );
}
