import type { FeatureView } from "@shelf/ui-contract/review";

export interface PreviewSaid {
  note: { said: string; tone: "warn" | "bad" | undefined } | undefined;
  why: string | undefined;
  links: { label: string; url: string }[];
  pairs: { label: string; before: string | undefined; after: string }[];
}

const isAddress = (path: string): boolean => path.startsWith("api/") || path.startsWith("/api/");

function noteOf(view: FeatureView): PreviewSaid["note"] {
  const p = view.preview;
  if (p?.state === "building") {
    return { said: "Preview is building.", tone: undefined };
  }
  if (p?.state === "failed") {
    return { said: "Preview failed.", tone: "bad" };
  }
  return p?.tip && p.tip !== view.tip ? { said: "This preview is older than the feature.", tone: "warn" } : undefined;
}

export function previewSaid(view: FeatureView, artifactUrl: (path: string) => string): PreviewSaid | undefined {
  const p = view.preview;
  if (!p) {
    return undefined;
  }
  const at = (path: string): string => (isAddress(path) ? path : artifactUrl(path));
  return {
    note: noteOf(view),
    why: p.state === "failed" && p.text ? p.text : undefined,
    links: (p.links ?? []).filter((l) => l.url.startsWith("https://")).map((l) => ({ label: l.label || "Open preview", url: l.url })),
    pairs: (p.pictures ?? [])
      .filter((x) => Boolean(x.after))
      .map((x) => ({ label: x.label, before: x.before ? at(x.before) : undefined, after: at(x.after) })),
  };
}
