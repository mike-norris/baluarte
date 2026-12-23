import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { json, mockApi } from "../test/api";
import { pick } from "../test/pickers";
import { WorkItemField, workItemOption } from "./WorkItemField";

function Harness() {
  const [reference, setReference] = useState("");
  return (
    <>
      <WorkItemField value={reference} onChange={setReference} kinds={["issue", "epic"]} />
      <output aria-label="Sent">{reference}</output>
    </>
  );
}

const items = [
  {
    kind: "issue",
    reference: "acme/api#204",
    title: "Rotate database credentials",
    container: "acme/api",
    state: "opened",
  },
];

describe("work item field", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("finds an item by its words and sends its reference, showing its title", async () => {
    const calls = mockApi({ "GET /api/v1/work-items?*": () => json({ items }) });
    const user = userEvent.setup();
    render(<Harness />);

    await pick(
      user,
      "Work item",
      "rotate",
      "Rotate database credentials Issue · acme/api#204 · opened",
    );

    expect(screen.getByLabelText("Sent")).toHaveTextContent("acme/api#204");
    expect(
      screen.getByRole("button", { name: "Remove Rotate database credentials" }),
    ).toBeInTheDocument();
    const params = new URL(calls.at(-1)?.url ?? "", "http://x").searchParams;
    expect(params.get("q")).toBe("rotate");
    expect(params.getAll("kind")).toEqual(["issue", "epic"]);
  });

  it("uses a typed reference for work not read yet, but not plain words", async () => {
    mockApi({ "GET /api/v1/work-items?*": () => json({ items: [] }) });
    const user = userEvent.setup();
    render(<Harness />);

    await user.type(screen.getByRole("combobox", { name: "Work item" }), "database");
    expect(await screen.findByText("Nothing matches “database”")).toBeInTheDocument();
    await user.clear(screen.getByRole("combobox", { name: "Work item" }));

    await pick(user, "Work item", "acme/web#9", "Add “acme/web#9” Use this reference as typed");

    expect(screen.getByLabelText("Sent")).toHaveTextContent("acme/web#9");
  });

  it("takes a typed project path only when projects are among the kinds", async () => {
    mockApi({ "GET /api/v1/work-items?*": () => json({ items: [] }) });
    const user = userEvent.setup();
    render(<Harness />);

    await user.type(screen.getByRole("combobox", { name: "Work item" }), "acme/web");
    expect(await screen.findByText("Nothing matches “acme/web”")).toBeInTheDocument();
    expect(screen.queryByText("Use this reference as typed")).not.toBeInTheDocument();
  });
});

describe("work item options", () => {
  it("names an issue by the type GitLab gives it", () => {
    expect(
      workItemOption({
        kind: "issue",
        reference: "acme/api#12",
        title: "Cache rates",
        container: "acme/api",
        state: "opened",
        type: "task",
      }).detail,
    ).toBe("Task · acme/api#12 · opened");
  });

  it("names a project by its path and other work by its title", () => {
    expect(
      workItemOption({
        kind: "project",
        reference: "acme/payments/ledger",
        title: "ledger",
        container: "acme/payments/ledger",
        state: null,
      }),
    ).toEqual({ value: "acme/payments/ledger", label: "acme/payments/ledger", detail: "Project" });
    expect(
      workItemOption({
        kind: "merge_request",
        reference: "acme/api!3",
        title: null,
        container: "acme/api",
        state: "merged",
      }),
    ).toEqual({ value: "acme/api!3", label: "acme/api!3", detail: "Merge request · merged" });
  });
});
