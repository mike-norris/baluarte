import { type Icon } from "@tabler/icons-react";

import type { ControlStatus } from "../api/controls";
import { Badge, type Tone } from "../ui/Badge";
import { statusLabels, statusMeaning } from "./format";
import { STATUS_ICONS } from "../ui/icons";

const tone: Record<ControlStatus, Tone> = {
  met: "success",
  not_met: "danger",
  unknown: "secondary",
  no_results: "secondary",
  not_covered: "secondary",
  not_applicable: "secondary",
  manual: "indigo",
  review_overdue: "warning",
};

const icon: Record<ControlStatus, Icon> = {
  met: STATUS_ICONS.success,
  not_met: STATUS_ICONS.fail,
  unknown: STATUS_ICONS.unknown,
  no_results: STATUS_ICONS.unknown,
  not_covered: STATUS_ICONS.pending,
  not_applicable: STATUS_ICONS.unsupported,
  manual: STATUS_ICONS.attest,
  review_overdue: STATUS_ICONS.overdue,
};

/** A control's status as a word with colour and icon; the word alone carries the meaning. */
export function StatusBadge({ status }: { status: ControlStatus }) {
  return (
    <Badge tone={tone[status]} icon={icon[status]} title={statusMeaning[status]}>
      {statusLabels[status]}
    </Badge>
  );
}
