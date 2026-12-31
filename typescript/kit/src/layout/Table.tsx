import type { MouseEvent, ReactNode } from "react";
import { Hint } from "../show/Hint";
import "../kit.css";
import type { Tone } from "../tone";

export interface Column<R> {
  id: string;
  header: string;
  about?: string | undefined;
  align?: "end" | undefined;
  width?: string | undefined;
  extra?: boolean | undefined;
  opens?: boolean | undefined;
  showWhen?: ((rows: R[]) => boolean) | undefined;
  cell: (row: R) => ReactNode;
}

export interface Group<R> {
  id: string;
  label: ReactNode;
  rows: R[];
}

export interface TableProps<R> {
  caption: string;
  columns: Column<R>[];
  rows?: R[] | undefined;
  groups?: Group<R>[] | undefined;
  rowKey: (row: R) => string;
  rowTone?: ((row: R) => Tone | undefined) | undefined;
  onOpen?: ((row: R) => void) | undefined;
  openLabel?: ((row: R) => string) | undefined;
  limit?: number | undefined;
  empty?: string | undefined;
  dense?: boolean | undefined;
  stackBelow?: "wide" | "medium" | "never" | undefined;
  fit?: boolean | undefined;
}

const CONTROLS = "button, a, input, select, textarea, label, [role=button], [role=dialog]";

function pointerOpens(e: MouseEvent<HTMLTableRowElement>): boolean {
  const target = e.target;
  if (!(target instanceof Node && e.currentTarget.contains(target))) {
    return false;
  }
  if (target instanceof Element && target.closest(CONTROLS)) {
    return false;
  }
  return (window.getSelection()?.toString() ?? "") === "";
}

interface RowsProps<R> extends Pick<TableProps<R>, "rowKey" | "rowTone" | "onOpen" | "openLabel"> {
  columns: Column<R>[];
  rows: R[];
}

function Rows<R>({ columns, rows, rowKey, rowTone, onOpen, openLabel }: RowsProps<R>) {
  return rows.map((r) => (
    <tr
      key={rowKey(r)}
      data-tone={rowTone?.(r)}
      data-open={onOpen ? true : undefined}
      onClick={onOpen ? (e) => (pointerOpens(e) ? onOpen(r) : undefined) : undefined}
    >
      {columns.map((c) => (
        <td key={c.id} data-align={c.align} data-extra={c.extra ? true : undefined} data-label={c.header}>
          {c.opens && onOpen ? (
            <button type="button" className="k-row-open" aria-label={openLabel?.(r)} onClick={() => onOpen(r)}>
              {c.cell(r)}
            </button>
          ) : (
            c.cell(r)
          )}
        </td>
      ))}
    </tr>
  ));
}

export function Table<R>(p: TableProps<R>) {
  const groups = p.groups ?? [{ id: "all", label: null, rows: p.rows ?? [] }];
  const all = groups.flatMap((g) => g.rows);
  const columns = p.columns.filter((c) => c.showWhen?.(all) ?? true);
  if (all.length === 0) {
    return <p className="k-empty">{p.empty ?? "Nothing to show."}</p>;
  }
  const shown = (rows: R[]) => (p.limit === undefined ? rows : rows.slice(0, p.limit));
  return (
    <div className="k-table-wrap" data-fit={p.fit || undefined}>
      <table className="k-table" data-dense={p.dense ? true : undefined} data-stack={p.dense ? "never" : (p.stackBelow ?? "wide")}>
        <caption className="k-sr">{p.caption}</caption>
        <colgroup>
          {columns.map((c) => (
            <col key={c.id} data-extra={c.extra ? true : undefined} style={c.width ? { width: c.width } : undefined} />
          ))}
        </colgroup>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.id} scope="col" data-align={c.align} data-extra={c.extra ? true : undefined}>
                {c.about ? <Hint about={c.about}>{c.header}</Hint> : c.header}
              </th>
            ))}
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g.id}>
            {g.label === null ? null : (
              <tr className="k-group">
                <th scope="rowgroup" colSpan={columns.length}>
                  {g.label}
                </th>
              </tr>
            )}
            <Rows columns={columns} rows={shown(g.rows)} rowKey={p.rowKey} rowTone={p.rowTone} onOpen={p.onOpen} openLabel={p.openLabel} />
          </tbody>
        ))}
      </table>
    </div>
  );
}
