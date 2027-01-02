import { Details } from "@shelf/ui-kit/Details";
import { LinkButton } from "@shelf/ui-kit/Link";
import { Grid, Inline, Stack } from "@shelf/ui-kit/Stack";
import { Swap } from "@shelf/ui-kit/Swap";
import { Text } from "@shelf/ui-kit/Text";
import type { PreviewSaid } from "./preview";

export function PreviewView({ said }: { said: PreviewSaid }) {
  return (
    <Stack gap={2}>
      {said.note ? <Text tone={said.note.tone ?? "muted"}>{said.note.said}</Text> : null}
      {said.why ? (
        <Details summary="Why">
          <Text>{said.why}</Text>
        </Details>
      ) : null}
      {said.links.length > 0 ? (
        <Inline gap={2}>
          {said.links.map((l, i) => (
            <LinkButton key={l.url} href={l.url} kind={i === 0 ? "primary" : "secondary"}>
              {l.label}
            </LinkButton>
          ))}
        </Inline>
      ) : null}
      {said.pairs.length > 0 ? (
        <Grid gap={2} min="240px">
          {said.pairs.map((x) => (
            <Swap key={`${x.label}:${x.after}`} label={x.label} before={x.before} after={x.after} />
          ))}
        </Grid>
      ) : null}
    </Stack>
  );
}
