import { Empty } from "@shelf/ui-kit/Banner";
import { ShowMore } from "@shelf/ui-kit/Button";
import { Choice } from "@shelf/ui-kit/Choice";
import { CodeBlock } from "@shelf/ui-kit/Diff";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Row } from "@shelf/ui-kit/Row";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Badge, Status } from "@shelf/ui-kit/Status";
import { Code, Text } from "@shelf/ui-kit/Text";
import type { Tone } from "@shelf/ui-kit/tone";
import { useState } from "react";
import { type Command, type Entry, type Helper, KIND_SAID, onlyFailures, type Said, type Step, stepTally, took } from "./log";
import { Prose } from "./Question";

const SHOWS = [
  { id: "all" as const, label: "Everything" },
  { id: "failed" as const, label: "Only failures" },
];

const STATE_SAID: Record<Command["state"], { label: string; tone: Tone } | null> = {
  running: { label: "Running", tone: "info" },
  failed: { label: "Failed", tone: "bad" },
  lost: { label: "No result recorded", tone: "warn" },
  ok: null,
  done: null,
};

const TAIL = 6;

function CommandAside({ c }: { c: Command }) {
  const state = STATE_SAID[c.state];
  const label = c.state === "failed" && c.exit !== undefined ? `Failed, exit ${c.exit}` : state?.label;
  return (
    <>
      {state ? <Status tone={state.tone}>{label}</Status> : null}
      {c.ms === undefined ? null : (
        <Text size="caption" tone="muted" num>
          {took(c.ms)}
        </Text>
      )}
    </>
  );
}

function CommandRow({ c }: { c: Command }) {
  const [open, setOpen] = useState(false);
  const failed = c.state === "failed";
  const visible = open || failed;
  const shown = open ? c.output : c.output.slice(-TAIL);
  const hidden = c.output.length - (visible ? shown.length : 0);
  return (
    <Row lead={KIND_SAID[c.kind]} tone={failed ? "bad" : undefined} aside={<CommandAside c={c} />}>
      <Code>{c.text}</Code>
      {visible && shown.length > 0 ? <CodeBlock label={`Output of ${c.text}`} text={shown.join("\n")} /> : null}
      {hidden > 0 || open ? <ShowMore hidden={hidden} open={open} onToggle={() => setOpen(!open)} what="lines of output" /> : null}
    </Row>
  );
}

const WHO_SAID: Record<Said["who"], string> = { agent: "Agent", you: "You", note: "Note", problem: "Problem" };

function SaidRow({ s }: { s: Said }) {
  return (
    <Row lead={WHO_SAID[s.who]} tone={s.who === "problem" ? "bad" : undefined}>
      <Text as="p" tone={s.who === "note" ? "muted" : undefined}>
        <Prose text={s.text} />
      </Text>
    </Row>
  );
}

const HELPER_SAID: Record<Helper["status"], string> = { running: "working", done: "finished", failed: "failed" };

function HelperRow({ h }: { h: Helper }) {
  const cost = typeof h.cost === "number" ? ` · $${h.cost.toFixed(2)}` : "";
  return (
    <Row lead="Helper" tone={h.status === "failed" ? "bad" : undefined}>
      <Text as="p">
        A helper agent, {h.title}, {HELPER_SAID[h.status]}
        {cost}
      </Text>
    </Row>
  );
}

function EntryRow({ e }: { e: Entry }) {
  if (e.is === "command") {
    return <CommandRow c={e} />;
  }
  return e.is === "said" ? <SaidRow s={e} /> : <HelperRow h={e} />;
}

function stepTitle(step: Step, names: Record<string, string>): string {
  if (step.node === null) {
    return "Setup";
  }
  const name = names[step.node] ?? `${step.node.charAt(0).toUpperCase()}${step.node.slice(1)}`;
  return step.attempt > 1 ? `${name}, attempt ${step.attempt}` : name;
}

export interface ActivityProps {
  steps: Step[];
  only?: string | null | undefined;
  names?: Record<string, string> | undefined;
  since?: number | undefined;
}

export function Activity({ steps, only, names = {}, since }: ActivityProps) {
  const [show, setShow] = useState<"all" | "failed">("all");
  const inStep = only ? steps.filter((s) => s.node === only) : steps;
  const shown = show === "failed" ? onlyFailures(inStep) : inStep;
  const last = shown.at(-1)?.key;
  return (
    <Stack gap={3} className="k-root">
      <Inline>
        <Choice label="What to show" options={SHOWS} value={show} onChange={setShow} />
      </Inline>
      {shown.length === 0 ? (
        <Empty title={show === "failed" ? "Nothing has failed in this run." : "Nothing has happened in this run yet."} />
      ) : (
        <Items label="What the run did, step by step">
          {shown.map((step) => {
            const tally = stepTally(step);
            return (
              <Item
                key={step.key === last ? `${step.key}:latest` : step.key}
                title={stepTitle(step, names)}
                line={tally.said}
                tone={tally.failed > 0 ? "bad" : undefined}
                aside={since && step.at && step.at > since ? <Badge tone="info">New</Badge> : undefined}
                open={step.key === last}
              >
                <Stack gap={2}>
                  {step.entries.map((e) => (
                    <EntryRow key={e.key} e={e} />
                  ))}
                </Stack>
              </Item>
            );
          })}
        </Items>
      )}
    </Stack>
  );
}
