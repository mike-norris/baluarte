import { useEffect, useId, useRef, useState } from "react";

import { sandboxCollect } from "../api/changeRequests";
import { useSandbox } from "../components/SandboxBanner";
import { useCsrf } from "./RequestActions";

const REFRESH_MS = 5000;
const REFRESHES = 12;

/** Sandbox only: collect again, the fictional providers acting as if each sent change was made. */
export function SandboxCollect({ onCollected }: { onCollected: () => void }) {
  const sandbox = useSandbox();
  const csrf = useCsrf();
  const id = useId();
  const [busy, setBusy] = useState(false);
  const [queued, setQueued] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refresh = useRef(onCollected);
  useEffect(() => {
    refresh.current = onCollected;
  }, [onCollected]);

  // Evaluation follows collection after a few seconds; refresh until it has had time to run.
  useEffect(() => {
    if (!queued) return;
    let left = REFRESHES;
    const timer = setInterval(() => {
      refresh.current();
      left -= 1;
      if (left === 0) clearInterval(timer);
    }, REFRESH_MS);
    return () => {
      clearInterval(timer);
    };
  }, [queued]);

  if (!sandbox) return null;

  const collect = async () => {
    setBusy(true);
    setError(null);
    try {
      await sandboxCollect(csrf);
      setQueued(true);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card card-body mt-4" aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} className="h3">
        Collect again (sandbox)
      </h2>
      <p>
        The sandbox reads no real GitLab or GitHub. Its fictional ones act as if the people you
        asked made each change you sent. Collect again to see sent requests marked done once their
        findings resolve.
      </p>
      <div>
        <button type="button" className="btn" disabled={busy} onClick={() => void collect()}>
          {busy ? "Collecting…" : "Collect again"}
        </button>
      </div>
      {queued && (
        <p role="status" className="mt-2 mb-0">
          Collecting. Sent requests whose findings resolve are marked done within a minute.
        </p>
      )}
      {error && (
        <p role="alert" className="text-danger mt-2 mb-0">
          {error}
        </p>
      )}
    </section>
  );
}
