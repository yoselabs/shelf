/** Where the page's data comes from. Invented sample data is allowed only when asked for with ?demo; a failing server is never papered over. */
export type Conn = "loading" | "live" | "down";
export type FeatureSource = "loading" | "live" | "sample" | "down";

/** True when the app itself may be drawn: the server answered, or sample data was asked for. */
export const showApp = (demo: boolean, conn: Conn): boolean => demo || conn === "live";

export function featureSource(demo: boolean, fetched: "pending" | "failed" | "ok"): FeatureSource {
  if (demo) {
    return "sample";
  }
  if (fetched === "pending") {
    return "loading";
  }
  return fetched === "ok" ? "live" : "down";
}
