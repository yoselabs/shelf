export type DataMode = "demo" | "factory";
export type Conn = "loading" | "live" | "down";
export type FeatureSource = "loading" | "live" | "sample" | "down";
export type Fetched = "pending" | "failed" | "ok";

export const dataMode = (): DataMode => (new URLSearchParams(window.location.search).has("demo") ? "demo" : "factory");

export const showApp = (mode: DataMode, conn: Conn): boolean => mode === "demo" || conn === "live";

const FROM_FETCH: Record<Fetched, FeatureSource> = { pending: "loading", failed: "down", ok: "live" };

export const featureSource = (mode: DataMode, fetched: Fetched): FeatureSource => (mode === "demo" ? "sample" : FROM_FETCH[fetched]);
