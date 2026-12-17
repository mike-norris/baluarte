import { useEffect, useState } from "react";
import { useLocation } from "react-router";

import { getPosture, type Posture } from "../api/compliance";
import type { CurrentUser } from "../auth/session";
import { COMPLIANCE, frameworkList } from "../compliance/format";
import { useFreshness } from "../freshness/context";
import { formatTime } from "../time";
import { WAITING_PATH } from "../waiting/path";
import { useWaitingCounts } from "../waiting/WaitingProvider";
import type { AttentionMessage } from "./messages";

// Posture changes with settings and attestations, not by the second; refresh now and then.
export const POSTURE_REFRESH_MS = 5 * 60_000;

/** Baluarte's own posture for people who read compliance; null before it is known. */
function usePosture(enabled: boolean): Posture | null {
  const [posture, setPosture] = useState<Posture | null>(null);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const load = () => {
      getPosture(controller.signal).then(setPosture, () => {
        // The Compliance page reports failures; the strip stays quiet.
      });
    };
    load();
    const timer = window.setInterval(load, POSTURE_REFRESH_MS);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [enabled]);
  return posture;
}

/** Everything that wants the signed-in person's attention, from what each area reports. */
export function useAttentionMessages(user: CurrentUser): AttentionMessage[] {
  const { pathname } = useLocation();
  const counts = useWaitingCounts();
  const alert = useFreshness()?.report?.alert;
  const posture = usePosture(user.permissions.includes("compliance:read"));
  const messages: AttentionMessage[] = [];

  if (counts && counts.overdue > 0 && pathname !== WAITING_PATH) {
    messages.push({
      key: "overdue",
      level: counts.overdue,
      tone: "danger",
      text:
        counts.overdue === 1
          ? "1 thing waiting for you is overdue."
          : `${String(counts.overdue)} things waiting for you are overdue.`,
      action: { label: "See what is waiting", to: WAITING_PATH },
    });
  }

  if (alert) {
    const failing = alert.reason === "failing";
    const lastSuccess = alert.last_success_at
      ? `The last successful collection was ${formatTime(alert.last_success_at)}.`
      : "Collection has not succeeded yet.";
    const check = failing
      ? "Check that Baluarte can reach GitLab and that the token is valid."
      : "Check that the Baluarte worker is running.";
    const canManage = user.permissions.includes("settings:manage");
    messages.push({
      key: "collection",
      level: failing ? alert.consecutive_failures : 1,
      tone: "danger",
      text: failing
        ? `GitLab collection has failed ${String(alert.consecutive_failures)} times in a row` +
          (alert.failing_since ? ` since ${formatTime(alert.failing_since)}.` : ".")
        : "GitLab collection is overdue.",
      detail: [
        lastSuccess,
        check,
        alert.last_error ? `Last error: ${alert.last_error}` : null,
        canManage ? null : "Tell your Baluarte administrator.",
      ]
        .filter(Boolean)
        .join(" "),
      action: canManage
        ? { label: "Check the GitLab connection in Settings", to: "/settings" }
        : { label: "Collection details", to: "/inventory" },
    });
  }

  if (posture?.configured && pathname !== COMPLIANCE) {
    const { not_met: notMet, needs_attestation: unattested } = posture.summary;
    if (notMet + unattested > 0) {
      const parts = [
        notMet > 0 ? `${String(notMet)} not met` : null,
        unattested > 0 ? `${String(unattested)} awaiting attestation` : null,
      ].filter(Boolean);
      messages.push({
        key: "compliance",
        level: notMet + unattested,
        tone: "warning",
        text: `Baluarte does not fully meet its compliance profile (${frameworkList(posture.frameworks)}): ${parts.join(", ")}.`,
        action: { label: "Review compliance", to: COMPLIANCE },
      });
    }
  }

  if (user.builtin_admin_enabled === true) {
    messages.push({
      key: "builtin_admin",
      level: 1,
      tone: "warning",
      text: "The built-in admin account is enabled.",
      detail: "Give each administrator their own account, then disable or delete admin.",
      action: { label: "Manage accounts", to: "/accounts" },
    });
  }

  if (user.development_mode === true) {
    messages.push({
      key: "development_mode",
      level: 1,
      tone: "info",
      text: "Development mode.",
      detail:
        "Two-person review can be turned off in Settings whatever the compliance profile " +
        "requires, and changes are then self-approved. Evidence from this instance is not " +
        "audit evidence.",
    });
  }

  return messages;
}
