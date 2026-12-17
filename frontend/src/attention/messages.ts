import type { Acknowledgement } from "../api/attention";

export type Tone = "danger" | "warning" | "info";

/** One message of the attention strip. */
export interface AttentionMessage {
  /** Stable name, used to acknowledge it. */
  key: string;
  /** How serious it is now, such as a count; a rise above the acknowledged level shows it again. */
  level: number;
  tone: Tone;
  text: string;
  detail?: string;
  action?: { label: string; to: string };
}

const ORDER: Record<Tone, number> = { danger: 0, warning: 1, info: 2 };

/** The messages to show, most urgent first, leaving out those put aside and not grown since. */
export function visibleMessages(
  messages: readonly AttentionMessage[],
  acknowledgements: readonly Acknowledgement[],
  now: Date = new Date(),
): AttentionMessage[] {
  const hidden = new Map(
    acknowledgements
      .filter((ack) => new Date(ack.until) > now)
      .map((ack) => [ack.key, ack.level] as const),
  );
  return messages
    .filter((message) => {
      const level = hidden.get(message.key);
      return level === undefined || message.level > level;
    })
    .sort((a, b) => ORDER[a.tone] - ORDER[b.tone]);
}
