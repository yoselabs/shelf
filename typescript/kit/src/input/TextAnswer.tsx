import { Field } from "@base-ui/react/field";
import { useState } from "react";
import { Button } from "./Button";
import "../kit.css";

export interface TextAnswerProps {
  label: string;
  placeholder: string;
  send: string;
  pending?: boolean;
  onSend: (text: string) => void;
}

export function TextAnswer({ label, placeholder, send, pending = false, onSend }: TextAnswerProps) {
  const [text, setText] = useState("");
  const ready = text.trim() !== "" && !pending;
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
        <Field.Control className="k-input" dir="auto" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} />
      </Field.Root>
      <Button type="submit" disabled={!ready}>
        {send}
      </Button>
    </form>
  );
}
