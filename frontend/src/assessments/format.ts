import type { Assessment, Conclusion } from "../api/assessments";
import { frameworkLabel } from "../controls/format";
import type { Tone } from "../ui/Badge";

export const conclusionTones: Record<Conclusion, Tone> = {
  effective: "success",
  partially_effective: "warning",
  not_effective: "danger",
  not_tested: "secondary",
};

/** What an assessment is of, in words: an own control's ID or a framework control. */
export function assessedText(a: Assessment): string {
  if (a.own_control) return `${a.own_control.key} (version ${String(a.own_control.version)})`;
  if (a.control) {
    return `${frameworkLabel(a.control.framework)} ${a.control.control_id} (${a.control.version})`;
  }
  return `assessment ${String(a.id)}`;
}

/** The assessed control's title or name. */
export function assessedTitle(a: Assessment): string {
  return a.own_control?.name ?? a.control?.title ?? "";
}
