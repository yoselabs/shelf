import type { HoldQuestion } from "@shelf/ui-contract";
import { Button } from "@shelf/ui-kit/Button";
import { RadioList } from "@shelf/ui-kit/RadioList";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Code, Text } from "@shelf/ui-kit/Text";
import { TextAnswer } from "@shelf/ui-kit/TextAnswer";
import { type ReactNode, useState } from "react";
import { Receipt, type ReceiptState } from "./Receipt";

const MARKED = /(`[^`]+`|\*\*[^*]+\*\*)/;

function piece(part: string, key: number): ReactNode {
  if (part.startsWith("`") && part.length > 2) {
    return <Code key={key}>{part.slice(1, -1)}</Code>;
  }
  if (part.startsWith("**") && part.length > 4) {
    return (
      <Text key={key} as="strong" strong>
        {part.slice(2, -2)}
      </Text>
    );
  }
  return part;
}

export function Prose({ text }: { text: string }): ReactNode {
  let at = 0;
  return text.split(MARKED).map((part) => {
    const key = at;
    at += part.length;
    return piece(part, key);
  });
}

function Before({ asked, context }: { asked: string | undefined; context: string | undefined }) {
  return (
    <>
      {asked ? <Text tone="muted">{asked}</Text> : null}
      {context ? (
        <Text tone="muted" dir="auto">
          Before asking, the agent said: {context}
        </Text>
      ) : null}
    </>
  );
}

export interface QuestionProps {
  q: HoldQuestion;
  receipt?: ReceiptState | undefined;
  freeText?: boolean | undefined;
  asked?: string | undefined;
  onSend: (answer: string) => void;
}

const UNSAID = "The agent did not say what each answer leads to. Open the run below to read what it did before asking.";

export function Question({ q, receipt, freeText = false, asked, onSend }: QuestionProps) {
  const [picked, setPicked] = useState<string | null>(null);
  if (q.answer !== undefined) {
    return (
      <Text tone="muted" dir="auto">
        You answered: {q.answer}
      </Text>
    );
  }
  const options = [...new Set(q.options)];
  const busy = receipt?.state === "sending" || receipt?.state === "sent";
  const unsaid = options.some((o) => !q.effects?.[o]);
  return (
    <Stack gap={3}>
      <Before asked={asked} context={q.context} />
      {options.length > 0 ? (
        <RadioList
          label={`Answers for ${q.run}`}
          value={picked}
          disabled={busy}
          onChange={setPicked}
          options={options.map((o) => ({ id: o, label: <Prose text={o} />, about: q.effects?.[o] }))}
        />
      ) : null}
      {unsaid && options.length > 0 ? (
        <Text size="caption" tone="muted">
          {UNSAID}
        </Text>
      ) : null}
      <Inline gap={3}>
        {options.length > 0 ? (
          <Button kind="primary" disabled={picked === null} pending={busy} onClick={() => (picked === null ? undefined : onSend(picked))}>
            Send answer
          </Button>
        ) : null}
        {(q.freeText ?? freeText) || options.length === 0 ? (
          <TextAnswer
            label={`Your own answer for ${q.run}`}
            placeholder="Write your own answer"
            send="Send"
            pending={busy}
            onSend={onSend}
          />
        ) : null}
        <Receipt receipt={receipt} what="your answer" />
      </Inline>
    </Stack>
  );
}
