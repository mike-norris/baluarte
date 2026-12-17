import { IconHelp } from "@tabler/icons-react";
import { useState } from "react";
import { Link, useLocation } from "react-router";

import { Offcanvas } from "../ui/Offcanvas";
import { CloseHelp } from "./ShowMe";
import { helpTopicFor } from "./topics";
import { Icon } from "../ui/Icon";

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
        <Icon icon={IconHelp} size="md" />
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
        <Icon icon={IconHelp} size="md" />
      </button>
      <Offcanvas open={open} title={`Help: ${topic.title}`} wide onClose={close}>
        <p className="text-secondary">{topic.summary}</p>
        <CloseHelp.Provider value={close}>
          <div className="help-topic">{topic.body}</div>
        </CloseHelp.Provider>
        <Link to={`/help/${topic.slug}`} className="btn mt-3" onClick={close}>
          Open in the guide
        </Link>
      </Offcanvas>
    </>
  );
}
