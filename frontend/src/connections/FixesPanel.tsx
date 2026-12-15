import type { GitHubFixes } from "../api/connections";
import { Values } from "../settings/parts";
import { Badge } from "../ui/Badge";

const permissionLabels: Record<GitHubFixes["permission"], string> = {
  write: "Read and write",
  read: "Read only",
  unknown: "Not read yet; it is read at the next collection",
};

const kinds = {
  fixes: {
    title: "Fixes for findings",
    intro:
      "An approved remediation plan can make a repository private or protect its default branch.",
    switchName: "BALUARTE_GITHUB_WRITES",
    allow: "To allow fixes",
    permission: "Administration",
  },
  change_sets: {
    title: "Change sets",
    intro:
      "An approved change set can put template settings in force on repositories: visibility, " +
      "branch protection, approvals, security features and topics.",
    switchName: "BALUARTE_GITHUB_TEMPLATE_WRITES",
    allow: "To allow change sets",
    permission: "Administration",
  },
  label_plans: {
    title: "Label plans",
    intro:
      "An approved label plan can create labels on repositories and rename or recolour them in " +
      "place; it never deletes one.",
    switchName: "BALUARTE_GITHUB_LABEL_WRITES",
    allow: "To allow label plans",
    permission: "Issues",
  },
} as const;

/**
 * Whether approved fixes (ADR-0027), change sets or label plans (ADR-0028) can be applied to a
 * GitHub connection, and how to allow them: raise the App's permission, then the switch.
 */
export function FixesPanel({ kind, access }: { kind: keyof typeof kinds; access: GitHubFixes }) {
  const text = kinds[kind];
  return (
    <section aria-label={text.title} className="border rounded p-3 stack-2">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <h3 className="fw-semibold mb-0">{text.title}</h3>
        <Badge tone={access.allowed ? "success" : "secondary"}>
          {access.allowed ? "Allowed" : "Not allowed"}
        </Badge>
      </div>
      <p className="small text-secondary mb-0">
        {text.intro} Baluarte writes to GitHub only when all three of these hold.
      </p>
      <Values
        rows={[
          ["Connected through", access.app ? "A GitHub App" : "A token: writes need a GitHub App"],
          [
            `App's ${text.permission} permission`,
            access.app ? permissionLabels[access.permission] : "—",
          ],
          [
            text.switchName,
            access.writes_enabled ? "On" : "Off: set by whoever runs this deployment",
          ],
        ]}
      />
      {access.app && access.permission !== "write" && (
        <div className="small">
          <p className="fw-medium mb-1">{text.allow}</p>
          <ol className="mb-0">
            <li>
              On GitHub, open the organization&apos;s settings, then Developer settings, GitHub Apps
              and this App. Under Permissions, set the repository permission {text.permission} to
              Read and write, and save.
            </li>
            <li>
              An organization owner accepts the new permission: organization settings, GitHub Apps,
              this App, then Review request.
            </li>
            <li>Click Collect now, so Baluarte reads the new permission.</li>
          </ol>
        </div>
      )}
    </section>
  );
}
