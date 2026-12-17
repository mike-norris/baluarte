import type { ExportForm } from "./scope";

const EMPTY: ExportForm = {
  all: false,
  group: "",
  projects: "",
  policy: "",
  rule: "",
  outcome: "",
  findingState: "",
  since: "",
  until: "",
  framework: "",
  control: "",
  format: "json",
};

/** The start of the quarter before `today`'s, and the start of `today`'s, as form times. */
export function lastQuarter(today: string): { since: string; until: string } {
  const year = Number(today.slice(0, 4));
  const quarter = Math.floor((Number(today.slice(5, 7)) - 1) / 3);
  const start = (y: number, q: number) =>
    `${String(y)}-${String(q * 3 + 1).padStart(2, "0")}-01T00:00`;
  return {
    since: quarter === 0 ? start(year - 1, 3) : start(year, quarter - 1),
    until: start(year, quarter),
  };
}

/** Common things an auditor asks for, each a filled-in export. */
export function exportNeeds(today: string): { label: string; hint: string; form: ExportForm }[] {
  return [
    {
      label: "What is failing now",
      hint: "Open findings, every project.",
      form: { ...EMPTY, findingState: "open" },
    },
    {
      label: "Last quarter for SOC 2",
      hint: "Evaluations of rules mapped to SOC 2, over the last full quarter.",
      form: { ...EMPTY, framework: "soc2", ...lastQuarter(today) },
    },
    {
      label: "Exceptions in force",
      hint: "Findings excepted from their rule, with their approvals.",
      form: { ...EMPTY, findingState: "excepted" },
    },
    {
      label: "Everything, as CSV",
      hint: "Every project, policy and rule, as a ZIP of CSV files for a spreadsheet.",
      form: { ...EMPTY, all: true, format: "csv" },
    },
  ];
}
