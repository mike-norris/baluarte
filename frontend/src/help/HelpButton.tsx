import { IconHelp } from "@tabler/icons-react";
import { useState } from "react";
import { Link, useLocation } from "react-router";

import { Offcanvas } from "../ui/Offcanvas";
import { CloseHelp } from "./ShowMe";
import { helpTopicFor } from "./topics";

/** The header's help button: this page's topic in a side panel, or the guide's front page. */
export function HelpButton() {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const topic = pathname.startsWith("/help") ? undefined : helpTopicFor(pathname);
  const close = () => {
    setOpen(false);
  };
  if (!topic) {
    return (
      <Link to="/help" className="btn btn-ghost-secondary btn-icon" aria-label="Help" title="Help">
        <IconHelp size={18} aria-hidden="true" />
      </Link>
    );
  }
  return (
    <>
      <button
        type="button"
        className="btn btn-ghost-secondary btn-icon"
        aria-label={`Help: ${topic.title}`}
        title={`Help: ${topic.title}`}
        aria-expanded={open}
        onClick={() => {
          setOpen(true);
        }}
      >
        <IconHelp size={18} aria-hidden="true" />
      </button>
      <Offcanvas
        open={open}
        title={`Help: ${topic.title}`}
        wide
        onClose={() => {
          setOpen(false);
        }}
      >
        <p className="text-secondary">{topic.summary}</p>
        <CloseHelp.Provider value={close}>
          <div className="help-topic">{topic.body}</div>
        </CloseHelp.Provider>
        <Link
          to={`/help/${topic.slug}`}
          className="btn mt-3"
          onClick={() => {
            setOpen(false);
          }}
        >
          Open in the guide
        </Link>
      </Offcanvas>
    </>
  );
}
