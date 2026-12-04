/**
 * Plain words for the lifecycle codes the API returns (M21.5): what a person reads in a badge or
 * a table instead of ``rolling_back`` or ``proposed``. A code not listed reads as a sentence.
 */
const WORDS: Record<string, string> = {
  proposed: "Waiting for approval",
  pending: "Waiting",
  draft: "Draft",
  submitted: "Submitted",
  approved: "Approved",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
  expired: "Expired",
  replaced: "Replaced",
  superseded: "Replaced",
  applying: "Applying",
  paused: "Paused",
  cancelled: "Cancelled",
  finished: "Finished",
  rolling_back: "Rolling back",
  rolled_back: "Rolled back",
  opened: "Open",
  open: "Open",
  closed: "Closed",
  merged: "Merged",
  locked: "Locked",
  queued: "Queued",
  processed: "Processed",
  ignored: "Ignored",
  failed: "Failed",
  active: "Active",
  archived: "Archived",
};

export function stateLabel(code: string | null | undefined): string {
  if (!code) return "";
  const known = WORDS[code];
  if (known) return known;
  const words = code.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
