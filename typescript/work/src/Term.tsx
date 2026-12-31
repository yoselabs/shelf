import { Hint } from "@shelf/ui-kit/Hint";
import type { ReactNode } from "react";
import { TERMS, type TermWord } from "./words";

export function Term({ word, children }: { word: TermWord; children?: ReactNode }) {
  return <Hint about={TERMS[word]}>{children ?? word}</Hint>;
}
