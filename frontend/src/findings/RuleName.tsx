import { ruleTypeLabels } from "../controls/format";

/** What a rule checks, in words; its ID when the type has no name. */
export function ruleLabel(ruleType: string | undefined, ruleId: string): string {
  return (ruleType && ruleTypeLabels[ruleType]) || ruleId;
}

/** A rule by what it checks, with its ID underneath to tell apart two rules of one type. */
export function RuleName({ ruleType, ruleId }: { ruleType: string | undefined; ruleId: string }) {
  const label = ruleLabel(ruleType, ruleId);
  if (label === ruleId) return <>{ruleId}</>;
  return (
    <>
      {label}
      <span className="d-block small text-secondary fw-normal">{ruleId}</span>
    </>
  );
}
