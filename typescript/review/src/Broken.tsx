import type { FeatureView } from "@shelf/ui-contract/review";
import { Button } from "@shelf/ui-kit/Button";
import { Details } from "@shelf/ui-kit/Details";
import { Page, Stack } from "@shelf/ui-kit/Stack";
import { Status } from "@shelf/ui-kit/Status";
import { Headline, Text } from "@shelf/ui-kit/Text";

export function Broken({ view, onBack }: { view: FeatureView; onBack?: (() => void) | undefined }) {
  return (
    <Page>
      <Stack gap={2}>
        {onBack ? (
          <div>
            <Button kind="quiet" small onClick={onBack}>
              All features
            </Button>
          </div>
        ) : null}
        <Text tone="muted">Feature: {view.title || view.id}</Text>
        <Headline>The factory cannot read this feature.</Headline>
        <div>
          <Status tone="bad">Broken</Status>
        </div>
        {view.broken ? (
          <Details summary="Why">
            <Text>{view.broken}</Text>
          </Details>
        ) : null}
      </Stack>
    </Page>
  );
}
