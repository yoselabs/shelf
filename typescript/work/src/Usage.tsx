import { fmtFresh, type RunLine } from "@shelf/ui-contract/briefing";
import { Text } from "@shelf/ui-kit/Text";
import { usageSaid } from "./words";

const TONE = { calm: "muted", warm: "warn", hot: "bad" } as const;

export function tokensOf(run: RunLine) {
  return usageSaid(run.freshTokens, run.baseline?.run.freshTokens?.p50, fmtFresh, "new tokens");
}

export function Usage({ run }: { run: RunLine }) {
  const said = tokensOf(run);
  return (
    <Text tone={TONE[said.heat]} strong={said.heat !== "calm"}>
      {said.text}
    </Text>
  );
}
