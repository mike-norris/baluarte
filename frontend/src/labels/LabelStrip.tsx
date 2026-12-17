import type { DriftItem, LabelValues } from "../api/labels";
import { isHexColor } from "./format";

/** Dark or light text, whichever reads on the label's colour. */
export function inkFor(color: string): "#000" | "#fff" {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16) / 255);
  const luminance = 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
  return luminance > 0.5 ? "#000" : "#fff";
}

function Chip({ values }: { values: LabelValues | null }) {
  if (!values?.name) return <span className="text-secondary small">missing</span>;
  const color = values.color && isHexColor(values.color) ? values.color : null;
  return (
    <span
      className={`badge rounded-pill ${color ? "" : "border text-body"}`}
      style={color ? { backgroundColor: color, color: inkFor(color) } : undefined}
    >
      {values.name}
    </span>
  );
}

/** The label as it is, then as the taxonomy has it, the way GitLab would show them. */
export function LabelStrip({ item }: { item: DriftItem }) {
  if (item.kind === "unknown") return null;
  const now = item.observed?.name ?? "missing";
  const then = item.expected?.name ?? "removed";
  return (
    <span
      role="img"
      aria-label={`Now ${now}, should be ${then}`}
      className="d-inline-flex flex-wrap align-items-center gap-1 mt-1"
    >
      <Chip values={item.observed} />
      <span aria-hidden="true">→</span>
      {item.expected ? <Chip values={item.expected} /> : <span className="small">removed</span>}
    </span>
  );
}
