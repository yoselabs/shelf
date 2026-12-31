import { Button } from "@shelf/ui-kit/Button";
import { Panel } from "@shelf/ui-kit/Panel";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { Text } from "@shelf/ui-kit/Text";
import { TextArea } from "@shelf/ui-kit/TextArea";
import { useState } from "react";
import { Receipt, type Sent, useReceipts } from "./Receipt";

export interface NewTaskProps {
  open: boolean;
  onClose: () => void;
  onSave: (text: string) => Promise<Sent>;
}

export function NewTask({ open, onClose, onSave }: NewTaskProps) {
  const [text, setText] = useState("");
  const { receipts, track } = useReceipts();
  const receipt = receipts.idea;
  const busy = receipt?.state === "sending";
  const save = () => {
    const kept = text.trim();
    const reply = onSave(kept).then((r) => {
      if (r.ok) {
        setText("");
      }
      return r;
    });
    track("idea", reply);
  };
  return (
    <Panel open={open} title="New task" note="Write what you want. It is saved first; nothing is built yet." onClose={onClose}>
      <Stack gap={3}>
        <TextArea
          label="What do you want?"
          placeholder="For example: flag runs that cost much more than usual"
          value={text}
          disabled={busy}
          onChange={setText}
        />
        <Inline gap={3}>
          <Button kind="primary" disabled={text.trim() === ""} pending={busy} onClick={save}>
            Save the idea
          </Button>
          <Receipt receipt={receipt} what="your idea" />
        </Inline>
        <Text size="caption" tone="muted">
          The factory shapes a saved idea into a plan when it has room. The plan and its price come back under Your turn before anything is
          built.
        </Text>
      </Stack>
    </Panel>
  );
}
