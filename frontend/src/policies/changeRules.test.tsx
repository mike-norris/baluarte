import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { ChangeRules } from "./ChangeRules";
import {
  emptyBaseline,
  formProblems,
  fromDocument,
  readableRules,
  recommendedBaseline,
  toDocument,
  toYaml,
  type BaselineForm,
} from "./yaml";
import { basicBaseline } from "./testForms";

function withChangeRules(): BaselineForm {
  const form = basicBaseline();
  form.reviewed = { ...form.reviewed, enabled: true, minApprovals: 2 };
  form.pipeline = { ...form.pipeline, enabled: true, windowDays: 30, requireTests: true };
  form.deployed = { ...form.deployed, enabled: true };
  return form;
}

describe("change rules in the baseline form", () => {
  it("switches them on in the recommended baseline and leaves them out of a blank one", () => {
    const recommended = recommendedBaseline();
    expect([recommended.reviewed, recommended.pipeline, recommended.deployed]).toEqual([
      expect.objectContaining({
        enabled: true,
        windowDays: 90,
        minApprovals: 1,
        forbidStaleApproval: true,
      }),
      expect.objectContaining({ enabled: true, windowDays: 90, requireTests: false }),
      expect.objectContaining({ enabled: true, windowDays: 90, forbidAuthorDeploy: true }),
    ]);
    expect(emptyBaseline().reviewed.enabled).toBe(false);
    expect(toYaml(basicBaseline())).not.toContain("gitlab.change");
  });

  it("writes them in the contract's shape", () => {
    expect(toYaml(withChangeRules())).toContain(`    - id: changes-reviewed
      type: gitlab.change.reviewed
      window_days: 90
      min_approvals: 2
      forbid_self_approval: true
      allow_direct_push: false
      forbid_stale_approval: false
      severity: high
    - id: changes-pipeline-passed
      type: gitlab.change.pipeline_passed
      window_days: 30
      require_tests: true
      severity: medium
    - id: deployments-reviewed
      type: gitlab.change.deployed_after_review
      window_days: 90
      forbid_author_deploy: false
      severity: high
`);
  });

  it("round-trips through the form", () => {
    const form = withChangeRules();
    form.reviewed.allowDirectPush = true;
    form.deployed.description = "Only reviewed code reaches production.";
    const back = fromDocument(toDocument(form));
    expect(back?.reviewed).toEqual(form.reviewed);
    expect(back?.pipeline).toEqual(form.pipeline);
    expect(back?.deployed).toEqual(form.deployed);
  });

  it("applies the contract's defaults when optional fields are left out", () => {
    const document = toDocument(basicBaseline());
    (document.spec as { rules: unknown[] }).rules.push(
      { id: "reviewed", type: "gitlab.change.reviewed" },
      { id: "pipelines", type: "gitlab.change.pipeline_passed" },
      { id: "deployments", type: "gitlab.change.deployed_after_review" },
    );
    const form = fromDocument(document);
    expect(form?.deployed.forbidAuthorDeploy).toBe(false);
    expect(form?.reviewed).toMatchObject({
      enabled: true,
      windowDays: 90,
      minApprovals: 1,
      forbidSelfApproval: true,
      allowDirectPush: false,
    });
    expect(form?.pipeline).toMatchObject({ enabled: true, windowDays: 90, requireTests: false });
    expect(form?.deployed).toMatchObject({ enabled: true, windowDays: 90 });
  });

  it("opens as YAML when the form can't show the rule exactly", () => {
    const document = toDocument(withChangeRules());
    (document.spec as { rules: unknown[] }).rules.push({
      id: "again",
      type: "gitlab.change.reviewed",
    });
    expect(fromDocument(document)).toBeNull();
    const odd = toDocument(basicBaseline());
    (odd.spec as { rules: unknown[] }).rules.push({
      id: "odd",
      type: "gitlab.change.pipeline_passed",
      require_tests: "yes",
    });
    expect(fromDocument(odd)).toBeNull();
  });

  it("checks the limits before saving", () => {
    const form = withChangeRules();
    form.reviewed.windowDays = 366;
    form.reviewed.minApprovals = 0;
    form.pipeline.windowDays = Number.NaN;
    form.deployed.windowDays = 0;
    expect(formProblems(form)).toEqual([
      "Reviewed changes window: enter a whole number from 1 to 365.",
      "Reviewed changes approvals: enter a whole number from 1 to 20.",
      "Change pipelines window: enter a whole number from 1 to 365.",
      "Reviewed deployments window: enter a whole number from 1 to 365.",
    ]);
    const only = emptyBaseline();
    only.name = "changes-only";
    only.deployed.enabled = true;
    expect(formProblems(only)).toEqual([]);
  });

  it("describes them as sentences", () => {
    const rules = readableRules(toDocument(withChangeRules())).slice(2);
    expect(rules).toEqual([
      {
        id: "changes-reviewed",
        sentence:
          "Every change to a default branch over the last 90 days was approved by at least 2 people other than its author",
        detail:
          "The author's own approval doesn't count. A direct push to the default branch fails.",
        severity: "high",
      },
      {
        id: "changes-pipeline-passed",
        sentence:
          "Every change merged to a default branch over the last 30 days passed its pipeline",
        detail: "Its pipeline must have a test report with no failures.",
        severity: "medium",
      },
      {
        id: "deployments-reviewed",
        sentence: "Every production deployment over the last 90 days deployed a reviewed change",
        detail: null,
        severity: "high",
      },
    ]);
  });
});

function Editor({ seen }: { seen: (form: BaselineForm) => void }) {
  const [form, setForm] = useState(emptyBaseline);
  return (
    <ChangeRules
      form={form}
      onChange={(next) => {
        seen(next);
        setForm(next);
      }}
    />
  );
}

describe("change rule cards", () => {
  it("adds, edits and removes a change rule", async () => {
    const user = userEvent.setup();
    let latest = emptyBaseline();
    render(
      <Editor
        seen={(form) => {
          latest = form;
        }}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Add rule: changes reviewed" }));
    const card = screen.getByRole("region", { name: "Changes reviewed rule" });
    const window = within(card).getByLabelText("Window in days");
    await user.clear(window);
    await user.type(window, "30");
    await user.click(within(card).getByLabelText("Allow direct pushes to the default branch"));
    expect(latest.reviewed).toMatchObject({ enabled: true, windowDays: 30, allowDirectPush: true });
    expect(
      screen.queryByRole("button", { name: "Add rule: changes reviewed" }),
    ).not.toBeInTheDocument();

    await user.click(within(card).getByRole("button", { name: "Remove rule" }));
    expect(latest.reviewed.enabled).toBe(false);
    expect(screen.getByRole("button", { name: "Add rule: changes reviewed" })).toBeInTheDocument();
  });

  it("adds and removes the pipeline starter approval rule", async () => {
    const user = userEvent.setup();
    let latest = emptyBaseline();
    render(
      <Editor
        seen={(form) => {
          latest = form;
        }}
      />,
    );

    await user.click(
      screen.getByRole("button", {
        name: "Add rule: pipeline starters cannot approve deployments",
      }),
    );
    const card = screen.getByRole("region", { name: "Pipeline starter approval rule" });
    expect(card).toHaveTextContent("GitLab Premium or Ultimate");
    expect(latest.triggerer.enabled).toBe(true);

    await user.click(within(card).getByRole("button", { name: "Remove rule" }));
    expect(latest.triggerer.enabled).toBe(false);
  });
});

describe("stale approvals in the change review rule", () => {
  it("reads the option back from YAML and states it in the sentence", () => {
    const form = withChangeRules();
    form.reviewed = { ...form.reviewed, forbidStaleApproval: true };
    expect(fromDocument(toDocument(form))?.reviewed.forbidStaleApproval).toBe(true);
    expect(fromDocument(toDocument(withChangeRules()))?.reviewed.forbidStaleApproval).toBe(false);
    const reviewed = readableRules(toDocument(form)).find((rule) => rule.id === "changes-reviewed");
    expect(reviewed?.detail).toContain(
      "An approval given before the change's last push doesn't count.",
    );
  });
});

describe("the deployer check in the deployments rule", () => {
  it("reads the option back from YAML and states it in the sentence", () => {
    const form = withChangeRules();
    form.deployed = { ...form.deployed, forbidAuthorDeploy: true };
    expect(fromDocument(toDocument(form))?.deployed.forbidAuthorDeploy).toBe(true);
    const deployed = readableRules(toDocument(form)).find(
      (rule) => rule.id === "deployments-reviewed",
    );
    expect(deployed?.detail).toContain("may not start the deployment");
  });
});

describe("the privileged activity rule", () => {
  it("reads back from YAML and states its window", () => {
    const form = withChangeRules();
    form.active = { ...form.active, enabled: true, windowDays: 60 };
    expect(fromDocument(toDocument(form))?.active).toMatchObject({ enabled: true, windowDays: 60 });
    const active = readableRules(toDocument(form)).find((rule) => rule.id === "privileged-active");
    expect(active?.sentence).toBe(
      "Everyone with privileged access acted on a change over the last 60 days",
    );
  });
});
