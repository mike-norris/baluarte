import { createContext, useContext, useEffect, type ReactNode } from "react";
import { Link, useLocation } from "react-router";

/** Closes the help side panel; nothing on the full guide page. */
export const CloseHelp = createContext<() => void>(() => undefined);

const HIGHLIGHT_MS = 3000;

/** A help link that opens the page and points at the control it describes (data-help). */
export function ShowMe({
  to,
  target,
  children,
}: {
  to: string;
  target: string;
  children: ReactNode;
}) {
  const close = useContext(CloseHelp);
  return (
    <Link to={to} state={{ showMe: target }} onClick={close}>
      {children}
    </Link>
  );
}

/** Highlights the control a "Show me" link named, once the page it opened has rendered. */
export function ShowMeHighlighter() {
  const location = useLocation();
  const target = (location.state as { showMe?: unknown } | null)?.showMe;
  useEffect(() => {
    if (typeof target !== "string") return;
    let element: HTMLElement | null = null;
    let tries = 0;
    let removal: number | undefined;
    // The page may still be loading its data; look again for a few seconds.
    const look = window.setInterval(() => {
      element = document.querySelector<HTMLElement>(`[data-help="${CSS.escape(target)}"]`);
      tries += 1;
      if (!element && tries < 20) return;
      window.clearInterval(look);
      if (!element) return;
      element.classList.add("help-highlight");
      element.scrollIntoView?.({ block: "center" });
      removal = window.setTimeout(() => element?.classList.remove("help-highlight"), HIGHLIGHT_MS);
    }, 150);
    return () => {
      window.clearInterval(look);
      window.clearTimeout(removal);
      element?.classList.remove("help-highlight");
    };
  }, [location.key, target]);
  return null;
}
