import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { nextTask, rememberOrder } from "../waiting/order";
import { Shortcuts } from "./Shortcuts";

function renderAt(path: string) {
  const router = createMemoryRouter(
    [
      {
        path: "*",
        element: (
          <main>
            <Shortcuts paths={new Set(["/reviews"])} />
            <button type="button">Reject</button>
            <button type="button">Approve the exception</button>
          </main>
        ),
      },
    ],
    { initialEntries: [path] },
  );
  render(<RouterProvider router={router} />);
  return router;
}

describe("approve and next", () => {
  afterEach(() => {
    sessionStorage.clear();
  });

  it("moves focus to the Approve button without pressing it", async () => {
    const user = userEvent.setup();
    renderAt("/exceptions/3");

    await user.keyboard("a");

    expect(screen.getByRole("button", { name: "Approve the exception" })).toHaveFocus();
  });

  it("follows the Inbox order to the next task, then back to the Inbox", () => {
    rememberOrder(["/exceptions/3", "/timesheets?open=9", "/governance/changes/4"]);

    expect(nextTask("/exceptions/3")).toBe("/timesheets?open=9");
    expect(nextTask("/timesheets?open=9")).toBe("/governance/changes/4");
    expect(nextTask("/governance/changes/4")).toBeNull();
    expect(nextTask("/somewhere-else")).toBe("/exceptions/3");
  });
});
