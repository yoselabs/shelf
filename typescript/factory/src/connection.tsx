import { useEffect, useState } from "react";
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

export function Unreachable({ conn }: { conn: Conn }) {
  return (
    <main className="unreachable" role="alert">
      <h1>{conn === "loading" ? "Connecting to the factory…" : "The factory cannot be reached"}</h1>
      {conn === "down" && (
        <p>
          Nothing is shown because nothing real can be. Start the factory with its run command and reload. To look at invented sample data
          instead, add ?demo to the address.
        </p>
      )}
    </main>
  );
}

export function SampleBanner() {
  return (
    <div className="sample-banner" role="status">
      Sample data: invented, nothing here is real.
    </div>
  );
}
