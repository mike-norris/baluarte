/** Turns the rows of a spreadsheet of controls into controls to import (M27.3). */

import type { FrameworkId } from "../api/controls";
import type { UserRef } from "../api/evaluations";
import {
  fieldsOf,
  frequencies,
  frequencyLabels,
  type Frequency,
  type FrameworkControlRef,
  type ImportControl,
  type OwnControl,
  type OwnControlFields,
  type StatusKind,
} from "../api/ownControls";
import { ruleTypeLabels, ruleTypes } from "./format";

export type Column =
  | "key"
  | "name"
  | "description"
  | "owner"
  | "accountable"
  | "frequency"
  | "rules"
  | "frameworks"
  | "met"
  | "evidence"
  | "review_by"
  | "retired";

/** The template's headings, in order. */
export const columnHeadings: Record<Column, string> = {
  key: "ID",
  name: "Name",
  description: "Description",
  owner: "Owner",
  accountable: "Accountable person",
  frequency: "Frequency",
  rules: "Rules",
  frameworks: "Framework controls",
  met: "How it is met",
  evidence: "Evidence",
  review_by: "Review by",
  retired: "Retired",
};

const aliases: Record<Column, string[]> = {
  key: ["id", "control id", "control", "key", "ref", "reference", "control ref"],
  name: ["name", "title", "control name"],
  description: ["description", "details", "control description"],
  owner: ["owner", "control owner", "owner title", "owner team"],
  accountable: ["accountable person", "accountable", "reviewer", "control reviewer"],
  frequency: ["frequency", "how often", "review frequency", "cadence", "testing frequency"],
  rules: ["rules", "rule types", "baseline rules", "decided by"],
  frameworks: ["framework controls", "frameworks", "framework", "mapping", "maps to", "crosswalk"],
  met: ["how it is met", "met by", "how met"],
  evidence: ["evidence", "evidence location", "where the evidence is", "evidence ref"],
  review_by: ["review by", "review date", "next review"],
  retired: ["retired"],
};

const squash = (text: string) =>
  text
    .toLowerCase()
    .replace(/[\s_\-.:]+/g, " ")
    .trim();

const byHeading = new Map<string, Column>(
  (Object.entries(aliases) as [Column, string[]][]).flatMap(([column, names]) =>
    names.map((name) => [squash(name), column] as const),
  ),
);

const frequencyWords = new Map<string, Frequency>([
  ...frequencies.map((f) => [f, f] as const),
  ...frequencies.map((f) => [squash(frequencyLabels[f]), f] as const),
  ["continuously", "continuous"],
  ["annually", "annual"],
  ["semi annual", "semiannual"],
  ["semi annually", "semiannual"],
  ["biannual", "semiannual"],
]);

const ruleWords = new Map<string, string>([
  ...ruleTypes.map((type) => [type.toLowerCase(), type] as const),
  ...ruleTypes.map((type) => [squash(ruleTypeLabels[type] ?? type), type] as const),
]);

const metWords = new Map<string, StatusKind | null>([
  ["", null],
  ["rules", null],
  ["by rules", null],
  ["by baseline rules", null],
  ["baluarte", null],
  ["manual", "manual"],
  ["met outside baluarte", "manual"],
  ["outside baluarte", "manual"],
  ["elsewhere", "manual"],
  ["not applicable", "not_applicable"],
  ["n/a", "not_applicable"],
  ["na", "not_applicable"],
]);

const CLEAR = /^(none|-|—)$/i;
const yes = new Set(["yes", "y", "true", "1", "x"]);
const no = new Set(["", "no", "n", "false", "0"]);

const frameworkPrefix =
  /^(soc ?2|iso(?:\/iec)? ?27001(?::2022)?|nist(?: sp)?(?: 800-53)?(?: rev\.? ?5)?)[\s:]+(\S+)$/i;

function frameworkOf(prefix: string): FrameworkId {
  const lower = prefix.toLowerCase();
  if (lower.startsWith("soc")) return "soc2";
  if (lower.startsWith("iso")) return "iso27001";
  return "nist_800_53_moderate";
}

/** "SOC 2 CC8.1", "iso27001:A.8.32", or a bare ID whose shape names its framework. */
export function frameworkRef(text: string): FrameworkControlRef | null {
  const value = text.trim().replace(/\s+/g, " ");
  const prefixed = frameworkPrefix.exec(value);
  if (prefixed?.[1] && prefixed[2]) {
    return { framework: frameworkOf(prefixed[1]), control_id: prefixed[2].toUpperCase() };
  }
  if (/^CC\d+(\.\d+)?$/i.test(value)) return { framework: "soc2", control_id: value.toUpperCase() };
  if (/^A\.\d+(\.\d+)?$/i.test(value)) {
    return { framework: "iso27001", control_id: value.toUpperCase() };
  }
  if (/^[A-Z]{2}-\d+(\(\d+\))?$/i.test(value)) {
    return { framework: "nist_800_53_moderate", control_id: value.toUpperCase() };
  }
  return null;
}

const list = (cell: string) =>
  cell
    .split(/[;\n,]/)
    .map((part) => part.trim())
    .filter(Boolean);

export interface ParsedRow {
  /** The row's line in the file, counting the headings as 1. */
  line: number;
  control: ImportControl;
  problems: string[];
}

export interface ParsedTable {
  columns: Column[];
  ignored: string[];
  rows: ParsedRow[];
  /** Why nothing can be imported from the file at all. */
  problem: string | null;
}

const EMPTY: OwnControlFields = {
  name: "",
  description: null,
  owner: null,
  accountable_user_id: null,
  frequency: null,
  rule_types: [],
  framework_controls: [],
  status_kind: null,
  evidence_ref: null,
  review_by: null,
  retired: false,
  justification: null,
};

/** Each name, lower case, with the accounts that have it. */
function byName(people: UserRef[]): Map<string, number[]> {
  const names = new Map<string, number[]>();
  for (const person of people) {
    const name = person.name.trim().toLowerCase();
    names.set(name, [...(names.get(name) ?? []), person.id]);
  }
  return names;
}

function parseRow(
  line: number,
  cells: Record<Column, string | undefined>,
  current: OwnControl | undefined,
  people: Map<string, number[]>,
): ParsedRow {
  const problems: string[] = [];
  const key = cells.key?.trim() ?? "";
  // An omitted column, or an existing control's empty cell, keeps the current value; "None" clears.
  const v = Object.fromEntries(
    (Object.keys(cells) as Column[]).flatMap((column) => {
      const value = cells[column]?.trim();
      if (value === undefined || (value === "" && current)) return [];
      return [[column, CLEAR.test(value) ? "" : value]];
    }),
  ) as Partial<Record<Column, string>>;
  const fields: OwnControlFields = current ? fieldsOf(current.version) : { ...EMPTY };
  if (v.name !== undefined) fields.name = v.name;
  if (v.description !== undefined) fields.description = v.description || null;
  if (v.owner !== undefined) fields.owner = v.owner || null;
  if (v.accountable !== undefined) {
    const ids = v.accountable ? people.get(v.accountable.toLowerCase()) : [];
    if (!ids) problems.push(`No Baluarte account is named "${v.accountable}".`);
    else if (ids.length > 1) problems.push(`More than one account is named "${v.accountable}".`);
    else fields.accountable_user_id = ids[0] ?? null;
  }
  if (v.frequency !== undefined) {
    const word = squash(v.frequency);
    const frequency = word ? frequencyWords.get(word) : null;
    if (frequency === undefined) problems.push(`Frequency "${v.frequency}" is not known.`);
    else fields.frequency = frequency;
  }
  if (v.rules !== undefined) {
    fields.rule_types = [];
    for (const part of list(v.rules)) {
      const type = ruleWords.get(part.toLowerCase()) ?? ruleWords.get(squash(part));
      if (type) fields.rule_types.push(type);
      else problems.push(`Rule "${part}" is not known.`);
    }
  }
  if (v.frameworks !== undefined) {
    fields.framework_controls = [];
    for (const part of list(v.frameworks)) {
      const ref = frameworkRef(part);
      if (ref) fields.framework_controls.push(ref);
      else problems.push(`Framework control "${part}" is not known.`);
    }
  }
  if (v.met !== undefined) {
    const kind = metWords.get(squash(v.met).replace("n a", "na"));
    if (kind === undefined) problems.push(`How it is met "${v.met}" is not known.`);
    else fields.status_kind = kind;
  }
  if (v.evidence !== undefined) fields.evidence_ref = v.evidence || null;
  if (v.review_by !== undefined) {
    const date = v.review_by;
    if (date && !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      problems.push(`Review by "${date}" is not a date like 2027-06-30.`);
    } else {
      fields.review_by = date || null;
    }
  }
  if (v.retired !== undefined) {
    const word = v.retired.toLowerCase();
    if (yes.has(word)) fields.retired = true;
    else if (no.has(word)) fields.retired = false;
    else problems.push(`Retired "${v.retired}" should be Yes or No.`);
  }
  if (fields.status_kind !== "manual") fields.evidence_ref = null;
  if (!fields.status_kind) fields.review_by = null;
  if (!key) problems.push("The ID is empty.");
  if (!fields.name) problems.push("The name is empty.");
  return { line, control: { key, ...fields, justification: null }, problems };
}

/** Reads the headings in the first row, then one control per row below. */
export function parseTable(
  rows: string[][],
  current: OwnControl[],
  people: UserRef[] = [],
): ParsedTable {
  const [headings = [], ...body] = rows;
  const positions = new Map<Column, number>();
  const ignored: string[] = [];
  headings.forEach((heading, index) => {
    const column = byHeading.get(squash(heading));
    if (column && !positions.has(column)) positions.set(column, index);
    else if (heading.trim()) ignored.push(heading.trim());
  });
  const columns = [...positions.keys()];
  if (!positions.has("key")) {
    return { columns, ignored, rows: [], problem: "The first row needs an ID column." };
  }
  if (body.length === 0) return { columns, ignored, rows: [], problem: "There are no rows." };
  const byKey = new Map(current.map((control) => [control.key, control]));
  const names = byName(people);
  const keyAt = positions.get("key") ?? 0;
  const seen = new Map<string, number>();
  for (const cells of body) {
    const key = cells[keyAt]?.trim() ?? "";
    if (key) seen.set(key, (seen.get(key) ?? 0) + 1);
  }
  const parsed = body.map((cells, index) => {
    const values = Object.fromEntries(
      [...positions].map(([column, at]) => [column, cells[at] ?? ""]),
    ) as Record<Column, string | undefined>;
    const row = parseRow(index + 2, values, byKey.get(values.key?.trim() ?? ""), names);
    if ((seen.get(row.control.key) ?? 0) > 1) row.problems.push("The ID is on more than one row.");
    return row;
  });
  return { columns, ignored, rows: parsed, problem: null };
}

const csvCell = (text: string) => (/[",\n;]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text);

/** A CSV with the headings and one sample row, to fill in. */
export function templateCsv(): string {
  const sample = [
    "CM-01",
    "Changes are reviewed",
    "Every change is reviewed by someone other than its author before it is merged.",
    "Head of Engineering",
    "",
    "Quarterly",
    "Changes reviewed; Default branch protected",
    "SOC 2 CC8.1; ISO 27001 A.8.32",
    "By rules",
    "",
    "",
    "No",
  ];
  return [Object.values(columnHeadings), sample]
    .map((row) => row.map(csvCell).join(","))
    .join("\r\n");
}
