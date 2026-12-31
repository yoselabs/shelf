import { cardOf, type FeatureCard } from "@shelf/ui-contract/feature";
import { must } from "@shelf/ui-contract/must";
import type { FeatureView } from "@shelf/ui-contract/review";
import { type FeatureBoard, featureBoard } from "@shelf/ui-feature";
import "@shelf/ui-feature/src/feature.css";
import { featureCards } from "@shelf/ui-feature/sample";
import { type ReviewIntent, review } from "@shelf/ui-review";
import "@shelf/ui-review/src/review.css";
import { reviewFixture } from "@shelf/ui-review/sample";
import { useEffect, useRef, useState } from "react";
import { fetchFeature, fetchFeatures, sendFeatureIntent } from "./live";
import { type DataMode, type FeatureSource, featureSource } from "./source";

type Notify = (text: string) => void;
type Review = NonNullable<FeatureView["review"]>;

export interface Features {
  source: FeatureSource;
  cards: FeatureCard[];
}

export function useFeatures(mode: DataMode): Features {
  const [f, setF] = useState<Features>({
    source: featureSource(mode, "pending"),
    cards: mode === "demo" ? featureCards : [],
  });
  useEffect(() => {
    if (mode === "demo") {
      return;
    }
    fetchFeatures()
      .then((list) => setF({ source: featureSource(mode, "ok"), cards: list.map(cardOf) }))
      .catch(() => setF({ source: featureSource(mode, "failed"), cards: [] }));
  }, [mode]);
  return f;
}

function Notice({ source, text }: { source: FeatureSource; text?: string }) {
  const words = source === "loading" ? "Loading features…" : "The factory did not serve any features, so there is nothing real to show.";
  return (
    <p className="unreachable" role="alert">
      {text ?? words}
    </p>
  );
}

function FeatureBoardView({ features, onOpen }: { features: Features; onOpen: (id: string) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const cube = useRef<FeatureBoard | null>(null);
  useEffect(() => {
    if (el.current) {
      cube.current = featureBoard(el.current, { cards: features.cards, onSelect: (c) => onOpen(c.id) });
    }
  }, [features, onOpen]);
  return features.source === "live" || features.source === "sample" ? <div ref={el} /> : <Notice source={features.source} />;
}

function withReview(v: FeatureView, f: (r: Review) => Review): FeatureView {
  return { ...v, review: f(v.review ?? { comments: [], waivers: [] }) };
}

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

const SAMPLE_MERGE_HELP = [
  "The factory merges nothing into main. To merge this feature yourself:",
  "  git push origin refs/yose/feature/SAMPLE:refs/heads/yose/feature/SAMPLE",
  "  gh pr create --base main --head yose/feature/SAMPLE",
  "  then merge the pull request when you are satisfied",
];

function serverBody(v: FeatureView, i: ReviewIntent): Record<string, unknown> | undefined {
  if (i.kind === "accept") {
    return { kind: "approve", feature: v.id };
  }
  if (i.kind === "waive" || i.kind === "look") {
    return { kind: i.kind, feature: v.id, point: i.point, text: i.text };
  }
  return undefined;
}

export async function untilApproved(load: () => Promise<FeatureView>, wait: () => Promise<void>, tries = 8): Promise<FeatureView> {
  const latest = await load();
  if (latest.approved === true || tries <= 1) {
    return latest;
  }
  await wait();
  return untilApproved(load, wait, tries - 1);
}

const pause = () => new Promise<void>((resolve) => setTimeout(resolve, 1000));

function send(bodies: Record<string, unknown>[], notify: Notify, done: string, then?: () => void): void {
  Promise.all(bodies.map(sendFeatureIntent))
    .then(() => {
      notify(done);
      then?.();
    })
    .catch((e: Error) => notify(`Not sent: ${e.message}`));
}

function sendBack(v: FeatureView, source: FeatureSource, notify: Notify): void {
  if (source !== "live") {
    notify("Sent back. Sample data: nothing was sent.");
    return;
  }
  const comments = (v.review?.comments ?? []).map((c) => ({
    type: c.type,
    text: c.text,
    layer: String(c.anchor.layer),
    ref: c.anchor.ref,
  }));
  const bodies = [{ kind: "send_back", feature: v.id, comments }];
  send(bodies, notify, "Sent back.");
}

function sendLive(
  v: FeatureView,
  i: ReviewIntent,
  body: Record<string, unknown>,
  notify: Notify,
  reload: (v: FeatureView) => void,
): FeatureView {
  const again = () => {
    untilApproved(() => fetchFeature(v.id), pause)
      .then(reload)
      .catch(() => notify("Sent, but the page could not be refreshed. Open the feature again."));
  };
  send([body], notify, "Sent.", i.kind === "accept" ? again : undefined);
  return i.kind === "accept" ? v : applyIntent(v, i, Date.now() / 1000);
}

function onSample(v: FeatureView, i: ReviewIntent, body: Record<string, unknown> | undefined, notify: Notify): FeatureView {
  if (body) {
    notify(i.kind === "accept" ? "Accepted. Sample data: nothing was sent, and nothing is merged." : "Recorded on the sample.");
  }
  const next = applyIntent(v, i, Date.now() / 1000);
  return i.kind === "accept" ? { ...next, approved: true, merge_help: SAMPLE_MERGE_HELP } : next;
}

function handle(v: FeatureView, i: ReviewIntent, source: FeatureSource, notify: Notify, reload: (v: FeatureView) => void): FeatureView {
  if (i.kind === "send_back") {
    sendBack(v, source, notify);
    return v;
  }
  const body = serverBody(v, i);
  if (body && source === "live") {
    return sendLive(v, i, body, notify, reload);
  }
  return onSample(v, i, body, notify);
}

function mountReview(el: HTMLElement, v: FeatureView, source: FeatureSource, notify: Notify): void {
  let view = v;
  const cube = review(el, {
    view: v,
    artifactUrl: (p) => (source === "live" ? `api/features/${v.id}/evidence/${v.tip}/${p}` : p),
    onIntent: (i) => {
      view = handle(view, i, source, notify, (fresh) => {
        view = fresh;
        cube.update(view);
      });
      cube.update(view);
    },
  });
}

function ReviewView({ id, source, notify }: { id: string | undefined; source: FeatureSource; notify: Notify }) {
  const el = useRef<HTMLDivElement>(null);
  const say = useRef(notify);
  say.current = notify;
  useEffect(() => {
    const tell = (text: string) => say.current(text);
    if (source === "sample") {
      mountReview(must(el.current), reviewFixture, source, tell);
    } else if (source === "live" && id) {
      fetchFeature(id)
        .then((v) => mountReview(must(el.current), v, source, tell))
        .catch(() => tell("That feature could not be loaded."));
    }
  }, [id, source]);
  if (source !== "live" && source !== "sample") {
    return <Notice source={source} />;
  }
  return id || source === "sample" ? (
    <div ref={el} className="review-scroll" />
  ) : (
    <Notice source={source} text="Pick a feature on the Features tab." />
  );
}

export function FeaturesTab(props: { view: "features" | "review"; features: Features; goto: (view: string) => void; notify: Notify }) {
  const [id, setId] = useState<string | undefined>();
  if (props.view === "review") {
    return <ReviewView id={id} source={props.features.source} notify={props.notify} />;
  }
  const open = (picked: string) => {
    setId(picked);
    props.goto("review");
  };
  return <FeatureBoardView features={props.features} onOpen={open} />;
}
