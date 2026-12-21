import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { EvidenceItem } from "../api/evidenceItems";
import { PageCapture, canCaptureTabs } from "./PageCapture";

const item = { id: 7, title: "Push rules" } as EvidenceItem;

function share(label = "Repository settings · ops") {
  const stop = vi.fn();
  const track = { label, stop };
  const getDisplayMedia = vi.fn(() =>
    Promise.resolve({ getVideoTracks: () => [track], getTracks: () => [track] }),
  );
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getDisplayMedia },
  });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (callback) {
    callback(new Blob(["\x89PNG"], { type: "image/png" }));
  });
  return { getDisplayMedia, stop };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "mediaDevices");
});

describe("PageCapture", () => {
  it("captures one frame, stops sharing, and saves it with the confirmed address", async () => {
    const user = userEvent.setup();
    const { getDisplayMedia, stop } = share();
    const fetch = vi.fn(() => Promise.resolve(new Response(JSON.stringify(item), { status: 200 })));
    vi.stubGlobal("fetch", fetch);
    const onCaptured = vi.fn();
    render(<PageCapture item={item} csrf="csrf" onCaptured={onCaptured} />);

    expect(canCaptureTabs()).toBe(true);
    await user.click(screen.getByRole("button", { name: "Choose a tab to capture" }));
    expect(getDisplayMedia).toHaveBeenCalledOnce();
    expect(stop).toHaveBeenCalled();
    expect(screen.getByLabelText("The page's title")).toHaveValue("Repository settings · ops");

    const save = screen.getByRole("button", { name: "Save capture" });
    await user.type(screen.getByLabelText("The page's address"), "https://gitlab.example.com/ops");
    expect(save).toBeDisabled();
    await user.click(screen.getByLabelText(/I confirm this picture shows the page/));
    await user.click(save);

    expect(onCaptured).toHaveBeenCalledWith(item);
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe(
      "/api/v1/evidence-items/7/capture?page_url=https%3A%2F%2Fgitlab.example.com%2Fops&page_title=Repository+settings+%C2%B7+ops",
    );
    expect(init.method).toBe("PUT");
  });

  it("says nothing when the person cancels the browser's picker", async () => {
    const user = userEvent.setup();
    const { getDisplayMedia } = share();
    getDisplayMedia.mockRejectedValueOnce(new DOMException("cancelled", "NotAllowedError"));
    render(<PageCapture item={item} csrf="csrf" onCaptured={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: "Choose a tab to capture" }));

    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save capture" })).toBeNull();
  });

  it("is not offered where the browser can't share a tab", () => {
    expect(canCaptureTabs()).toBe(false);
  });
});
