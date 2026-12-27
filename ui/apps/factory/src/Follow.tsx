import { type EventLine, RunFollow } from "@shelf/ui-contract/follow";
import { status } from "@shelf/ui-status";
import "@shelf/ui-status/src/status.css";
import { transcript } from "@shelf/ui-transcript";
import "@shelf/ui-transcript/src/transcript.css";
import { must } from "@shelf/ui-contract/must";
import { useEffect, useRef, useState } from "react";

export function Follow() {
  const bar = useRef<HTMLDivElement>(null);
  const tr = useRef<HTMLDivElement>(null);
  const [info, setInfo] = useState("connecting…");

  useEffect(() => {
    const q = new URLSearchParams(location.search);
    const quietAfter = Number(q.get("quiet") ?? 60);
    const stuckAfter = Number(q.get("stuck") ?? 180);
    const run = new RunFollow(Date.now() / 1000);
    const tx = transcript(must(tr.current), { focus: true });
    const sb = status(must(bar.current), run.status, { quietAfter, stuckAfter });
    let offset = 0;
    let stop = false;

    async function pull(): Promise<void> {
      const r = await fetch(`events?offset=${offset}`);
      const j = (await r.json()) as { offset: number; lines: EventLine[]; name: string };
      offset = j.offset;
      setInfo(`${j.name} · ${offset} bytes read`);
      for (const e of j.lines.flatMap((l) => run.push(l))) {
        tx.push(e);
      }
      if (j.lines.length > 0) {
        sb.update(run.status);
      }
    }

    async function poll(): Promise<void> {
      try {
        await pull();
      } catch {
        setInfo("the follow command is not answering");
      }
      if (!stop) {
        setTimeout(poll, 700);
      }
    }
    void poll();
    const tick = setInterval(() => sb.tick(Date.now() / 1000), 1000);
    return () => {
      stop = true;
      clearInterval(tick);
      tx.clear();
    };
  }, []);

  return (
    <>
      <header>
        Yose factory · following a run <span className="mut">{info}</span>
      </header>
      <section className="box single follow">
        <div ref={bar} />
        <div ref={tr} />
      </section>
    </>
  );
}
