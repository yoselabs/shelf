import type { ReactNode } from "react";
import { Hint } from "./Hint";
import type { Tone } from "./tone";

export interface Column<R> {
  id: string;
  header: string;
  about?: string | undefined;
  showWhen?: ((rows: R[]) => boolean) | undefined;
  align?: "end" | undefined;
  width?: string | undefined;
  extra?: boolean | undefined;
  cell: (row: R) => ReactNode;
}

export interface TableProps<R> {
  caption: string;
  columns: Column<R>[];
  rows: R[];
  rowKey: (row: R) => string;
  rowTone?: ((row: R) => Tone | undefined) | undefined;
  onOpen?: ((row: R) => void) | undefined;
  empty?: string | undefined;
  dense?: boolean | undefined;
}

const interactive = (target: EventTarget | null): boolean => target instanceof Element && target.closest("button, a, input") !== null;

export function Table<R>({ caption, columns: every, rows, rowKey, rowTone, onOpen, empty, dense }: TableProps<R>) {
  const columns = every.filter((c) => c.showWhen?.(rows) ?? true);
  if (rows.length === 0 && empty) {
    return <p className="k-empty">{empty}</p>;
  }
  return (
    <div className="k-table-wrap">
      <table className="k-table" data-dense={dense ? true : undefined}>
        <caption className="k-sr">{caption}</caption>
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
        <tbody>
          {rows.map((r) => (
            <tr
              key={rowKey(r)}
              data-tone={rowTone?.(r)}
              data-open={onOpen ? true : undefined}
              onClick={onOpen ? (e) => (interactive(e.target) ? undefined : onOpen(r)) : undefined}
            >
              {columns.map((c) => (
                <td key={c.id} data-align={c.align} data-extra={c.extra ? true : undefined} data-label={c.header}>
                  {c.cell(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
