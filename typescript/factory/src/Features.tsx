import { cardOf, type FeatureCard } from "@shelf/ui-contract/feature";
import { must } from "@shelf/ui-contract/must";
import type { FeatureView } from "@shelf/ui-contract/review";
import { type FeatureBoard, featureBoard } from "@shelf/ui-feature";
import "@shelf/ui-feature/src/feature.css";
import { featureCards } from "@shelf/ui-feature/fixture";
import { type ReviewIntent, review } from "@shelf/ui-review";
import "@shelf/ui-review/src/review.css";
import { reviewFixture } from "@shelf/ui-review/fixture";
import { useEffect, useRef, useState } from "react";
import { fetchFeature, fetchFeatures, sendFeatureIntent } from "./live";
import { type FeatureSource, featureSource } from "./source";

export interface Features {
  /** "sample" only with ?demo; "down" when the server does not serve features, so nothing invented is shown. */
  source: FeatureSource;
  live: boolean;
  cards: FeatureCard[];
}

export function useFeatures(demo: boolean): Features {
  const [f, setF] = useState<Features>(
    demo ? { source: featureSource(true, "pending"), live: false, cards: featureCards } : { source: "loading", live: false, cards: [] },
  );
  useEffect(() => {
    if (demo) {
      return;
    }
    void fetchFeatures().then((list) => {
      setF({ source: featureSource(false, list ? "ok" : "failed"), live: list !== null, cards: (list ?? []).map(cardOf) });
    });
  }, [demo]);
  return f;
}

/** What to show where a feature view would be, when there is no real one. */
function FeaturesNotice({ source }: { source: Features["source"] }) {
  return (
    <p className="unreachable" role="alert">
      {source === "loading" ? "Loading features…" : "The factory did not serve any features, so there is nothing real to show."}
    </p>
  );
}

export function FeatureBoardView({ features, onOpen }: { features: Features; onOpen: (id: string) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const cube = useRef<FeatureBoard | null>(null);
  useEffect(() => {
    cube.current = featureBoard(must(el.current), { cards: features.cards, onSelect: (c) => onOpen(c.id) });
  }, [features, onOpen]);
  return features.source === "live" || features.source === "sample" ? <div ref={el} /> : <FeaturesNotice source={features.source} />;
}

type Notify = (text: string) => void;
type Review = NonNullable<FeatureView["review"]>;

function withReview(v: FeatureView, f: (r: Review) => Review): FeatureView {
  return { ...v, review: f(v.review ?? { comments: [], waivers: [] }) };
}

/** Comments live on the page until he sends them back; waivers and looks are sent at once. */
function applyIntent(v: FeatureView, i: ReviewIntent, now: number): FeatureView {
  if (i.kind === "comment") {
    const c = { id: `c${now}`, anchor: { layer: i.layer, ref: i.ref }, type: i.type, text: i.text, at: now };
    return withReview(v, (r) => ({ ...r, comments: [...r.comments, c] }));
  }
  if (i.kind === "waive" || i.kind === "look") {
    const kind = i.kind === "look" ? ("looked" as const) : ("waived" as const);
    return withReview(v, (r) => ({ ...r, waivers: [...r.waivers, { point: i.point, text: i.text, at: now, kind }] }));
  }
  return v;
}

function serverBody(v: FeatureView, i: ReviewIntent): Record<string, unknown> | undefined {
  if (i.kind === "accept") {
    return { kind: "approve", feature: v.id };
  }
  if (i.kind === "waive" || i.kind === "look") {
    return { kind: i.kind, feature: v.id, point: i.point, text: i.text };
  }
  return undefined;
}

function sendBack(v: FeatureView, live: boolean, notify: Notify): void {
  if (!live) {
    notify("Sent back. Sample data: nothing was sent.");
    return;
  }
  const sends = (v.review?.comments ?? []).map((c) => ({
    kind: "send_back",
    feature: v.id,
    group: c.anchor.ref,
    layer: c.anchor.layer,
    type: c.type,
    text: c.text,
  }));
  void Promise.all(sends.map(sendFeatureIntent)).then((r) =>
    notify(r.every((x) => x === "Sent.") ? "Sent back." : "Some comments were refused."),
  );
}

/** Sends what the server needs to know, and returns the view with his change applied. */
function handle(v: FeatureView, i: ReviewIntent, live: boolean, notify: Notify): FeatureView {
  if (i.kind === "send_back") {
    sendBack(v, live, notify);
    return v;
  }
  const body = serverBody(v, i);
  if (body && live) {
    void sendFeatureIntent(body).then(notify);
  } else if (body) {
    notify(i.kind === "accept" ? "Accepted. Sample data: nothing was sent, and nothing is merged." : "Recorded on the sample.");
  }
  return applyIntent(v, i, Date.now() / 1000);
}

export function ReviewView({ id, source, notify }: { id: string | undefined; source: Features["source"]; notify: Notify }) {
  const live = source === "live";
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let view: FeatureView | undefined;
    let cube: ReturnType<typeof review> | undefined;
    const mount = (v: FeatureView) => {
      view = v;
      cube = review(must(el.current), {
        view: v,
        artifactUrl: (p) => (live ? `api/features/${v.id}/evidence/${v.tip}/${p}` : p),
        onIntent: (i) => {
          view = handle(view ?? v, i, live, notify);
          cube?.update(view);
        },
      });
    };
    if (source === "sample") {
      mount(reviewFixture);
    } else if (live && id) {
      void fetchFeature(id).then((v) => (v ? mount(v) : notify("That feature could not be loaded.")));
    }
  }, [id, live, source, notify]);
  if (source !== "live" && source !== "sample") {
    return <FeaturesNotice source={source} />;
  }
  return id || source === "sample" ? (
    <div ref={el} className="review-scroll" />
  ) : (
    <p className="unreachable">Pick a feature on the Features tab.</p>
  );
}
