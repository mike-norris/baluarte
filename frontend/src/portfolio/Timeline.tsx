import { LEVELS, STATES, type PlanItem, type PlanState } from "../api/portfolio";

const DAY_MS = 24 * 60 * 60 * 1000;

const BAR_CLASSES: Record<PlanState, string> = {
  proposed: "bg-transparent border border-secondary text-body",
  active: "bg-primary text-white",
  on_hold: "bg-warning text-dark",
  done: "bg-success text-white",
  cancelled: "bg-transparent border border-secondary text-body",
};

/** Not yet started: drawn as an outline, so it never reads as a solid block of work. */
function outlined(state: PlanState): boolean {
  return state === "proposed" || state === "cancelled";
}

export interface Span {
  item: PlanItem;
  start: number;
  end: number;
}

/**
 * Items with a date, as spans in days. An item with only one date shows as a short mark at it, so
 * nothing dated is left off the timeline.
 */
export function spans(items: readonly PlanItem[]): Span[] {
  return items
    .filter((item) => item.start_on || item.target_on)
    .map((item) => {
      const start = Date.parse(item.start_on ?? (item.target_on as string));
      const end = Date.parse(item.target_on ?? (item.start_on as string));
      return { item, start, end: Math.max(end, start + 7 * DAY_MS) };
    })
    .sort((a, b) => a.start - b.start || a.item.id - b.item.id);
}

/** The first of the month `offset` months after the one `time` falls in. */
function monthStart(time: number, offset = 0): number {
  const date = new Date(time);
  return Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + offset, 1);
}

/** First-of-month ticks covering the spans, as "YYYY-MM-01" times. */
export function monthTicks(from: number, to: number): number[] {
  const ticks: number[] = [];
  for (let cursor = monthStart(from); cursor <= to; cursor = monthStart(cursor, 1)) {
    ticks.push(cursor);
  }
  return ticks;
}

/** The plan as a roadmap: one row per dated item, bars coloured by state. */
export function Timeline({
  items,
  selected,
  onSelect,
}: {
  items: readonly PlanItem[];
  selected: number | null;
  onSelect: (id: number) => void;
}) {
  const rows = spans(items.filter((item) => item.state !== "cancelled"));
  if (rows.length === 0) {
    return <p className="mb-0">Give items a start or target date to see them on the timeline.</p>;
  }
  const from = Math.min(...rows.map((row) => row.start));
  const ticks = monthTicks(from, Math.max(...rows.map((row) => row.end)));
  const start = ticks[0] ?? from;
  const lastTick = ticks[ticks.length - 1] ?? start;
  const finish = monthStart(lastTick, 1);
  const at = (time: number) => `${String(((time - start) * 100) / (finish - start))}%`;
  return (
    <div role="list" aria-label="Plan timeline">
      <div className="position-relative small text-secondary mb-1" style={{ height: "1.25rem" }}>
        {ticks.map((tick) => (
          <span key={tick} className="position-absolute" style={{ left: at(tick) }} aria-hidden>
            {new Date(tick).toISOString().slice(0, 7)}
          </span>
        ))}
      </div>
      {rows.map(({ item, start: begins, end }) => (
        <div
          key={item.id}
          role="listitem"
          className="position-relative mb-1"
          style={{ height: "1.75rem" }}
        >
          <button
            type="button"
            className={`btn btn-sm position-absolute text-truncate justify-content-start ${BAR_CLASSES[item.state]} ${
              item.id === selected
                ? "border border-2 border-body"
                : outlined(item.state)
                  ? ""
                  : "border-0"
            }`}
            style={{
              left: at(begins),
              width: `calc(${at(end)} - ${at(begins)})`,
              minWidth: "6rem",
            }}
            aria-pressed={item.id === selected}
            title={`${item.name}: ${STATES[item.state]}`}
            onClick={() => {
              onSelect(item.id);
            }}
          >
            {`${LEVELS[item.level]}: ${item.name}`}
            <span className="visually-hidden">{`, ${STATES[item.state]}, ${dateText(item)}`}</span>
          </button>
        </div>
      ))}
    </div>
  );
}

function dateText(item: PlanItem): string {
  if (item.start_on && item.target_on) return `${item.start_on} to ${item.target_on}`;
  return item.target_on ? `by ${item.target_on}` : `from ${item.start_on ?? ""}`;
}
