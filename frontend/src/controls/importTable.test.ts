import { describe, expect, it } from "vitest";

import type { OwnControl } from "../api/ownControls";
import { frameworkRef, parseTable, templateCsv } from "./importTable";

const person = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };

const existing: OwnControl = {
  id: 3,
  key: "AC-01",
  status: "met",
  counts: { pass: 1, fail: 0, unknown: 0, excepted: 0, projects: 1 },
  version: {
    name: "Code is visible only to its team",
    description: "Kept as it is",
    owner: "Head of Engineering",
    accountable_user_id: null,
    accountable: null,
    frequency: "quarterly",
    rule_types: ["gitlab.project.visibility"],
    framework_controls: [{ framework: "soc2", control_id: "CC6.1", title: "Logical access" }],
    status_kind: null,
    evidence_ref: null,
    review_by: null,
    retired: false,
    justification: null,
    id: 5,
    version: 1,
    state: "active",
    review_required: false,
    self_approved: true,
    proposed_by: person,
    proposed_at: "2026-12-20T10:00:00Z",
    decided_by: person,
    decided_at: "2026-12-20T10:00:00Z",
    decision_note: null,
  },
  pending: null,
};

describe("parseTable", () => {
  it("reads the template's columns into controls", () => {
    const rows = templateCsv()
      .split("\r\n")
      .map((line) => line.match(/("([^"]|"")*"|[^,]*)(,|$)/g)?.map((c) => c.replace(/,$/, "")));
    const parsed = parseTable(
      rows.map((row) => (row ?? []).map((cell) => cell.replace(/^"|"$/g, ""))),
      [],
    );

    expect(parsed.problem).toBeNull();
    expect(parsed.ignored).toEqual([]);
    expect(parsed.rows).toEqual([
      {
        line: 2,
        problems: [],
        control: {
          key: "CM-01",
          name: "Changes are reviewed",
          description:
            "Every change is reviewed by someone other than its author before it is merged.",
          owner: "Head of Engineering",
          accountable_user_id: null,
          frequency: "quarterly",
          rule_types: ["gitlab.change.reviewed", "gitlab.branch.default_protected"],
          framework_controls: [
            { framework: "soc2", control_id: "CC8.1" },
            { framework: "iso27001", control_id: "A.8.32" },
          ],
          status_kind: null,
          evidence_ref: null,
          review_by: null,
          retired: false,
          justification: null,
        },
      },
    ]);
  });

  it("accepts other headings and words, and keeps what a left-out column says now", () => {
    const parsed = parseTable(
      [
        ["Control ID", "Title", "Cadence", "Met by", "Evidence location", "Next review", "Notes"],
        ["AC-01", "Renamed", "Twice a year", "Met outside Baluarte", "HR drive", "2027-03-01", "x"],
        ["HR-03", "Leavers lose access", "annually", "N/A", "ignored", "2027-04-01", ""],
      ],
      [existing],
    );

    expect(parsed.columns).toEqual(["key", "name", "frequency", "met", "evidence", "review_by"]);
    expect(parsed.ignored).toEqual(["Notes"]);
    const [changed, added] = parsed.rows.map((row) => row.control);
    expect(changed).toMatchObject({
      name: "Renamed",
      description: "Kept as it is",
      owner: "Head of Engineering",
      frequency: "semiannual",
      rule_types: ["gitlab.project.visibility"],
      framework_controls: [{ framework: "soc2", control_id: "CC6.1" }],
      status_kind: "manual",
      evidence_ref: "HR drive",
      review_by: "2027-03-01",
    });
    expect(added).toMatchObject({
      key: "HR-03",
      description: null,
      frequency: "annual",
      status_kind: "not_applicable",
      evidence_ref: null,
      review_by: "2027-04-01",
    });
  });

  it("keeps an existing control's value for an empty cell and clears it for None", () => {
    const parsed = parseTable(
      [
        ["ID", "Name", "Description", "Rules", "Framework controls"],
        ["AC-01", "", "None", "", "-"],
        ["AC-09", "New", "", "", ""],
      ],
      [existing],
    );

    expect(parsed.rows.map((row) => row.problems)).toEqual([[], []]);
    expect(parsed.rows[0]?.control).toMatchObject({
      name: "Code is visible only to its team",
      description: null,
      rule_types: ["gitlab.project.visibility"],
      framework_controls: [],
    });
    expect(parsed.rows[1]?.control).toMatchObject({ description: null, rule_types: [] });
  });

  it("finds the accountable person by name, and refuses an unknown or shared name", () => {
    const people = [
      { id: 4, name: "Grace Hopper" },
      { id: 5, name: "Sam Lee" },
      { id: 6, name: "Sam Lee" },
    ];
    const parsed = parseTable(
      [
        ["ID", "Name", "Accountable person"],
        ["AC-01", "", "grace hopper"],
        ["AC-02", "Two", "Sam Lee"],
        ["AC-03", "Three", "Nobody"],
        ["AC-04", "Four", ""],
      ],
      [existing],
      people,
    );

    expect(parsed.rows.map((row) => row.problems)).toEqual([
      [],
      ['More than one account is named "Sam Lee".'],
      ['No Baluarte account is named "Nobody".'],
      [],
    ]);
    expect(parsed.rows[0]?.control.accountable_user_id).toBe(4);
    expect(parsed.rows[3]?.control.accountable_user_id).toBeNull();
  });

  it("flags an ID on more than one row, even when the other row has problems", () => {
    const parsed = parseTable(
      [
        ["ID", "Name", "Rules"],
        ["AC-04", "Again", "Nope"],
        ["AC-04", "Twice", ""],
      ],
      [],
    );

    expect(parsed.rows.map((row) => row.problems)).toEqual([
      ['Rule "Nope" is not known.', "The ID is on more than one row."],
      ["The ID is on more than one row."],
    ]);
  });

  it("says what in a row it cannot read", () => {
    const parsed = parseTable(
      [
        ["ID", "Name", "Rules", "Framework controls", "Frequency", "Review by", "Retired"],
        ["", "", "Something else", "COBIT 5", "fortnightly", "30/06/2027", "maybe"],
      ],
      [],
    );

    expect(parsed.rows[0]?.problems).toEqual([
      'Frequency "fortnightly" is not known.',
      'Rule "Something else" is not known.',
      'Framework control "COBIT 5" is not known.',
      'Review by "30/06/2027" is not a date like 2027-06-30.',
      'Retired "maybe" should be Yes or No.',
      "The ID is empty.",
      "The name is empty.",
    ]);
  });

  it("needs an ID column and at least one row", () => {
    expect(parseTable([["Name"], ["x"]], []).problem).toBe("The first row needs an ID column.");
    expect(parseTable([["ID"]], []).problem).toBe("There are no rows.");
    expect(parseTable([], []).problem).toBe("The first row needs an ID column.");
  });
});

describe("frameworkRef", () => {
  it.each([
    ["SOC 2 CC8.1", "soc2", "CC8.1"],
    ["soc2:cc6.1", "soc2", "CC6.1"],
    ["ISO/IEC 27001:2022 A.8.32", "iso27001", "A.8.32"],
    ["iso27001 a.5.15", "iso27001", "A.5.15"],
    ["NIST 800-53 AC-2", "nist_800_53_moderate", "AC-2"],
    ["CC7.2", "soc2", "CC7.2"],
    ["A.8.4", "iso27001", "A.8.4"],
    ["cm-3(1)", "nist_800_53_moderate", "CM-3(1)"],
  ])("reads %s", (text, framework, controlId) => {
    expect(frameworkRef(text)).toEqual({ framework, control_id: controlId });
  });

  it("does not guess at others", () => {
    expect(frameworkRef("PCI 8.3")).toBeNull();
  });
});
