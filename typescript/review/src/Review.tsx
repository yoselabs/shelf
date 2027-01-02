import type { FeatureView } from "@shelf/ui-contract/review";
import { Banner } from "@shelf/ui-kit/Banner";
import { Button } from "@shelf/ui-kit/Button";
import { Confirm } from "@shelf/ui-kit/Confirm";
import { Details } from "@shelf/ui-kit/Details";
import { CodeBlock } from "@shelf/ui-kit/Diff";
import { Fields } from "@shelf/ui-kit/Facts";
import { Item, Items } from "@shelf/ui-kit/Item";
import { Link } from "@shelf/ui-kit/Link";
import { Picture } from "@shelf/ui-kit/Picture";
import { Section } from "@shelf/ui-kit/Section";
import { Grid, Inline, Page, Split, Stack } from "@shelf/ui-kit/Stack";
import { Headline, Text } from "@shelf/ui-kit/Text";
import { Receipt, type ReceiptState, type Reply, useReceipts } from "@shelf/ui-work/Receipt";
import { when } from "@shelf/ui-work/words";
import { useState } from "react";
import { Broken } from "./Broken";
import { Code } from "./Code";
import { Compose } from "./Compose";
import type { CodeRef, PathRow } from "./changes";
import { LandingView } from "./Landing";
import { type LandingSaid, landingSaid, mergeConfirm } from "./landing";
import {
  acceptConfirm,
  type CaseSaid,
  type ChangeRow,
  type Draft,
  type EyeRow,
  type GapRow,
  type PromiseRow,
  type ReviewSaid,
  type RiskRow,
  reviewSaid,
  SEND_BACK_SAID,
  type Shot,
  sendBackBody,
  WITHDRAW_SAID,
} from "./model";
import { PreviewView } from "./Preview";
import { previewSaid } from "./preview";

export type ReviewAct =
  | { kind: "accept"; unshown: string[]; confirm: string }
  | { kind: "withdraw"; text: string }
  | { kind: "merge"; tip: string; confirm: string }
  | { kind: "retry_landing" }
  | { kind: "send_back"; comments: ReturnType<typeof sendBackBody> }
  | { kind: "waive" | "look"; point: string; text: string };

export interface ReviewProps {
  view: FeatureView;
  newestTip?: string | undefined;
  artifactUrl: (path: string) => string;
  onAct: (act: ReviewAct) => Reply;
  onLoadNew?: (() => void) | undefined;
  onBack?: (() => void) | undefined;
  confirmHoldMs?: number | undefined;
}

interface Shared {
  p: ReviewProps;
  said: ReviewSaid;
  landing: LandingSaid | undefined;
  receipts: Record<string, ReceiptState>;
  track: (key: string, reply: Reply) => void;
  keep: (d: Omit<Draft, "id">) => void;
  read: (code: CodeRef) => void;
}

type Writing = "comment" | "waive" | "looked" | null;

function Shots({ shots, s, label }: { shots: Shot[]; s: Shared; label: string }) {
  return (
    <Stack gap={2}>
      {shots.map((shot) => (
        <Picture
          key={shot.path}
          src={s.p.artifactUrl(shot.path)}
          kind={shot.kind}
          caption={[label, shot.caption].filter(Boolean).join(": ")}
        />
      ))}
    </Stack>
  );
}

function CaseShots({ c, s }: { c: CaseSaid; s: Shared }) {
  if (c.before.length === 0) {
    return (
      <Stack gap={1}>
        <Shots shots={c.after} s={s} label="After" />
        <Text tone="muted" size="caption">
          No picture from before the change was sent, so this may be new.
        </Text>
      </Stack>
    );
  }
  return (
    <Grid min="280px">
      <Shots shots={c.before} s={s} label="Before" />
      <Shots shots={c.after} s={s} label="After" />
    </Grid>
  );
}

function Proof({ row, s }: { row: PromiseRow; s: Shared }) {
  const [first, ...rest] = row.proof.cases;
  return (
    <>
      {first ? <CaseShots c={first} s={s} /> : null}
      {rest.map((c) => (
        <Details key={c.id} summary={`${c.title}: ${c.before.length > 0 ? "before and after" : "after only"}`}>
          <CaseShots c={c} s={s} />
        </Details>
      ))}
      {row.proof.outputs.map((o) => (
        <CodeBlock key={o.id} label={o.label} text={o.text} />
      ))}
      {row.proof.odd.map((o) => (
        <Text key={o} tone="muted">
          {o}: this file cannot be shown here.
        </Text>
      ))}
    </>
  );
}

const WRITE: Record<Exclude<Writing, null>, { label: string; keep: string }> = {
  comment: { label: "What should be different?", keep: "Keep this comment" },
  waive: { label: "Why is this fine without proof?", keep: "Continue" },
  looked: { label: "What did you look at?", keep: "It is right" },
};

function Acts({
  id,
  acts,
  about,
  ref,
  layer,
  code,
  s,
}: {
  id: string;
  acts: ("looked" | "waive")[];
  about: string;
  ref: string;
  layer: 1 | 3;
  code: CodeRef | null;
  s: Shared;
}) {
  const [writing, setWriting] = useState<Writing>(null);
  const [waiving, setWaiving] = useState<string | null>(null);
  const point = id.slice(2);
  const done = (text: string) => {
    if (writing === "comment") {
      s.keep({ about, ref, layer, text });
    } else if (writing === "looked") {
      s.track(id, s.p.onAct({ kind: "look", point, text }));
    } else {
      setWaiving(text);
    }
    setWriting(null);
  };
  if (writing) {
    return <Compose {...WRITE[writing]} onKeep={done} onCancel={() => setWriting(null)} />;
  }
  return (
    <Inline gap={2}>
      {s.said.can.decide && acts.includes("looked") ? <Button onClick={() => setWriting("looked")}>It is right…</Button> : null}
      {s.said.can.decide && acts.includes("waive") ? <Button onClick={() => setWriting("waive")}>Accept it without proof…</Button> : null}
      {s.said.can.comment ? <Button onClick={() => setWriting("comment")}>Comment</Button> : null}
      {code ? <Button onClick={() => s.read(code)}>Read the code</Button> : null}
      <Receipt receipt={s.receipts[id]} what="your decision" />
      <Confirm
        open={waiving !== null}
        title="Accept this promise without proof?"
        confirm="Accept without proof"
        onConfirm={() => s.track(id, s.p.onAct({ kind: "waive", point, text: waiving ?? "" }))}
        onClose={() => setWaiving(null)}
      >
        The feature can then be accepted although this is not proven. It counts for this version only, and cannot be taken back on this
        page.
      </Confirm>
    </Inline>
  );
}

function PromiseItem({ row, s, open }: { row: PromiseRow; s: Shared; open?: boolean }) {
  const facts = [
    { id: "id", label: "Promise", value: row.point },
    ...(row.builtBy.length > 0 ? [{ id: "by", label: "Built by", value: row.builtBy.join(", ") }] : []),
  ];
  return (
    <Item
      title={<Text lines={2}>{row.title}</Text>}
      line={row.line}
      tone={row.tone}
      open={open}
      strip={
        row.thumb ? <Picture small src={s.p.artifactUrl(row.thumb.path)} kind={row.thumb.kind} caption={row.thumb.caption} /> : undefined
      }
    >
      {row.exact ? (
        <Stack gap={1}>
          <Text tone="muted">Exact wording that was checked</Text>
          <Text dir="auto">{row.exact}</Text>
        </Stack>
      ) : null}
      {row.decided.length > 0 ? (
        <Stack gap={1}>
          <Text tone="muted">Decisions it depends on</Text>
          {row.decided.map((d) => (
            <Text key={d.id} dir="auto">
              {d.id}: {d.text}
            </Text>
          ))}
        </Stack>
      ) : null}
      {row.extra.map((e) => (
        <Text key={e} tone="muted">
          {e}
        </Text>
      ))}
      <Proof row={row} s={s} />
      <Fields items={facts} />
      <Acts id={row.id} acts={row.acts} about={row.title} ref={row.point} layer={1} code={row.code} s={s} />
    </Item>
  );
}

const LEVEL_SAID = { high: "Serious risk", medium: "Risk", low: "Small risk" };

function RiskItem({ row, s }: { row: RiskRow; s: Shared }) {
  const facts = [{ id: "by", label: "Said by", value: row.by }, ...(row.where ? [{ id: "where", label: "Where", value: row.where }] : [])];
  return (
    <Item title={row.title} line={row.line} tone={row.tone} aside={LEVEL_SAID[row.level]}>
      <Fields items={facts} />
      <Acts id={row.id} acts={[]} about={row.title} ref={row.ref} layer={3} code={row.code} s={s} />
    </Item>
  );
}

function GapItem({ row }: { row: GapRow }) {
  return (
    <Item title={row.title} line={row.line} tone={row.tone}>
      <Text>{row.files.join(", ")}</Text>
      <Text tone="muted">The counts and the lines shown do not match. Compare these files on GitHub before you merge.</Text>
    </Item>
  );
}

function Eye({ row, s, open }: { row: EyeRow; s: Shared; open: boolean }) {
  if (row.is === "promise") {
    return <PromiseItem row={row} s={s} open={open} />;
  }
  return row.is === "risk" ? <RiskItem row={row} s={s} /> : <GapItem row={row} />;
}

function ChangeItem({ row, s }: { row: ChangeRow; s: Shared }) {
  const code = row.code;
  if (row.facts.length === 0) {
    return <Item title={row.title} line={row.line} />;
  }
  return (
    <Item title={row.title} line={row.line} aside={row.aside}>
      {row.more.map((m) => (
        <Text key={m}>{m}</Text>
      ))}
      {row.proves.length > 0 ? (
        <Stack gap={1}>
          <Text tone="muted">Promises it proves</Text>
          {row.proves.map((t) => (
            <Text key={t} lines={2} dir="auto">
              {t}
            </Text>
          ))}
        </Stack>
      ) : null}
      <Fields items={row.facts} />
      {code ? (
        <div>
          <Button onClick={() => s.read(code)}>Read the code</Button>
        </div>
      ) : null}
    </Item>
  );
}

function PathItems({ label, rows, s }: { label: string; rows: PathRow[]; s: Shared }) {
  return (
    <Items label={label}>
      {rows.map((r) => (
        <Item key={r.id} title={r.path} line={r.line} aside={r.aside}>
          <div>
            <Button onClick={() => s.read(r.code)}>Read this file</Button>
          </div>
        </Item>
      ))}
    </Items>
  );
}

function Changes({ s }: { s: Shared }) {
  const said = s.said;
  return (
    <>
      <Section
        title="What changed"
        count={said.changes.length}
        note={said.changesNote || "One row per subtask, in the order they were merged"}
      >
        {said.changes.length === 0 ? <Text tone="muted">Nothing was merged into this feature yet.</Text> : null}
        <Items label="What changed">
          {said.changes.map((r) => (
            <ChangeItem key={r.id} row={r} s={s} />
          ))}
        </Items>
        {said.otherChanges ? <Text tone="muted">{said.otherChanges}</Text> : null}
        {said.silence ? <Text tone="muted">{said.silence}</Text> : null}
        <Reviewer said={said.reviewer} />
      </Section>
      {said.look.length > 0 ? (
        <Section title="Where to look first" count={said.look.length} note="Picked by overlap and size. No reviewer chose these.">
          <PathItems label="Where to look first" rows={said.look} s={s} />
        </Section>
      ) : null}
    </>
  );
}

function AllCode({ s }: { s: Shared }) {
  const said = s.said;
  return (
    <>
      {said.files.length > 0 ? (
        <Section
          title="The code"
          count={said.files.length}
          note="Every file the subtasks changed. Open one to read it here and comment on a part."
        >
          <Details summary={`Show all ${said.files.length} files`}>
            <PathItems label="The code" rows={said.files} s={s} />
          </Details>
        </Section>
      ) : null}
    </>
  );
}

function Drafts({ drafts, s, remove }: { drafts: Draft[]; s: Shared; remove: (id: string) => void }) {
  const [asking, setAsking] = useState(false);
  const asks = s.said.sendBackAsks;
  if (drafts.length === 0 || !asks) {
    return null;
  }
  const n = drafts.length;
  return (
    <Stack gap={2}>
      <Text strong>Changes you are asking for, not sent yet</Text>
      <Items label="Comments not sent">
        {drafts.map((d) => (
          <Item key={d.id} title={d.text} line={`About: ${d.about}`}>
            <div>
              <Button small onClick={() => remove(d.id)}>
                Remove
              </Button>
            </div>
          </Item>
        ))}
      </Items>
      <Inline gap={2}>
        <Button kind="primary" disabled={!s.said.can.sendBack} onClick={() => setAsking(true)}>
          Send back with {n} {n === 1 ? "comment" : "comments"}…
        </Button>
        <Receipt receipt={s.receipts.send_back} what={`${n} ${n === 1 ? "comment" : "comments"}`} />
      </Inline>
      <Text tone="muted">{asks.body}</Text>
      <Confirm
        open={asking}
        title={asks.title}
        confirm="Send it back"
        onConfirm={() => s.track("send_back", s.p.onAct({ kind: "send_back", comments: sendBackBody(drafts) }))}
        onClose={() => setAsking(false)}
      >
        {asks.body}
      </Confirm>
    </Stack>
  );
}

function SendBack({ s, onDone }: { s: Shared; onDone: () => void }) {
  return (
    <Stack gap={1}>
      <Compose
        label="What should change?"
        keep="Add to the list"
        onKeep={(text) => {
          s.keep({ about: "The whole feature", ref: "", layer: 1, text });
          onDone();
        }}
        onCancel={onDone}
      />
      <Text tone="muted">{SEND_BACK_SAID}</Text>
    </Stack>
  );
}

function Outcome({ s }: { s: Shared }) {
  if (s.landing) {
    return (
      <LandingView
        said={s.landing}
        receipts={s.receipts}
        holdMs={s.p.confirmHoldMs ?? HOLD_MS}
        onMerge={(tip) => s.track("merge", s.p.onAct({ kind: "merge", tip, confirm: mergeConfirm(s.p.view) }))}
        onRetry={() => s.track("retry_landing", s.p.onAct({ kind: "retry_landing" }))}
      />
    );
  }
  if (s.said.published) {
    return (
      <Stack gap={1}>
        <Text tone={s.said.published.tone}>{s.said.published.said}</Text>
        {s.said.published.url ? <Link href={s.said.published.url}>Open the pull request</Link> : null}
      </Stack>
    );
  }
  if (s.said.stand === "accepted" && s.said.mergeCommands.length > 0) {
    return (
      <Stack gap={1}>
        <CodeBlock label="Commands to merge" text={s.said.mergeCommands.join("\n")} />
        <Text tone="muted">Run these on the computer that has the factory's repository.</Text>
      </Stack>
    );
  }
  return s.receipts.accept ? <Receipt receipt={s.receipts.accept} what="your acceptance" /> : null;
}

function Withdraw({ s }: { s: Shared }) {
  const [writing, setWriting] = useState(false);
  if (!s.said.can.withdraw) {
    return null;
  }
  if (!writing) {
    return (
      <Inline gap={2}>
        <Button onClick={() => setWriting(true)}>Withdraw acceptance…</Button>
        <Receipt receipt={s.receipts.withdraw} what="your withdrawal" />
      </Inline>
    );
  }
  return (
    <Stack gap={1}>
      <Compose
        label="Why are you withdrawing your acceptance?"
        keep="Withdraw acceptance"
        onKeep={(text) => {
          s.track("withdraw", s.p.onAct({ kind: "withdraw", text }));
          setWriting(false);
        }}
        onCancel={() => setWriting(false)}
      />
      <Text tone="muted">{WITHDRAW_SAID}</Text>
    </Stack>
  );
}

const HOLD_MS = 900;
const LANDS = ["accepted", "merged"];
const BACK_LABEL: Record<string, string> = { true: "Add another change…", false: "Send back for changes…" };

function AcceptAsk({ s, open, onConfirm, onClose }: { s: Shared; open: boolean; onConfirm: () => void; onClose: () => void }) {
  const asks = s.said.acceptAsks;
  return (
    <Confirm
      open={open}
      title={asks.title}
      confirm={asks.confirm ?? "Accept"}
      danger={false}
      holdMs={s.p.confirmHoldMs ?? HOLD_MS}
      onConfirm={onConfirm}
      onClose={onClose}
    >
      {asks.body}
    </Confirm>
  );
}

function Decision({ s }: { s: Shared }) {
  const [asking, setAsking] = useState(false);
  const [writing, setWriting] = useState(false);
  const accept = () => s.track("accept", s.p.onAct({ kind: "accept", unshown: s.said.unshown, confirm: acceptConfirm(s.p.view) }));
  const can = s.said.can;
  return (
    <>
      {can.accept ? null : <Outcome s={s} />}
      <Withdraw s={s} />
      <Inline gap={2}>
        {can.accept ? (
          <>
            <Button kind="primary" onClick={() => setAsking(true)}>
              Accept the feature…
            </Button>
            <Receipt receipt={s.receipts.accept} what="your acceptance" />
          </>
        ) : null}
        {can.comment && !writing ? <Button onClick={() => setWriting(true)}>{BACK_LABEL[String(can.sendBack)]}</Button> : null}
      </Inline>
      {can.accept ? <Text tone="muted">{s.said.acceptSaid}</Text> : null}
      {writing ? <SendBack s={s} onDone={() => setWriting(false)} /> : null}
      <AcceptAsk s={s} open={asking} onConfirm={accept} onClose={() => setAsking(false)} />
    </>
  );
}

function About({ s, now }: { s: Shared; now: number }) {
  return (
    <Section title="About this feature" level={3}>
      <Stack gap={3}>
        <Fields items={s.said.about} />
        {s.said.before.length > 0 ? (
          <Details summary={`${s.said.before.length} ${s.said.before.length === 1 ? "comment" : "comments"} you sent back before`}>
            <Stack gap={1}>
              {s.said.before.map((c) => (
                <Text key={c.id} dir="auto">
                  {c.text} ({when(c.at, now)})
                </Text>
              ))}
            </Stack>
          </Details>
        ) : null}
      </Stack>
    </Section>
  );
}

function Top({ s }: { s: Shared }) {
  const { said, p } = s;
  const changed = said.stand === "changed";
  return (
    <Stack gap={2}>
      {p.onBack ? (
        <div>
          <Button kind="quiet" small onClick={p.onBack}>
            All features
          </Button>
        </div>
      ) : null}
      {changed ? (
        <Banner
          tone="warn"
          title={said.headline[0]}
          action={p.onLoadNew ? <Button onClick={p.onLoadNew}>Load the new version</Button> : undefined}
        />
      ) : null}
      <Text tone="muted">{said.title}</Text>
      <Headline>{changed ? said.headline[1] : (s.landing?.headline ?? said.headline).filter(Boolean).join(" ")}</Headline>
    </Stack>
  );
}

function LoweredRules({ rows }: { rows: ReviewSaid["lowered"] }) {
  if (rows.length === 0) {
    return null;
  }
  return (
    <Section title="Old problems fixed" count={rows.length} note="These no longer count as known exceptions, so the rules are stricter now">
      <Stack gap={3}>
        {rows.map((r) => (
          <Stack key={r.id} gap={1}>
            <Text tone={r.tone}>{r.text}</Text>
            {r.look ? <Text tone="warn">The test itself was changed too, so read it. {r.look}</Text> : null}
          </Stack>
        ))}
      </Stack>
    </Section>
  );
}

function Reviewer({ said }: { said: ReviewSaid["reviewer"] }) {
  if (!said) {
    return null;
  }
  return (
    <Stack gap={1}>
      <Text tone={said.tone}>{said.said}</Text>
      {said.note ? <Text tone="muted">{said.note}</Text> : null}
      {said.unread.length > 0 ? (
        <Text tone="warn">The reviewer did not read these files because they are too large: {said.unread.join(", ")}</Text>
      ) : null}
    </Stack>
  );
}

function Sections({ s }: { s: Shared }) {
  const { said } = s;
  const blocks = said.eyes.some((r) => r.is === "promise");
  return (
    <>
      {said.eyes.length > 0 ? (
        <Section title="Needs your eyes" count={said.eyes.length} tone={blocks ? "bad" : "warn"}>
          <Items label="Needs your eyes">
            {said.eyes.map((r) => (
              <Eye key={r.id} row={r} s={s} open={said.eyes.length === 1} />
            ))}
          </Items>
        </Section>
      ) : null}
      <Changes s={s} />
      {said.gets.length + said.smallRisks.length > 0 ? (
        <Section title="What you get" count={said.gets.length} note="Proven on the version you are reviewing">
          <Items label="What you get">
            {said.gets.map((r) => (
              <PromiseItem key={r.id} row={r} s={s} />
            ))}
            {said.smallRisks.map((r) => (
              <RiskItem key={r.id} row={r} s={s} />
            ))}
          </Items>
        </Section>
      ) : null}
      <AllCode s={s} />
      <LoweredRules rows={said.lowered} />
    </>
  );
}

function Whole(p: ReviewProps) {
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [code, setCode] = useState<CodeRef | null>(null);
  const { receipts, track } = useReceipts();
  const sent = receipts.send_back?.state === "sent" ? drafts.length : undefined;
  const said = reviewSaid(p.view, {
    drafts: sent === undefined ? drafts : [],
    newestTip: p.newestTip,
    sentBack: sent,
    acceptSent: receipts.accept?.state === "sent" && !p.view.approved,
  });
  const keep = (d: Omit<Draft, "id">) => setDrafts((was) => [...was, { ...d, id: `d${was.length}:${d.ref}` }]);
  const landing = LANDS.includes(said.stand) ? landingSaid(p.view) : undefined;
  const s: Shared = { p, said, landing, receipts, track, keep, read: setCode };
  const preview = previewSaid(p.view, p.artifactUrl);
  return (
    <Page>
      <Top s={s} />
      {preview ? <PreviewView said={preview} /> : null}
      <Decision s={s} />
      {sent === undefined ? <Drafts drafts={drafts} s={s} remove={(id) => setDrafts((was) => was.filter((d) => d.id !== id))} /> : null}
      <Split aside={<About s={s} now={Date.now() / 1000} />}>
        <Sections s={s} />
      </Split>
      <Code view={p.view} code={code} canComment={said.can.comment} onKeep={keep} onClose={() => setCode(null)} />
    </Page>
  );
}

export function Review(p: ReviewProps) {
  return p.view.state === "broken" ? <Broken view={p.view} onBack={p.onBack} /> : <Whole {...p} />;
}
