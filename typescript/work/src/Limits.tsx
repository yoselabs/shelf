import type { RunLine, Warning } from "@shelf/ui-contract/briefing";
import { Banner } from "@shelf/ui-kit/Banner";
import { Card } from "@shelf/ui-kit/Card";
import { Section } from "@shelf/ui-kit/Section";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Status } from "@shelf/ui-kit/Status";
import { Text } from "@shelf/ui-kit/Text";
import type { ReactNode } from "react";
import { type LimitsSaid, limitsSaid, type Plan, type PlanSaid, samePlan } from "./limits";

function PlanRow({ p, notes, action }: { p: PlanSaid; notes: Warning[]; action?: ((w: Warning) => ReactNode) | undefined }) {
  return (
    <Card tone={p.state === "open" ? undefined : p.tone}>
      <Inline gap={2} align="baseline" justify="between">
        <Text strong>{p.name}</Text>
        <Status tone={p.tone}>{p.label}</Status>
      </Inline>
      <Text as="p" tone={p.state === "open" ? "muted" : undefined}>
        {[p.sentence, p.effect].filter(Boolean).join(" ")}
      </Text>
      {notes.map((w) => (
        <Stack key={w.id} gap={1}>
          <Text as="p" tone={w.severity === "bad" ? "bad" : "warn"}>
            {w.text}
          </Text>
          {action?.(w)}
        </Stack>
      ))}
    </Card>
  );
}

export function WholeLimit({ said }: { said: LimitsSaid }) {
  return said.whole ? <Banner tone="bad" title={said.whole} /> : null;
}

export function planWarnings(warnings: Warning[], plans: Plan[]): Warning[] {
  return warnings.filter((w) => w.scope === "plan" && !w.dismissed && plans.some((p) => samePlan(w.plan, p)));
}

export interface LimitsProps {
  plans: Plan[];
  runs: RunLine[];
  now: number;
  warnings?: Warning[] | undefined;
  action?: ((w: Warning) => ReactNode) | undefined;
}

export function Limits({ plans, runs, now, warnings = [], action }: LimitsProps) {
  const mine = planWarnings(warnings, plans);
  if (plans.length === 0) {
    return null;
  }
  const said = limitsSaid(plans, runs, now);
  return (
    <Section
      title={plans.length === 1 ? "Limit" : "Limits"}
      level={3}
      note={said.grouped ? "Each plan has its own limit. They are not added up." : undefined}
    >
      {said.groups.map((g) => (
        <Stack key={g.id} gap={2}>
          {said.grouped ? (
            <Text size="caption" tone="muted" strong>
              {g.label}
            </Text>
          ) : null}
          {g.plans.map((p) => (
            <PlanRow
              key={p.id}
              p={p}
              action={action}
              notes={mine.filter((w) => plans.some((plan) => plan.id === p.id && samePlan(w.plan, plan)))}
            />
          ))}
        </Stack>
      ))}
    </Section>
  );
}
