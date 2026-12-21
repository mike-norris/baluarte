import type { ReactNode } from "react";
import { Link } from "react-router";

import { CapabilityGate } from "../ui/CapabilityGate";

interface ControlSectionProps {
  title: string;
  /** A link to add to the section for people with the permission; none when null. */
  add: { to: string; label: string; permission: string } | null;
  children: ReactNode;
}

/** A card on an own control's page: a heading, an optional link to add to it, and its body. */
export function ControlSection({ title, add, children }: ControlSectionProps) {
  return (
    <div className="card mb-3">
      <div className="card-body">
        <div className="d-flex flex-wrap gap-2 align-items-center mb-2">
          <h2 className="card-title mb-0 me-auto">{title}</h2>
          {add && (
            <CapabilityGate capability="write" permission={add.permission} fallback={<></>}>
              <Link className="btn btn-sm" to={add.to}>
                {add.label}
              </Link>
            </CapabilityGate>
          )}
        </div>
        {children}
      </div>
    </div>
  );
}
