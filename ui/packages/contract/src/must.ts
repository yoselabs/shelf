export function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) {
    throw new Error("missing");
  }
  return value;
}

export const swallow = (error: unknown): boolean => error === undefined;
