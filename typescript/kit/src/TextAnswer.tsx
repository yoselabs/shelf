import { Field } from "@base-ui/react/field";
import { useState } from "react";
import { Button } from "./Button";

export function TextAnswer({
  label,
  placeholder,
  send,
  onSend,
}: {
  label: string;
  placeholder: string;
  send: string;
  onSend: (text: string) => void;
}) {
  const [text, setText] = useState("");
  const ready = text.trim() !== "";
  return (
    <form
      className="k-answer"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) {
          onSend(text.trim());
          setText("");
        }
      }}
    >
      <Field.Root className="k-field">
        <Field.Label className="k-sr">{label}</Field.Label>
        <Field.Control className="k-input" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} />
      </Field.Root>
      <Button type="submit" disabled={!ready}>
        {send}
      </Button>
    </form>
  );
}
