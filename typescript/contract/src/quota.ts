export interface QuotaWait {
  wakeAt: number | null;
  plan: string;
  node?: string | undefined;
  retryAt?: number | undefined;
}
