import { useEffect, useRef, useState } from "react";

import { LookupPanel } from "../policies/EffectivePanel";
import { GovernanceHeader } from "../policies/GovernanceHeader";
import { InheritanceTree } from "../policies/InheritanceTree";

export function WhereBaselinesApplyPage() {
  // Bumped after a change, so the tree and lookups reload.
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const status = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    if (message) status.current?.focus();
  }, [message]);

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  return (
    <section aria-labelledby="page-title">
      <GovernanceHeader intro="Where each baseline applies; closer settings replace broader ones." />
      {message && (
        <p ref={status} role="status" tabIndex={-1} className="fw-medium">
          {message}
        </p>
      )}
      <InheritanceTree version={version} onChanged={changed} />
      <LookupPanel version={version} />
    </section>
  );
}
