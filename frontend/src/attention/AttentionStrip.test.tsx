import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "../auth/session";
import { analyst, json, mockApi, type Call } from "../test/api";
import { AttentionStrip, ROTATE_MS } from "./AttentionStrip";
import { visibleMessages, type AttentionMessage } from "./messages";

const user: CurrentUser = { ...analyst, development_mode: true, builtin_admin_enabled: true };
const ACKS = "GET /api/v1/attention/acknowledgements";

function api(items: unknown[] = []): Call[] {
  return mockApi({
    [ACKS]: () => json({ items }),
    "PUT /api/v1/attention/acknowledgements/builtin_admin": () =>
      json({ key: "builtin_admin", level: 1, until: "2030-01-01T00:00:00Z" }),
  });
}

function renderStrip() {
  render(
    <MemoryRouter>
      <AttentionStrip user={user} />
    </MemoryRouter>,
  );
  return screen.getByRole("region", { name: "Needs your attention" });
}

describe("attention strip", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("shows the most urgent message first and moves on every 10 seconds, in a loop", async () => {
    api();
    const strip = renderStrip();

    expect(strip).toHaveTextContent("The built-in admin account is enabled.");
    expect(strip).toHaveTextContent("1 of 2");
    await act(() => vi.advanceTimersByTimeAsync(ROTATE_MS));
    expect(strip).toHaveTextContent("Development mode.");
    expect(strip).toHaveTextContent("2 of 2");
    await act(() => vi.advanceTimersByTimeAsync(ROTATE_MS));
    expect(strip).toHaveTextContent("The built-in admin account is enabled.");
  });

  it("steps back and forth by hand and holds still while the pointer is on it", async () => {
    api();
    const strip = renderStrip();

    fireEvent.click(screen.getByRole("button", { name: "Previous message" }));
    expect(strip).toHaveTextContent("Development mode.");
    fireEvent.click(screen.getByRole("button", { name: "Next message" }));
    expect(strip).toHaveTextContent("The built-in admin account is enabled.");
    fireEvent.pointerEnter(strip);
    await act(() => vi.advanceTimersByTimeAsync(3 * ROTATE_MS));
    expect(strip).toHaveTextContent("The built-in admin account is enabled.");
  });

  it("hides a message for 2 days for this person", async () => {
    const calls = api();
    const strip = renderStrip();

    fireEvent.click(
      screen.getByRole("button", {
        name: "Hide for 2 days: The built-in admin account is enabled.",
      }),
    );

    expect(strip).toHaveTextContent("Development mode.");
    expect(screen.queryByRole("button", { name: "Next message" })).not.toBeInTheDocument();
    await vi.waitFor(() => {
      const put = calls.find((call) => call.init?.method === "PUT");
      expect(put?.url).toBe("/api/v1/attention/acknowledgements/builtin_admin");
      expect(put?.init?.body).toBe(JSON.stringify({ level: 1 }));
    });
  });

  it("leaves out messages already put aside", async () => {
    api([{ key: "development_mode", level: 1, until: "2999-01-01T00:00:00Z" }]);
    const strip = renderStrip();

    await vi.waitFor(() => {
      expect(strip).not.toHaveTextContent("Development mode.");
    });
    expect(strip).toHaveTextContent("The built-in admin account is enabled.");
  });
});

describe("visible messages", () => {
  const overdue: AttentionMessage = { key: "overdue", level: 2, tone: "danger", text: "late" };
  const info: AttentionMessage = { key: "development_mode", level: 1, tone: "info", text: "dev" };
  const later = "2999-01-01T00:00:00Z";

  it("shows a put-aside message again when it gets worse or the two days are over", () => {
    expect(visibleMessages([overdue], [{ key: "overdue", level: 2, until: later }])).toEqual([]);
    expect(
      visibleMessages([{ ...overdue, level: 3 }], [{ key: "overdue", level: 2, until: later }]),
    ).toHaveLength(1);
    expect(
      visibleMessages([overdue], [{ key: "overdue", level: 2, until: "2000-01-01T00:00:00Z" }]),
    ).toHaveLength(1);
  });

  it("orders danger before warning before information", () => {
    expect(visibleMessages([info, overdue], []).map((message) => message.key)).toEqual([
      "overdue",
      "development_mode",
    ]);
  });
});
