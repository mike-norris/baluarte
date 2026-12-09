import type { GitHubFixes } from "../api/connections";
import { Values } from "../settings/parts";
import { Badge } from "../ui/Badge";

const permissionLabels: Record<GitHubFixes["permission"], string> = {
  write: "Read and write",
  read: "Read only",
  unknown: "Not read yet; it is read at the next collection",
};

/**
 * Whether approved fixes for findings can be applied to a GitHub connection (M24, ADR-0027), and
 * how to allow them: the App's Administration permission raised on GitHub, then the switch.
 */
export function FixesPanel({ fixes }: { fixes: GitHubFixes }) {
  return (
    <section aria-label="Fixes for findings" className="border rounded p-3 stack-2">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <h3 className="fw-semibold mb-0">Fixes for findings</h3>
        <Badge tone={fixes.allowed ? "success" : "secondary"}>
          {fixes.allowed ? "Allowed" : "Not allowed"}
        </Badge>
      </div>
      <p className="small text-secondary mb-0">
        An approved remediation plan can make a repository private or protect its default branch.
        Baluarte writes to GitHub only when all three of these hold.
      </p>
      <Values
        rows={[
          ["Connected through", fixes.app ? "A GitHub App" : "A token: fixes need a GitHub App"],
          ["App's Administration permission", fixes.app ? permissionLabels[fixes.permission] : "—"],
          [
            "BALUARTE_GITHUB_WRITES",
            fixes.writes_enabled ? "On" : "Off: set by whoever runs this deployment",
          ],
        ]}
      />
      {fixes.app && fixes.permission !== "write" && (
        <div className="small">
          <p className="fw-medium mb-1">To allow fixes</p>
          <ol className="mb-0">
            <li>
              On GitHub, open the organization&apos;s settings, then Developer settings, GitHub Apps
              and this App. Under Permissions, set the repository permission Administration to Read
              and write, and save.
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
