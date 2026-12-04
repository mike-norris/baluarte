import { createContext, use, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router";

import { loadWaitingCounts, type WaitingCounts } from "./api";

/** How often the counts are re-read while a page stays open. */
export const WAITING_INTERVAL_MS = 60_000;

// The sandbox's mark stays first; the count follows it.
const TITLE = /^(\[Sandbox\] )?(?:\(\d+\) )?/;

const WaitingContext = createContext<WaitingCounts | null>(null);

/** What waits for the signed-in person, or null until known (or when it could not be read). */
export function useWaitingCounts(): WaitingCounts | null {
  return use(WaitingContext);
}

/** Puts the count in front of the browser title, so a background tab shows it too. */
function titleCount(total: number) {
  const count = total > 0 ? `(${String(total)}) ` : "";
  document.title = document.title.replace(
    TITLE,
    (_, sandbox?: string) => `${sandbox ?? ""}${count}`,
  );
}

/**
 * Reads the counts while ``enabled``: on mount, on every navigation (deciding something moves
 * the person to another page and back) and every WAITING_INTERVAL_MS. A failed read hides the
 * counts rather than showing stale ones.
 */
export function WaitingProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const { pathname } = useLocation();
  const [tick, setTick] = useState(0);
  const [counts, setCounts] = useState<WaitingCounts | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const timer = setInterval(() => {
      setTick((value) => value + 1);
    }, WAITING_INTERVAL_MS);
    return () => {
      clearInterval(timer);
    };
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    loadWaitingCounts(controller.signal).then(
      (found) => {
        setCounts(found);
        titleCount(found.total);
      },
      () => {
        if (controller.signal.aborted) return;
        setCounts(null);
        titleCount(0);
      },
    );
    return () => {
      controller.abort();
    };
  }, [enabled, pathname, tick]);

  return <WaitingContext value={enabled ? counts : null}>{children}</WaitingContext>;
}
