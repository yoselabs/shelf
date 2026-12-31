import { Button } from "@shelf/ui-kit/Button";
import { Inline, Stack } from "@shelf/ui-kit/Stack";
import { TextArea } from "@shelf/ui-kit/TextArea";
import { useState } from "react";

export interface ComposeProps {
  label: string;
  keep: string;
  onKeep: (text: string) => void;
  onCancel: () => void;
}

export function Compose({ label, keep, onKeep, onCancel }: ComposeProps) {
  const [text, setText] = useState("");
  return (
    <Stack gap={2}>
      <TextArea label={label} value={text} onChange={setText} />
      <Inline gap={2}>
        <Button kind="primary" disabled={text.trim() === ""} onClick={() => onKeep(text.trim())}>
          {keep}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </Inline>
    </Stack>
  );
}
