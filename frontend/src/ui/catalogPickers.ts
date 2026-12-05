import { getJson } from "../api/client";
import { getTaxonomy } from "../api/labels";
import { listPolicies } from "../api/policies";
import { listTags, tagText } from "../api/tags";
import { listTemplates } from "../api/templates";
import { listSearch } from "./listSearch";
import type { PickerSearch } from "./Picker";

/** Tags as ``key=value``, with their description. */
export const searchTags = listSearch(async (signal) =>
  (await listTags(signal)).items.map((tag) => ({
    value: tagText(tag),
    label: tagText(tag),
    detail: tag.description ?? undefined,
  })),
);

/** The keys tags use, each once. */
export const searchTagKeys = listSearch(async (signal) => {
  const keys = [...new Set((await listTags(signal)).items.map((tag) => tag.key))].sort();
  return keys.map((key) => ({ value: key, label: key }));
});

/** Templates by name. */
export const searchTemplates = listSearch(async (signal) =>
  (await listTemplates(signal)).templates.map((template) => ({
    value: template.name,
    label: template.name,
    detail: template.description ?? undefined,
  })),
);

/** Every version of every template, as ``name@version``, newest first within a template. */
export const searchTemplateVersions = listSearch(async (signal) =>
  (await listTemplates(signal)).templates.flatMap((template) =>
    template.versions.map((version) => ({
      value: `${version.name}@${String(version.version)}`,
      label: `${version.name}@${String(version.version)}`,
      detail: version.extends ? `Extends ${version.extends}` : (template.description ?? undefined),
    })),
  ),
);

/** Baselines (policies) by name. */
export const searchBaselines = listSearch(async (signal) =>
  (await listPolicies(signal)).map((policy) => ({
    value: policy.name,
    label: policy.name,
    detail: `Version ${String(policy.latest_version)}`,
  })),
);

/** Names the server finds as one types (``{items: string[]}``), such as labels read on issues. */
function namesSearch(url: string): PickerSearch {
  return async (query, signal) => {
    const found = await getJson<{ items: string[] }>(url, { q: query || null, limit: 20 }, signal);
    return found.items.map((name) => ({ value: name, label: name }));
  };
}

/** Labels on issues in the register. */
export const searchRegisterLabels = namesSearch("/api/v1/register/labels");

/** GitLab usernames assigned to issues in the register. */
export const searchRegisterAssignees = namesSearch("/api/v1/register/assignees");

/** Labels on issues with logged time. */
export const searchTimeLabels = namesSearch("/api/v1/time/labels");

/** Milestones of issues with logged time. */
export const searchTimeMilestones = namesSearch("/api/v1/time/milestones");

/** Labels of the taxonomy in force, with their description. */
export const searchTaxonomyLabels = listSearch(async (signal) =>
  ((await getTaxonomy(null, signal)).current?.spec?.labels ?? []).map((label) => ({
    value: label.name,
    label: label.name,
    detail: label.description ?? undefined,
  })),
);

/** Actors in the audit trail by identifier, or by user name or email; the name is shown. */
export const searchAuditActors: PickerSearch = async (query, signal) => {
  const found = await getJson<{ actor: string; name: string | null }[]>(
    "/api/v1/audit-events/actors",
    { q: query || null, limit: 20 },
    signal,
  );
  return found.map((row) => ({
    value: row.actor,
    label: row.actor,
    detail: row.name ?? undefined,
  }));
};
