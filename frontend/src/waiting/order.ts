/** The Inbox's order, kept for this tab so `n` on a task page opens the next one. */
const ORDER_KEY = "baluarte.inbox-order";

export function rememberOrder(hrefs: readonly string[]): void {
  try {
    sessionStorage.setItem(ORDER_KEY, JSON.stringify(hrefs));
  } catch {
    // Storage can be full or off; `n` then goes back to the Inbox.
  }
}

function remembered(): string[] {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(ORDER_KEY) ?? "[]");
    return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

/** The task after the one at `here` (path and query), or null to go back to the Inbox. */
export function nextTask(here: string): string | null {
  const order = remembered();
  const path = here.split("?")[0];
  const at = order.findIndex((href) => href.split("?")[0] === path);
  return at === -1 ? (order[0] ?? null) : (order[at + 1] ?? null);
}
