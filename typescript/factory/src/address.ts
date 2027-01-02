import { useCallback, useEffect, useState } from "react";

const MARK = "#feature/";

export function featureAt(hash: string): string | undefined {
  if (!hash.startsWith(MARK)) {
    return undefined;
  }
  const id = decodeURIComponent(hash.slice(MARK.length));
  return /^[\w.-]{1,80}$/.test(id) ? id : undefined;
}

export const featureAddress = (id: string): string => `${MARK}${encodeURIComponent(id)}`;

export function useFeatureAddress(): [string | undefined, (id: string | undefined) => void] {
  const [id, setId] = useState(() => featureAt(window.location.hash));
  useEffect(() => {
    const read = () => setId(featureAt(window.location.hash));
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const go = useCallback((next: string | undefined) => {
    const url = next === undefined ? `${window.location.pathname}${window.location.search}` : featureAddress(next);
    window.history.pushState(null, "", url);
    setId(next);
  }, []);
  return [id, go];
}
