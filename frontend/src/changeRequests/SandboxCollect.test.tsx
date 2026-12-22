import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetEnvironment } from "../api/sandbox";
import { json, mockApi } from "../test/api";
import { SandboxCollect } from "./SandboxCollect";

vi.mock("./RequestActions", async (original) => ({
  ...(await original<typeof import("./RequestActions")>()),
  useCsrf: () => "csrf",
}));

describe("collect again", () => {
  beforeEach(() => {
    resetEnvironment();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    resetEnvironment();
  });

  it("is not offered outside the sandbox", async () => {
    mockApi({ "GET /api/v1/health": () => json({ status: "ok", environment: "live" }) });
    const { container } = render(<SandboxCollect onCollected={() => undefined} />);
    await act(async () => {
      await Promise.resolve();
    });
    expect(container).toBeEmptyDOMElement();
  });

  it("collects, then refreshes the requests while evaluation runs", async () => {
    const posted = vi.fn(() => json({ job_ids: [1, 2, 3, 4] }, 202));
    mockApi({
      "GET /api/v1/health": () => json({ status: "ok", environment: "sandbox" }),
      "POST /api/v1/change-requests/sandbox-collect": posted,
    });
    const onCollected = vi.fn();
    render(<SandboxCollect onCollected={onCollected} />);
    const button = await screen.findByRole("button", { name: "Collect again" });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(button);
    expect(await screen.findByRole("status")).toHaveTextContent("marked done within a minute");
    expect(posted).toHaveBeenCalledOnce();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000 * 20);
    });
    expect(onCollected).toHaveBeenCalledTimes(12);
  });
});
