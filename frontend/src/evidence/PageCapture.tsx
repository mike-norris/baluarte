import { useId, useRef, useState, type FormEvent } from "react";

import { uploadPageCapture, type EvidenceItem } from "../api/evidenceItems";

/** Whether this browser can share a tab (not phones, nor older browsers). */
export function canCaptureTabs(): boolean {
  return typeof navigator !== "undefined" && "getDisplayMedia" in (navigator.mediaDevices ?? {});
}

/** One frame of a tab the person picks with the browser's own screen sharing; sharing stops at once. */
async function grabFrame(canvas: HTMLCanvasElement): Promise<string> {
  const stream = await navigator.mediaDevices.getDisplayMedia({
    video: { displaySurface: "browser" },
    audio: false,
    // Chrome: offer other tabs, not Baluarte's own.
    selfBrowserSurface: "exclude",
  } as DisplayMediaStreamOptions);
  try {
    const [track] = stream.getVideoTracks();
    const video = document.createElement("video");
    video.muted = true;
    video.srcObject = stream;
    await video.play();
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d")?.drawImage(video, 0, 0);
    video.srcObject = null;
    // Chrome names a shared tab by its title.
    return track?.label ?? "";
  } finally {
    stream.getTracks().forEach((track) => {
      track.stop();
    });
  }
}

function pngOf(canvas: HTMLCanvasElement): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("The capture could not be read."));
    }, "image/png");
  });
}

/**
 * Captures one frame of a browser tab for a draft file item, with the address the person
 * confirms. Weaker than a snapshot: it shows one moment, and Baluarte can't prove the address.
 */
export function PageCapture({
  item,
  csrf,
  onCaptured,
}: {
  item: EvidenceItem;
  csrf: string;
  onCaptured: (item: EvidenceItem) => void;
}) {
  const id = useId();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [grabbed, setGrabbed] = useState(false);
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function choose() {
    if (!canvas.current) return;
    setError(null);
    try {
      setTitle(await grabFrame(canvas.current));
      setGrabbed(true);
      setConfirmed(false);
    } catch (failure) {
      // Cancelling the browser's picker is not an error worth showing.
      if (!(failure instanceof DOMException && failure.name === "NotAllowedError")) {
        setError("The tab could not be captured. Try again, or upload a screenshot instead.");
      }
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!canvas.current) return;
    setBusy(true);
    setError(null);
    try {
      const image = await pngOf(canvas.current);
      onCaptured(await uploadPageCapture(item.id, image, { url: url.trim(), title }, csrf));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The capture could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      aria-labelledby={`${id}-title`}
      className="border rounded p-3 mb-3 stack-2"
      onSubmit={(event) => void save(event)}
    >
      <h3 id={`${id}-title`} className="h4 mb-0">
        Capture a browser tab
      </h3>
      <p className="text-secondary small mb-0">
        Open the page in another tab first. Your browser asks which tab to share; Baluarte keeps one
        picture of it and stops sharing at once. Then confirm the page&apos;s address. A capture
        shows one moment, so for settings Baluarte reads, a snapshot is stronger evidence.
      </p>
      <div>
        <button type="button" className="btn" onClick={() => void choose()}>
          {grabbed ? "Capture again" : "Choose a tab to capture"}
        </button>
      </div>
      <canvas
        ref={canvas}
        aria-label="The captured tab"
        className={grabbed ? "border w-100 h-auto" : "d-none"}
      />
      {grabbed && (
        <>
          <label className="form-label">
            The page&apos;s address
            <input
              className="form-control mt-1"
              type="url"
              required
              placeholder="https://"
              value={url}
              onChange={(event) => {
                setUrl(event.target.value);
              }}
            />
          </label>
          <label className="form-label">
            The page&apos;s title
            <input
              className="form-control mt-1"
              maxLength={200}
              value={title}
              onChange={(event) => {
                setTitle(event.target.value);
              }}
            />
          </label>
          <label className="form-check">
            <input
              type="checkbox"
              className="form-check-input"
              checked={confirmed}
              onChange={(event) => {
                setConfirmed(event.target.checked);
              }}
            />
            <span className="form-check-label">
              I confirm this picture shows the page at this address
            </span>
          </label>
        </>
      )}
      {error && (
        <p role="alert" className="text-danger mb-0">
          {error}
        </p>
      )}
      {grabbed && (
        <div>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={busy || !confirmed || !/^https?:\/\/\S+$/.test(url.trim())}
          >
            Save capture
          </button>
        </div>
      )}
    </form>
  );
}
