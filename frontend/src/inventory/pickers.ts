import type { PickerOption, PickerSearch } from "../ui/Picker";
import { getJson } from "../api/client";
import type { Group, Page, Project } from "../api/gitlab";

/** How many matches a picker lists at once; typing more narrows them. */
const SHOWN = 20;

function stateDetail(state: string, extra?: string | null): string | undefined {
  const parts = [state === "active" ? null : state, extra ?? null].filter(Boolean);
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

/** Monitored groups by full path; the option's value is the path. */
export const searchGroups: PickerSearch = async (query, signal) => {
  const page = await getJson<Page<Group>>(
    "/api/v1/gitlab/groups",
    { search: query || null, limit: SHOWN },
    signal,
  );
  return page.items.map(groupOption);
};

export function groupOption(group: Group): PickerOption {
  return { value: group.full_path, label: group.full_path, detail: stateDetail(group.state) };
}

/** Top-level groups only (no parent). */
export const searchTopGroups: PickerSearch = async (query, signal) => {
  const options = await searchGroups(query, signal);
  return options.filter((option) => !option.value.includes("/"));
};

/** Monitored projects by path; the option's value is the path. */
export const searchProjects: PickerSearch = async (query, signal) => {
  const page = await getJson<Page<Project>>(
    "/api/v1/gitlab/projects",
    { search: query || null, limit: SHOWN },
    signal,
  );
  return page.items.map(projectOption);
};

export function projectOption(project: Project): PickerOption {
  return {
    value: project.path_with_namespace,
    label: project.path_with_namespace,
    detail: stateDetail(project.state, project.archived ? "archived" : null),
  };
}

/** Monitored projects, where the form sends GitLab IDs; the label stays the path. */
export const searchProjectIds: PickerSearch = async (query, signal) => {
  const page = await getJson<Page<Project>>(
    "/api/v1/gitlab/projects",
    { search: query || null, limit: SHOWN },
    signal,
  );
  return page.items.map((project) => ({
    ...projectOption(project),
    value: String(project.gitlab_id),
  }));
};

/** Options for values a form already holds, before anything was searched. */
export function asOptions(values: readonly string[]): PickerOption[] {
  return values.filter(Boolean).map((value) => ({ value, label: value }));
}

/** Splits a stored comma- or line-separated list. */
export function splitList(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((value) => value.trim())
    .filter(Boolean);
}
