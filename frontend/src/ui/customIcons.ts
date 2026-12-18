import { createReactComponent, type Icon, type IconNode } from "@tabler/icons-react";

/**
 * Baluarte's own icons (docs/ICONS.md). The SVGs in `custom-icons/` are the only source: their
 * paths become Tabler components, so `<Icon>` sizes and strokes them like Tabler's.
 */
const sources = import.meta.glob<string>("./custom-icons/*.svg", {
  query: "?raw",
  import: "default",
  eager: true,
});

function customIcon(name: string): Icon {
  const svg = sources[`./custom-icons/${name}.svg`];
  if (svg === undefined) throw new Error(`No custom icon ${name}`);
  const paths = [...svg.matchAll(/<path d="([^"]+)"/g)].map(
    ([, d], index) => ["path", { d, key: `svg-${String(index)}` }] as IconNode[number],
  );
  const pascal = name.replace(/(?:^|-)(\w)/g, (_, letter: string) => letter.toUpperCase());
  return createReactComponent("outline", `baluarte-${name}`, `IconBaluarte${pascal}`, paths);
}

export const IconBaseline = customIcon("baseline");
export const IconApplyBaseline = customIcon("apply-baseline");
export const IconDrift = customIcon("drift");
export const IconChangeSet = customIcon("change-set");
export const IconLabelPlan = customIcon("label-plan");
export const IconReleasePractice = customIcon("release-practice");
export const IconCapexOpex = customIcon("capex-opex");
export const IconEvidenceGap = customIcon("evidence-gap");
