import { type FeatureBoard, featureBoard } from "@shelf/ui-feature";
import "@shelf/ui-feature/src/feature.css";
import { featureCards } from "@shelf/ui-feature/fixture";
import { type ReviewIntent, review } from "@shelf/ui-review";
import "@shelf/ui-review/src/review.css";
import { must } from "@shelf/ui-contract/must";
import type { FeatureView } from "@shelf/ui-contract/review";
import { reviewFixture } from "@shelf/ui-review/fixture";
import { useEffect, useRef } from "react";

export function FeatureBoardView({ onOpen }: { onOpen: (id: string) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const cube = useRef<FeatureBoard | null>(null);
  useEffect(() => {
    cube.current = featureBoard(must(el.current), { cards: featureCards, onSelect: (c) => onOpen(c.id) });
  }, [onOpen]);
  return <div ref={el} />;
}

/** Applies his intents to the sample feature, so the demo behaves like the real page; nothing leaves the browser. */
function applyIntent(v: FeatureView, i: ReviewIntent, now: number): FeatureView {
  const cur = v.review ?? { comments: [], waivers: [] };
  if (i.kind === "comment") {
    const comments = [
      ...cur.comments,
      { id: `c${cur.comments.length + 1}`, anchor: { layer: i.layer, ref: i.ref }, type: i.type, text: i.text, at: now },
    ];
    return { ...v, review: { ...cur, comments } };
  }
  if (i.kind === "waive" || i.kind === "look") {
    const kind = i.kind === "look" ? ("looked" as const) : ("waived" as const);
    return { ...v, review: { ...cur, waivers: [...cur.waivers, { point: i.point, text: i.text, at: now, kind }] } };
  }
  return v;
}

export function ReviewView({ notify }: { notify: (t: string) => void }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let view: FeatureView = reviewFixture;
    const cube = review(must(el.current), {
      view,
      artifactUrl: (p) => p,
      onIntent: (i) => {
        if (i.kind === "accept" || i.kind === "send_back") {
          notify(`${i.kind === "accept" ? "Accepted" : "Sent back"}. Sample data: nothing was sent.`);
          return;
        }
        view = applyIntent(view, i, Date.now() / 1000);
        cube.update(view);
      },
    });
  }, [notify]);
  return <div ref={el} className="review-scroll" />;
}
