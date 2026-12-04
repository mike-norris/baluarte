import { screen, within } from "@testing-library/react";
import type userEvent from "@testing-library/user-event";

import { json } from "./api";

function tracked(extra: Record<string, unknown>) {
  return {
    state: "active",
    first_seen_at: "2026-10-01T00:00:00Z",
    last_seen_at: "2026-10-01T00:00:00Z",
    last_error: null,
    ...extra,
  };
}

/** Routes for the group and project pickers, answering every search with these paths (searches
 * only: a single project's lookup is not matched, so it falls back to "Project N"). */
export function inventorySearch(groups: string[], projects: string[] = [], firstProjectId = 100) {
  return {
    "GET /api/v1/gitlab/groups?*": () =>
      json({
        items: groups.map((full_path, index) =>
          tracked({ gitlab_id: index + 1, full_path, parent_gitlab_id: null }),
        ),
        next_after_id: null,
      }),
    "GET /api/v1/gitlab/projects?*": () =>
      json({
        items: projects.map((path_with_namespace, index) =>
          tracked({
            gitlab_id: firstProjectId + index,
            path_with_namespace,
            namespace_gitlab_id: 1,
            namespace_kind: "group",
            archived: false,
            default_branch: "main",
          }),
        ),
        next_after_id: null,
      }),
  };
}

/** Types into a picker and chooses the option with this label. */
export async function pick(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
  typed: string,
  option = typed,
  container: HTMLElement = document.body,
) {
  await user.type(within(container).getByRole("combobox", { name: label }), typed);
  await user.click(await screen.findByRole("option", { name: option }));
}

/** Routes for control pickers: every search answers with these controls (ID and title). */
export function controlSearch(
  controls: [string, string][] = [["CC8.1", "Changes are authorized"]],
) {
  return {
    "GET /api/v1/framework-controls?*": () =>
      json({
        framework: "soc2",
        version: "2017-r2022",
        items: controls.map(([control_id, title]) => ({ control_id, title, area: "Change" })),
      }),
  };
}

/** Routes for tag, template and baseline pickers, which load their whole list once. */
export function catalogLists({
  tags = [] as [string, string][],
  templates = [] as [string, number[]][],
  baselines = [] as string[],
} = {}) {
  return {
    "GET /api/v1/tags": () =>
      json({
        items: tags.map(([key, value], index) => ({
          id: index + 1,
          key,
          value,
          description: null,
        })),
      }),
    "GET /api/v1/templates": () =>
      json({
        templates: templates.map(([name, versions]) => ({
          name,
          description: null,
          versions: versions.map((version) => ({ name, version, extends: null })),
        })),
      }),
    "GET /api/v1/policies": () =>
      json(baselines.map((name) => ({ name, latest_version: 1, versions: 1 }))),
  };
}
