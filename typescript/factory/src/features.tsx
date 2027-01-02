import { cardOf, type FeatureCard } from "@shelf/ui-contract/feature";
import { swallow } from "@shelf/ui-contract/must";
import type { FeatureTask, FeatureView } from "@shelf/ui-contract/review";
import { Features as FeatureList } from "@shelf/ui-feature/Features";
import { featureCards } from "@shelf/ui-feature/sample";
import { Review, type ReviewAct } from "@shelf/ui-review/Review";
import { reviewFixture } from "@shelf/ui-review/sample";
import type { Sent } from "@shelf/ui-work/Receipt";
import { useEffect, useState } from "react";
import { fetchFeature, fetchFeatures, IntentRefused, sendFeatureIntent } from "./live";
import { type DataMode, type FeatureSource, featureSource } from "./source";

export interface Features {
  source: FeatureSource;
  cards: FeatureCard[];
  tasks?: Record<string, FeatureTask[]> | undefined;
}

const REFRESH_MS = 30_000;

export function useFeatures(mode: DataMode): Features {
  const [f, setF] = useState<Features>({
    source: featureSource(mode, "pending"),
    cards: mode === "demo" ? featureCards : [],
  });
  useEffect(() => {
    if (mode === "demo") {
      return;
    }
    const load = () =>
      fetchFeatures()
        .then((list) =>
          setF({ source: featureSource(mode, "ok"), cards: list.map(cardOf), tasks: Object.fromEntries(list.map((v) => [v.id, v.tasks])) }),
        )
        .catch(() => setF((was) => (was.cards.length > 0 ? was : { source: featureSource(mode, "failed"), cards: [] })));
    void load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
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

const LIST_STATE: Record<FeatureSource, "ready" | "loading" | "failed"> = {
  live: "ready",
  sample: "ready",
  loading: "loading",
  down: "failed",
};

const SAMPLE_MERGE_HELP = [
  "The factory merges nothing into main. To merge this feature yourself:",
  "  git push origin refs/yose/feature/SAMPLE:refs/heads/yose/feature/SAMPLE",
  "  gh pr create --base main --head yose/feature/SAMPLE",
  "  then merge the pull request when you are satisfied",
];
const ON_SAMPLE: Sent = { ok: true, note: "Sample data: nothing was sent." };

function decided(v: FeatureView, act: Extract<ReviewAct, { kind: "waive" | "look" }>, now: number): FeatureView {
  const status = act.kind === "look" ? ("proven" as const) : ("waived" as const);
  const had = v.evidence.items.some((i) => i.acceptance === act.point);
  const made = { id: `own:${act.point}`, acceptance: act.point, kind: "look" as const, status, commit: v.tip, summary: "", artifacts: [] };
  const items = had ? v.evidence.items.map((i) => (i.acceptance === act.point ? { ...i, status } : i)) : [...v.evidence.items, made];
  const was = v.review ?? { comments: [], waivers: [] };
  const kind = act.kind === "look" ? ("looked" as const) : ("waived" as const);
  return {
    ...v,
    evidence: { tip: v.tip, items },
    review: { ...was, waivers: [...was.waivers, { point: act.point, text: act.text, at: now, kind }] },
  };
}

function onSample(v: FeatureView, act: ReviewAct): FeatureView {
  if (act.kind === "accept") {
    return { ...v, approved: true, merge_help: SAMPLE_MERGE_HELP };
  }
  return act.kind === "send_back" ? v : decided(v, act, Date.now() / 1000);
}

function serverBody(v: FeatureView, act: ReviewAct): Record<string, unknown> {
  const head = { feature: v.id, tip: v.tip };
  if (act.kind === "accept") {
    return act.unshown.length > 0 ? { kind: "approve", ...head, unshown: act.unshown } : { kind: "approve", ...head };
  }
  if (act.kind === "send_back") {
    return { kind: "send_back", ...head, comments: act.comments };
  }
  return { kind: act.kind, ...head, point: act.point, text: act.text };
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

interface Shown {
  show: (v: FeatureView) => void;
  newer: (tip: string) => void;
}

async function refreshed(v: FeatureView, act: ReviewAct, to: Shown): Promise<Sent> {
  if (act.kind === "send_back") {
    return { ok: true, note: "" };
  }
  try {
    to.show(act.kind === "accept" ? await untilApproved(() => fetchFeature(v.id), pause) : await fetchFeature(v.id));
    return { ok: true, note: "" };
  } catch (error) {
    swallow(error);
    return { ok: true, note: "Sent, but the page could not be refreshed. Open the feature again." };
  }
}

async function onLive(v: FeatureView, act: ReviewAct, to: Shown): Promise<Sent> {
  try {
    await sendFeatureIntent(serverBody(v, act));
  } catch (error) {
    if (error instanceof IntentRefused && error.status === 409) {
      to.newer((await fetchFeature(v.id).catch(() => ({ tip: "newer" }))).tip);
      return { ok: false, note: "The feature changed. Nothing was applied." };
    }
    return { ok: false, note: error instanceof Error ? error.message : "The factory is not answering." };
  }
  return refreshed(v, act, to);
}

function useReview(id: string | undefined, source: FeatureSource) {
  const [view, setView] = useState<FeatureView | undefined>(source === "sample" ? reviewFixture : undefined);
  const [newest, setNewest] = useState<string | undefined>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setNewest(undefined);
    setFailed(false);
    if (source === "sample") {
      setView(reviewFixture);
    } else if (source === "live" && id) {
      fetchFeature(id)
        .then(setView)
        .catch(() => setFailed(true));
    }
  }, [id, source]);
  const load = () => {
    if (view) {
      fetchFeature(view.id)
        .then((fresh) => {
          setView(fresh);
          setNewest(undefined);
        })
        .catch(() => setFailed(true));
    }
  };
  return { view, newest, failed, load, to: { show: setView, newer: setNewest } };
}

function ReviewView({ id, source, onBack }: { id: string | undefined; source: FeatureSource; onBack: () => void }) {
  const r = useReview(id, source);
  const view = r.view;
  if (source !== "live" && source !== "sample") {
    return <Notice source={source} />;
  }
  if (!id && source !== "sample") {
    return <Notice source={source} text="Pick a feature on the Features tab." />;
  }
  if (r.failed) {
    return <Notice source={source} text="That feature could not be loaded." />;
  }
  if (!view) {
    return <Notice source="loading" />;
  }
  const act = (a: ReviewAct): Promise<Sent> => {
    if (source === "live") {
      return onLive(view, a, r.to);
    }
    r.to.show(onSample(view, a));
    return Promise.resolve(ON_SAMPLE);
  };
  return (
    <Review
      view={view}
      newestTip={r.newest}
      artifactUrl={(p) => (source === "live" ? `api/features/${view.id}/evidence/${view.tip}/${p}` : p)}
      onAct={act}
      onLoadNew={r.load}
      onBack={onBack}
    />
  );
}

export interface FeaturesTabProps {
  view: "features" | "review";
  features: Features;
  id: string | undefined;
  onOpen: (id: string) => void;
  onBack: () => void;
}

export function FeaturesTab(props: FeaturesTabProps) {
  if (props.view === "review") {
    return <ReviewView id={props.id} source={props.features.source} onBack={props.onBack} />;
  }
  const open = props.onOpen;
  return (
    <FeatureList
      cards={props.features.cards}
      tasks={props.features.tasks}
      state={LIST_STATE[props.features.source] ?? "failed"}
      onReview={open}
    />
  );
}
