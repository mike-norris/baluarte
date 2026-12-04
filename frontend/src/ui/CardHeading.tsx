import type { ReactNode } from "react";

/** A card's heading with what acts on it (a filter, its one action) on the right. */
export function CardHeading({
  id,
  title,
  children,
}: {
  id: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
      <h2 id={id} className="card-title mb-0">
        {title}
      </h2>
      {children && <div className="d-flex flex-wrap align-items-center gap-3">{children}</div>}
    </div>
  );
}
