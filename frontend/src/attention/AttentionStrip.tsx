import {
  IconAlertTriangle,
  IconChevronLeft,
  IconChevronRight,
  IconEyeOff,
  IconFlask,
  IconInfoCircle,
} from "@tabler/icons-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { acknowledge, listAcknowledgements, type Acknowledgement } from "../api/attention";
import type { CurrentUser } from "../auth/session";
import { visibleMessages, type AttentionMessage, type Tone } from "./messages";
import { useAttentionMessages } from "./sources";

/** How long each message shows before the next. */
export const ROTATE_MS = 10_000;
const HIDE_MS = 2 * 86_400_000;

const TONES: Record<Tone, string> = {
  danger: "bg-red text-red-fg",
  warning: "bg-yellow text-yellow-fg",
  info: "bg-purple text-purple-fg",
};

function ToneIcon({ message }: { message: AttentionMessage }) {
  const props = { size: 16, className: "flex-shrink-0", "aria-hidden": true } as const;
  if (message.key === "development_mode") return <IconFlask {...props} />;
  if (message.tone === "info") return <IconInfoCircle {...props} />;
  return <IconAlertTriangle {...props} />;
}

function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/**
 * One strip under the header for everything that wants attention (docs/UX_REVIEW.md): one
 * message at a time, most urgent first, moving on every 10 seconds unless the pointer or focus
 * is on it or reduced motion is asked for. A message can be hidden for two days; it comes back
 * sooner if it gets worse.
 */
export function AttentionStrip({ user }: { user: CurrentUser }) {
  const messages = useAttentionMessages(user);
  const [acknowledged, setAcknowledged] = useState<Acknowledgement[]>([]);
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const strip = useRef<HTMLElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    listAcknowledgements(controller.signal).then(setAcknowledged, () => {
      // Without them every message shows, which is the safe side.
    });
    return () => {
      controller.abort();
    };
  }, []);

  const shown = visibleMessages(messages, acknowledged);
  const count = shown.length;
  const current = count > 0 ? shown[index % count] : undefined;

  useEffect(() => {
    if (paused || count < 2 || prefersReducedMotion()) return;
    const timer = window.setInterval(() => {
      setIndex((value) => value + 1);
    }, ROTATE_MS);
    return () => {
      window.clearInterval(timer);
    };
  }, [paused, count]);

  const shownAny = current !== undefined;
  useEffect(() => {
    const element = strip.current;
    if (!element) return;
    const hold = () => {
      setPaused(true);
    };
    const release = (event: Event) => {
      const next = event instanceof FocusEvent ? event.relatedTarget : null;
      if (!(next instanceof Node && element.contains(next))) setPaused(false);
    };
    element.addEventListener("pointerenter", hold);
    element.addEventListener("pointerleave", release);
    element.addEventListener("focusin", hold);
    element.addEventListener("focusout", release);
    return () => {
      element.removeEventListener("pointerenter", hold);
      element.removeEventListener("pointerleave", release);
      element.removeEventListener("focusin", hold);
      element.removeEventListener("focusout", release);
    };
  }, [shownAny]);

  if (!current) return null;
  const position = index % count;
  const step = (by: number) => {
    setIndex((position + by + count) % count);
  };
  const hide = () => {
    const until = new Date(Date.now() + HIDE_MS).toISOString();
    setAcknowledged((list) => [
      ...list.filter((ack) => ack.key !== current.key),
      { key: current.key, level: current.level, until },
    ]);
    setIndex(position);
    acknowledge(current.key, current.level, user.csrf_token).catch(() => {
      // Hidden in this tab anyway; it shows again on the next page load.
    });
  };
  const summary =
    count === 1
      ? "1 message needs your attention."
      : `${String(count)} messages need your attention.`;

  return (
    <section
      aria-label="Needs your attention"
      ref={strip}
      className={`attention-strip small py-1 ${TONES[current.tone]}`}
    >
      <p className="visually-hidden" role="status">
        {summary}
      </p>
      <div className="container-xl d-flex align-items-center gap-2">
        <ToneIcon message={current} />
        <p className="mb-0 flex-fill">
          <strong>{current.text}</strong>
          {current.detail && <span className="d-none d-md-inline"> {current.detail}</span>}
          {current.action && (
            <>
              {" "}
              <Link to={current.action.to} className="text-reset text-decoration-underline">
                {current.action.label}
              </Link>
            </>
          )}
        </p>
        {count > 1 && (
          <div className="d-flex align-items-center gap-1 flex-shrink-0">
            <button
              type="button"
              className="btn btn-sm btn-ghost-light btn-icon text-reset"
              aria-label="Previous message"
              onClick={() => {
                step(-1);
              }}
            >
              <IconChevronLeft size={16} aria-hidden="true" />
            </button>
            <span className="text-nowrap">{`${String(position + 1)} of ${String(count)}`}</span>
            <button
              type="button"
              className="btn btn-sm btn-ghost-light btn-icon text-reset"
              aria-label="Next message"
              onClick={() => {
                step(1);
              }}
            >
              <IconChevronRight size={16} aria-hidden="true" />
            </button>
          </div>
        )}
        <button
          type="button"
          className="btn btn-sm btn-ghost-light btn-icon text-reset flex-shrink-0"
          aria-label={`Hide for 2 days: ${current.text}`}
          title="Hide for 2 days"
          onClick={hide}
        >
          <IconEyeOff size={16} aria-hidden="true" />
        </button>
      </div>
    </section>
  );
}
