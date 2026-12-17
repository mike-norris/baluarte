import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import { Dialog } from "../ui/Dialog";
import { nextTask } from "../waiting/order";
import { WAITING_PATH } from "../waiting/path";
import { JUMP_SEARCH_ID } from "./JumpSearch";

/** `g` followed by one of these keys opens the page. */
export const goTo: Record<string, { path: string; label: string }> = {
  h: { path: "/", label: "Home" },
  d: { path: "/posture", label: "Posture" },
  r: { path: "/reviews", label: "Inbox" },
  f: { path: "/findings", label: "Findings" },
};

const SEQUENCE_MS = 1500;

/** Typing in a field, or a key with a modifier, is never a shortcut. */
function ignored(event: KeyboardEvent): boolean {
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return true;
  const target = event.target as HTMLElement | null;
  if (!target) return false;
  return (
    target.isContentEditable ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) ||
    target.closest('[role="dialog"]') !== null
  );
}

/** Focus, never press, the page's Approve control, so a decision is still a deliberate Enter. */
function focusApprove(): boolean {
  const control = [...document.querySelectorAll<HTMLElement>("main button, main a")].find(
    (element) =>
      /^approve\b/i.test(
        (element.getAttribute("aria-label") ?? element.textContent ?? "").trim(),
      ) &&
      !(element as HTMLButtonElement).disabled &&
      element.closest("[hidden], details:not([open])") === null,
  );
  if (!control) return false;
  control.focus();
  return true;
}

/** Focus the first link or button of the next (1) or previous (-1) list row. */
function moveRow(step: 1 | -1): boolean {
  const rows = [...document.querySelectorAll<HTMLElement>("[data-keyrow]")].filter(
    (row) => row.querySelector("a, button") !== null,
  );
  if (rows.length === 0) return false;
  const current = document.activeElement?.closest<HTMLElement>("[data-keyrow]") ?? null;
  const at = current ? rows.indexOf(current) : -1;
  let index = at + step;
  if (at === -1) index = step === 1 ? 0 : rows.length - 1;
  const target = rows[index]?.querySelector<HTMLElement>("a, button");
  if (!target) return false;
  target.focus();
  return true;
}

/**
 * Keyboard shortcuts for keyboard users on larger screens: `/` or ⌘K focuses the jump search,
 * `g d`, `g r` and `g f` open pages, `j` and `k` move through a list's rows, and `?` lists them.
 * Off while focus is in a form field.
 */
export function Shortcuts({ paths }: { paths: ReadonlySet<string> }) {
  const navigate = useNavigate();
  const [help, setHelp] = useState(false);
  const pendingG = useRef<number | null>(null);

  useEffect(() => {
    const clear = () => {
      if (pendingG.current !== null) window.clearTimeout(pendingG.current);
      pendingG.current = null;
    };
    const onKey = (event: KeyboardEvent) => {
      // ⌘K or Ctrl+K works from anywhere, even while typing in a field.
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        const input = document.getElementById(JUMP_SEARCH_ID);
        if (input && !event.defaultPrevented) {
          event.preventDefault();
          input.focus();
        }
        return;
      }
      if (ignored(event)) return;
      if (pendingG.current !== null) {
        const target = goTo[event.key];
        clear();
        if (target && paths.has(target.path)) {
          event.preventDefault();
          void navigate(target.path);
        }
        return;
      }
      if (event.key === "g") {
        pendingG.current = window.setTimeout(clear, SEQUENCE_MS);
      } else if (event.key === "/") {
        const input = document.getElementById(JUMP_SEARCH_ID);
        if (input) {
          event.preventDefault();
          input.focus();
        }
      } else if (event.key === "a") {
        if (focusApprove()) event.preventDefault();
      } else if (event.key === "n" && window.location.pathname !== WAITING_PATH) {
        event.preventDefault();
        void navigate(nextTask(window.location.pathname + window.location.search) ?? WAITING_PATH);
      } else if (event.key === "j" || event.key === "k") {
        if (moveRow(event.key === "j" ? 1 : -1)) event.preventDefault();
      } else if (event.key === "?") {
        event.preventDefault();
        setHelp(true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      clear();
    };
  }, [navigate, paths]);

  return (
    <Dialog
      open={help}
      title="Keyboard shortcuts"
      onClose={() => {
        setHelp(false);
      }}
    >
      <p className="text-secondary">Shortcuts are off while you type in a field.</p>
      <dl className="d-grid cols-dl row-gap-2 mb-0">
        <dt>
          <kbd>⌘K</kbd>, <kbd>Ctrl</kbd>+<kbd>K</kbd> or <kbd>/</kbd>
        </dt>
        <dd className="mb-0">Jump to a project, record or page, or start an action</dd>
        {Object.entries(goTo)
          .filter(([, target]) => paths.has(target.path))
          .map(([key, target]) => (
            <div key={key} className="d-contents">
              <dt>
                <kbd>g</kbd> then <kbd>{key}</kbd>
              </dt>
              <dd className="mb-0">{`Open ${target.label.toLowerCase()}`}</dd>
            </div>
          ))}
        <dt>
          <kbd>j</kbd> and <kbd>k</kbd>
        </dt>
        <dd className="mb-0">
          Next or previous row in a list, such as the Inbox; <kbd>Enter</kbd> opens or acts on it
        </dd>
        <dt>
          <kbd>a</kbd>
        </dt>
        <dd className="mb-0">On a task, move to its Approve button; press Enter to approve</dd>
        <dt>
          <kbd>n</kbd>
        </dt>
        <dd className="mb-0">Open your next task from the Inbox</dd>
        <dt>
          <kbd>?</kbd>
        </dt>
        <dd className="mb-0">Show these shortcuts</dd>
      </dl>
    </Dialog>
  );
}
