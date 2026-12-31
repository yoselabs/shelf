import type { Ticket } from "@shelf/ui-contract";
import { Link } from "@shelf/ui-kit/Link";
import { Stack } from "@shelf/ui-kit/Stack";
import { Text } from "@shelf/ui-kit/Text";
import { Prose } from "./Question";

export function doneSaid(t: Ticket): string {
  const total = t.acceptance.length;
  const done = t.acceptance.filter((a) => a.done).length;
  if (total === 0) {
    return "The ticket lists nothing to tick off.";
  }
  return done === total ? `All ${total} points are done.` : `${done} of ${total} points are done.`;
}

function Points({ t }: { t: Ticket }) {
  return (
    <Stack gap={2}>
      <Text strong>Done when</Text>
      <Text tone="muted">{doneSaid(t)}</Text>
      {t.acceptance.map((a) => (
        <Text key={a.text} as="p" tone={a.done ? "muted" : undefined} dir="auto">
          {a.done ? "Done: " : "Open: "}
          <Prose text={a.text} />
        </Text>
      ))}
    </Stack>
  );
}

export function TicketBody({ ticket }: { ticket: Ticket }) {
  const paragraphs = ticket.description.split(/\n{2,}/).filter((p) => p.trim() !== "");
  const blocked = ticket.blockedBy ?? [];
  const links = ticket.links ?? [];
  return (
    <Stack gap={4} className="k-root k-pad">
      <Stack gap={1}>
        <Text size="title" strong dir="auto">
          {ticket.title}
        </Text>
        <Text tone="muted">{[ticket.id, ...(ticket.labels ?? [])].join(" · ")}</Text>
      </Stack>
      {blocked.length > 0 ? <Text tone="warn">Blocked by {blocked.join(", ")}</Text> : null}
      <Stack gap={2}>
        {paragraphs.map((p) => (
          <Text key={p} as="p" dir="auto" className="k-pre">
            <Prose text={p} />
          </Text>
        ))}
      </Stack>
      <Points t={ticket} />
      {links.length > 0 ? (
        <Stack gap={1}>
          <Text strong>Links</Text>
          {links.map((l) => (
            <Link key={l.url} href={l.url}>
              {l.title}
            </Link>
          ))}
        </Stack>
      ) : null}
    </Stack>
  );
}
