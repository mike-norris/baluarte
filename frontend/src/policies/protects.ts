/** What a baseline rule protects, so rules read by purpose instead of by key. */
export const PROTECTS = [
  "Who can merge",
  "Who can see",
  "Who has access",
  "What is scanned",
  "How releases ship",
  "Everything else",
] as const;

export type Protects = (typeof PROTECTS)[number];

/** Rule types without their provider prefix, so GitLab and GitHub rules group alike. */
const PURPOSE: Record<string, Protects> = {
  "branch.default_protected": "Who can merge",
  "project.merge_request_approvals": "Who can merge",
  "change.reviewed": "Who can merge",
  "change.pipeline_passed": "Who can merge",
  "security_policy.approval": "Who can merge",
  "project.visibility": "Who can see",
  "project.privileged_members": "Who has access",
  "group.two_factor_required": "Who has access",
  "project.access_tokens": "Who has access",
  "repository.security_features": "What is scanned",
  "security_policy.scan_execution": "What is scanned",
  "release.follows_practice": "How releases ship",
  "deployment.triggerer_cannot_approve": "How releases ship",
  "change.deployed_after_review": "How releases ship",
};

export function protects(ruleType: string): Protects {
  return PURPOSE[ruleType.split(".").slice(1).join(".")] ?? "Everything else";
}

/** Each rule id's type, read from a baseline document; ids without a type are left out. */
export function ruleTypes(document: unknown): Map<string, string> {
  const types = new Map<string, string>();
  if (typeof document !== "object" || document === null) return types;
  const spec = (document as { spec?: { rules?: unknown } }).spec;
  if (!spec || !Array.isArray(spec.rules)) return types;
  for (const rule of spec.rules as unknown[]) {
    if (typeof rule !== "object" || rule === null) continue;
    const { id, type } = rule as { id?: unknown; type?: unknown };
    if (typeof id === "string" && typeof type === "string") types.set(id, type);
  }
  return types;
}

/** Rules grouped by purpose, in PROTECTS order, empty groups left out. */
export function groupByPurpose<T extends { id: string }>(
  rules: readonly T[],
  types: ReadonlyMap<string, string>,
): [Protects, T[]][] {
  return PROTECTS.map((purpose): [Protects, T[]] => [
    purpose,
    rules.filter((rule) => protects(types.get(rule.id) ?? "") === purpose),
  ]).filter(([, group]) => group.length > 0);
}
