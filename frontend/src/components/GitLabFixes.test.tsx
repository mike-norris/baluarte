import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Fix, Fixes } from "../api/gitlabFixes";
import { AuthContext } from "../auth/context";
import { analyst, json, mockApi } from "../test/api";
import { pick } from "../test/pickers";
import { GitLabFixes } from "./GitLabFixes";

const BASE = "/api/v1/time-capture";

function fix(overrides: Partial<Fix>): Fix {
  return {
    key: "missing:2026-12-14",
    kind: "missing_time",
    title: "Log the time missing from 2026-12-14 to 2026-12-20 in GitLab",
    state: "open",
    reference: null,
    url: null,
    work_date: null,
    period_start: "2026-12-14",
    period_end: "2026-12-20",
    minutes: 150,
    shown_minutes: null,
    short_days: ["2026-12-15"],
    labels: [],
    reason: null,
    note: null,
    requested_by: null,
    correction_id: null,
    marked_at: null,
    settled_at: null,
    ...overrides,
  };
}

const correction = fix({
  key: "correction:4",
  kind: "correction",
  title: "Make your time on acme/web#7 on 2026-12-15 2 h",
  reference: "acme/web#7",
  url: "https://gitlab.example.test/acme/web/-/issues/7",
  work_date: "2026-12-15",
  minutes: 120,
  shown_minutes: 90,
  short_days: [],
  note: "The pairing session ran two hours",
  requested_by: "Lead",
  correction_id: 4,
});
const label = fix({
  key: "label:1:issue:8",
  kind: "label",
  title: "Give acme/web#8 a finance label, or its epic",
  reference: "acme/web#8",
  minutes: 45,
  reason: "no_epic",
  labels: ["frontend"],
  short_days: [],
  state: "reopened",
});

function list(own: boolean, items: Fix[]): Fixes {
  return { person_id: 5, person: "Dev One", own, items };
}

function wrap(children: ReactNode) {
  const auth = {
    session: { status: "signed_in" as const, user: analyst },
    refresh: () => Promise.resolve(),
    signOut: () => Promise.resolve(),
  };
  return <AuthContext.Provider value={auth}>{children}</AuthContext.Provider>;
}

describe("Fix in GitLab", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists the person's own items and marks one done in GitLab", async () => {
    const calls = mockApi({
      [`GET ${BASE}/gitlab-fixes`]: () => json(list(true, [correction, fix({}), label])),
      [`POST ${BASE}/gitlab-fixes/done`]: () =>
        json(list(true, [{ ...correction, state: "checking" }])),
    });
    const changed = vi.fn();
    const user = userEvent.setup();
    render(wrap(<GitLabFixes csrf="t" version={0} onChanged={changed} />));

    expect(await screen.findByRole("heading", { name: "Fix in GitLab" })).toBeInTheDocument();
    expect(screen.getByText("GitLab shows 1 h 30 min; it should show 2 h.")).toBeInTheDocument();
    expect(screen.getByText("Lead: The pairing session ran two hours")).toBeInTheDocument();
    expect(
      screen.getByText("2 h 30 min short of the schedule, on 2026-12-15."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "It has no finance label and no epic. 45 min logged on it; labels: frontend.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Not confirmed")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Open in GitLab ↗" })[0]).toHaveAttribute(
      "href",
      correction.url,
    );
    expect(screen.queryByRole("button", { name: /^Withdraw/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: `Done in GitLab: ${correction.title}` }));
    const done = calls.find((call) => call.url.endsWith("/gitlab-fixes/done"));
    expect(JSON.parse(String(done?.init?.body))).toEqual({ key: "correction:4" });
    expect(changed).toHaveBeenCalledWith("Checking: Baluarte is reading GitLab again.");
  });

  it("shows nothing to a person with nothing to fix", async () => {
    const calls = mockApi({ [`GET ${BASE}/gitlab-fixes`]: () => json(list(true, [])) });
    const { container } = render(wrap(<GitLabFixes csrf="t" version={0} onChanged={vi.fn()} />));
    await vi.waitFor(() => {
      expect(calls).toHaveLength(1);
    });
    expect(container).toBeEmptyDOMElement();
  });

  it("lets an approver ask for a correction and withdraw one, but not mark items done", async () => {
    const calls = mockApi({
      [`GET ${BASE}/gitlab-fixes?person_id=5`]: () => json(list(false, [correction])),
      [`POST ${BASE}/gitlab-corrections?person_id=5`]: () => json(list(false, [correction]), 201),
      [`POST ${BASE}/gitlab-corrections/4/withdraw?person_id=5`]: () => json(list(false, [])),
      "GET /api/v1/work-items?*": () =>
        json({
          items: [
            {
              kind: "issue",
              reference: "acme/web#9",
              title: "Payment retries",
              container: "acme/web",
              state: "opened",
              type: "Task",
            },
          ],
        }),
    });
    const changed = vi.fn();
    const user = userEvent.setup();
    render(wrap(<GitLabFixes csrf="t" personId={5} version={0} onChanged={changed} />));

    expect(
      await screen.findByText(/What Dev One still has to change in GitLab/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Done in GitLab/ })).not.toBeInTheDocument();

    await pick(
      user,
      "Issue or merge request",
      "payment",
      "Payment retries Task · acme/web#9 · opened",
    );
    await user.type(screen.getByLabelText("Day"), "2026-12-16");
    await user.click(screen.getByLabelText("Remove the time"));
    await user.type(screen.getByLabelText("Why"), "Logged on the wrong issue");
    await user.click(screen.getByRole("button", { name: "Ask for the correction" }));
    const asked = calls.find((call) => call.url.endsWith("/gitlab-corrections?person_id=5"));
    expect(JSON.parse(String(asked?.init?.body))).toEqual({
      reference: "acme/web#9",
      work_date: "2026-12-16",
      minutes: 0,
      note: "Logged on the wrong issue",
    });

    await user.click(screen.getByRole("button", { name: `Withdraw: ${correction.title}` }));
    expect(changed).toHaveBeenLastCalledWith("The correction was withdrawn.");
  });
});
