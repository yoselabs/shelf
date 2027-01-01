import type { FeatureView } from "@shelf/ui-contract/review";
import { Button } from "@shelf/ui-kit/Button";
import { Diff } from "@shelf/ui-kit/Diff";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Panel } from "@shelf/ui-kit/Panel";
import { Stack } from "@shelf/ui-kit/Stack";
import { Text } from "@shelf/ui-kit/Text";
import { type ReactNode, useState } from "react";
import { Compose } from "./Compose";
import type { CodeRef } from "./changes";
import { type CodeFile, codeOf, type Draft } from "./model";

export interface CodeProps {
  view: FeatureView;
  code: CodeRef | null;
  canComment: boolean;
  onKeep: (d: Omit<Draft, "id">) => void;
  onClose: () => void;
}

function Part({
  file,
  part,
  canComment,
  onKeep,
}: {
  file: CodeFile;
  part: CodeFile["parts"][number];
  canComment: boolean;
  onKeep: CodeProps["onKeep"];
}) {
  const [writing, setWriting] = useState(false);
  const where = `${file.path}${part.at > 0 ? `:${part.at}` : ""}`;
  let below: ReactNode = null;
  if (writing) {
    below = (
      <Compose
        label="What should be different?"
        keep="Keep this comment"
        onKeep={(text) => {
          onKeep({ about: where, ref: where, layer: 4, text });
          setWriting(false);
        }}
        onCancel={() => setWriting(false)}
      />
    );
  } else if (canComment) {
    below = (
      <div>
        <Button small onClick={() => setWriting(true)}>
          Comment on this part
        </Button>
      </div>
    );
  }
  return (
    <Stack gap={2}>
      <Diff label={`${file.path}, ${part.header}`} lines={part.lines} />
      {below}
    </Stack>
  );
}

export function Code({ view, code, canComment, onKeep, onClose }: CodeProps) {
  const files = code ? codeOf(view, code) : [];
  return (
    <Panel
      open={code !== null}
      title={code?.title ?? ""}
      note={`${files.length} ${files.length === 1 ? "file" : "files"}`}
      onClose={onClose}
    >
      <Items label="Files changed">
        {files.map((f) => (
          <Item key={f.id} title={f.path} line={f.line} aside={f.subtask} open={f.open}>
            {f.parts.length === 0 ? <Text tone="muted">The lines of this file were not sent.</Text> : null}
            {f.parts.map((p) => (
              <Part key={p.id} file={f} part={p} canComment={canComment} onKeep={onKeep} />
            ))}
          </Item>
        ))}
      </Items>
    </Panel>
  );
}
