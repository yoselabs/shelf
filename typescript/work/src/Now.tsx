import { contextShare, type Health, health, problems, type RunStatus } from "@shelf/ui-contract";
import { Banner } from "@shelf/ui-kit/Banner";
import { Details } from "@shelf/ui-kit/Details";
import { Fields } from "@shelf/ui-kit/Facts";
import { Gauge } from "@shelf/ui-kit/Gauge";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Status } from "@shelf/ui-kit/Status";
import { Text } from "@shelf/ui-kit/Text";
import type { Tone } from "@shelf/ui-kit/tone";
import { took } from "./log";

export interface NowProps {
  status: RunStatus;
  now: number;
  blocked?: boolean | undefined;
  quietAfter?: number | undefined;
  stuckAfter?: number | undefined;
}

const QUIET: Partial<Record<Health, { label: string; tone: Tone }>> = {
  quiet: { label: "Quiet", tone: "warn" },
  stuck: { label: "No sign of life", tone: "bad" },
  blocked: { label: "Waiting for you", tone: "info" },
};

const span = (sec: number): string => (sec < 1 ? "a moment" : took(sec * 1000));

export function nowSaid(s: RunStatus, now: number, h: Health): string {
  if (h === "done") {
    return `Finished after ${span(s.lastEventAt - s.startedAt)}`;
  }
  if (h === "blocked") {
    return "Waiting for your answer";
  }
  if (s.running) {
    return `Running ${s.running.text} for ${span(now - s.running.startedAt)}`;
  }
  return `Waiting for the model for ${span(now - s.lastEventAt)}`;
}

const money = (usd: number | null): string => (usd === null ? "Not priced" : `$${usd.toFixed(2)}`);

function facts(s: RunStatus, now: number) {
  const share = contextShare(s.context);
  const failed = s.commands.failed > 0 ? `, ${s.commands.failed} failed` : "";
  return [
    { id: "agent", label: "Agent", value: `${s.model} on ${s.harness}` },
    { id: "context", label: "Context window", value: <Gauge label="Used" percent={share === null ? null : Math.round(share * 100)} /> },
    { id: "cost", label: "Cost so far", value: money(s.costUsd) },
    { id: "commands", label: "Commands", value: `${s.commands.total}${failed}` },
    { id: "age", label: "This agent started", value: `${span(now - s.startedAt)} ago` },
  ];
}

export function Now({ status, now, blocked, quietAfter, stuckAfter }: NowProps) {
  const h = health(status, now, { quietAfter, stuckAfter, blocked });
  const quiet = QUIET[h];
  const found = problems(status, now, h);
  return (
    <Stack gap={2} className="k-root k-pad">
      {h === "blocked" ? null : (
        <Inline gap={3}>
          {quiet ? <Status tone={quiet.tone}>{quiet.label}</Status> : null}
          <Text>{nowSaid(status, now, h)}</Text>
        </Inline>
      )}
      {found.map((p) => (
        <Banner key={p.id} tone={p.severity === "bad" ? "bad" : "warn"} title={p.title}>
          {p.detail}
        </Banner>
      ))}
      <Details summary="Agent, context and cost">
        <Fields items={facts(status, now)} />
      </Details>
    </Stack>
  );
}
