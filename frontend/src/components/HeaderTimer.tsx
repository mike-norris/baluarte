import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router";

import { duration, getTimer } from "../api/timecapture";
import { useLoad } from "../api/useLoad";

/** A running timer, kept in the header on every page; nothing when none runs or it can't be read. */
export function HeaderTimer() {
  const { pathname } = useLocation();
  // Read again on each page, so stopping it on My time clears it here.
  const found = useLoad(`header-timer@${pathname}`, (signal) => getTimer(signal));
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => {
      setNow(Date.now());
    }, 30_000);
    return () => {
      window.clearInterval(id);
    };
  }, []);
  const timer = found.data?.timer;
  if (!timer) return null;
  const minutes = Math.max(0, Math.floor((now - new Date(timer.started_at).getTime()) / 60_000));
  const on = timer.target?.reference ?? timer.category;
  return (
    <Link
      to="/my-time"
      className="btn btn-sm text-nowrap"
      aria-label={`Timer running: ${duration(minutes)} on ${on}. Open My time`}
    >
      <span className="status-dot status-dot-animated bg-success me-2" aria-hidden="true" />
      {duration(minutes)}
    </Link>
  );
}
