export interface CostRow {
  run: string;
  spent: number | null;
  budgetUsd?: number;
}

export function totalSpent(rows: CostRow[]): { known: number; unknown: number } {
  let known = 0;
  let unknown = 0;
  for (const r of rows) {
    if (r.spent === null) unknown++;
    else known += r.spent;
  }
  return { known, unknown };
}
