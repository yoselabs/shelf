import { createElement, useEffect, useState } from "react";
import { cards, costs, lanes, needRuns, questions, queue, slots } from "./fixture";
import { fetchSnapshot, type Snapshot, subscribe } from "./live";
import type { Conn } from "./source";

export type Data = Snapshot & { live: boolean };

const placeholder: Data = { live: false, cards, slots, queue, lanes, questions, needRuns, costs, tickets: {}, statuses: {} };

export function useSnapshot(): [Data, Conn] {
  const [data, setData] = useState<Data>(placeholder);
  const [conn, setConn] = useState<Conn>("loading");
  useEffect(() => {
    let stop = (): void => undefined;
    fetchSnapshot()
      .then((s) => {
        setConn("live");
        setData({ ...s, live: true });
        stop = subscribe((n) => setData({ ...n, live: true }));
      })
      .catch(() => setConn("down"));
    return () => stop();
  }, []);
  return [data, conn];
}

export function unreachable(conn: Conn): ReturnType<typeof createElement> {
  const text =
    "Nothing is shown because nothing real can be. Start the factory with its run command and reload. To look at invented sample data instead, add ?demo to the address.";
  return createElement(
    "main",
    { className: "unreachable", role: "alert" },
    createElement("h1", null, conn === "loading" ? "Connecting to the factory…" : "The factory cannot be reached"),
    conn === "down" ? createElement("p", null, text) : null,
  );
}

export const sampleBanner = (): ReturnType<typeof createElement> =>
  createElement("div", { className: "sample-banner", role: "status" }, "Sample data: invented, nothing here is real.");
