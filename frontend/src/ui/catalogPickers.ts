import { listPolicies } from "../api/policies";
import { listTags, tagText } from "../api/tags";
import { listTemplates } from "../api/templates";
import { listSearch } from "./listSearch";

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
