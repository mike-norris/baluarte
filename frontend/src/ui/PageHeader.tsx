import type { ReactNode } from "react";
import { Link, useInRouterContext, useLocation } from "react-router";

import { helpTopicFor } from "../help/topics";
import { areaOf } from "../navigation";

interface PageHeaderProps {
  title: ReactNode;
  /** A back link above the title; plain text shows only on pages outside every area. */
  pretitle?: ReactNode;
  /** One line under the title. */
  subtitle?: ReactNode;
  /** Badges beside the title, such as a plan's state. */
  status?: ReactNode;
  /** Buttons and links on the right; they wrap under the title on narrow screens. */
  actions?: ReactNode;
}

/** A page's heading row. The title is the page's only level-1 heading, `#page-title`. */
export function PageHeader({ title, pretitle, subtitle, status, actions }: PageHeaderProps) {
  return (
    <div className="page-header d-print-none mt-0 mb-3">
      <div className="row g-2 align-items-center">
        <div className="col">
          <Pretitle fallback={pretitle} />
          <div className="d-flex flex-wrap align-items-center gap-2">
            <h1 id="page-title" className="page-title">
              {title}
            </h1>
            {status}
          </div>
          {subtitle && (
            <p className="text-secondary mt-1 mb-0">
              {subtitle} <HelpLink />
            </p>
          )}
        </div>
        {actions && (
          <div className="col-12 col-md-auto ms-md-auto">
            <div className="btn-list">{actions}</div>
          </div>
        )}
      </div>
    </div>
  );
}

/** The page's area above its title; a back link given as the caption stays. */
function Pretitle({ fallback }: { fallback: ReactNode }) {
  const routed = useInRouterContext();
  if (routed && (fallback === undefined || typeof fallback === "string")) {
    return <AreaPretitle fallback={fallback} />;
  }
  return <PretitleText caption={fallback} />;
}

function AreaPretitle({ fallback }: { fallback: string | undefined }) {
  const { pathname } = useLocation();
  return <PretitleText caption={areaOf(pathname) ?? fallback} />;
}

function PretitleText({ caption }: { caption: ReactNode }) {
  return caption ? <div className="page-pretitle">{caption}</div> : null;
}

/** The page's help topic, after its one-line subtitle: the rest of the story lives there. */
function HelpLink() {
  return useInRouterContext() ? <TopicLink /> : null;
}

function TopicLink() {
  const { pathname } = useLocation();
  const topic = pathname.startsWith("/help") ? undefined : helpTopicFor(pathname);
  if (!topic) return null;
  return (
    <Link to={`/help/${topic.slug}`} className="text-nowrap">
      More in help<span className="visually-hidden">: {topic.title}</span>
    </Link>
  );
}
