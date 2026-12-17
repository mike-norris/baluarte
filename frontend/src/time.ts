const timeFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** Timestamps are shown in UTC, matching the API and the evidence records. */
export function formatTime(iso: string | null): string {
  return iso ? `${timeFormat.format(new Date(iso))} UTC` : "Never";
}

function ago(count: number, unit: string): string {
  return `${String(count)} ${unit}${count === 1 ? "" : "s"} ago`;
}

/** How long ago, in the largest whole unit: "just now", "5 minutes ago", "13 days ago". */
export function formatAge(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "never";
  const minutes = Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes >= 60 * 24) return ago(Math.floor(minutes / (60 * 24)), "day");
  if (minutes >= 60) return ago(Math.floor(minutes / 60), "hour");
  return ago(minutes, "minute");
}
