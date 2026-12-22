import { IconCircleCheck } from "@tabler/icons-react";
import { useState } from "react";
import { Link } from "react-router";

import {
  getChangeRequests,
  getIssueWrites,
  issueProvider,
  kindLabels,
  type ChangeRequest,
  type RequestKind,
  type RequestPlace,
} from "../api/changeRequests";
import { providerLabels } from "../api/connections";
import { useKeptLoad, useLoad } from "../api/useLoad";
import { currentProvider } from "../api/workspace";
import {
  CAN_SEND,
  IssueWritesContext,
  RequestActions,
  savedText,
} from "../changeRequests/RequestActions";
import { SandboxCollect } from "../changeRequests/SandboxCollect";
import { SavedRequests } from "../changeRequests/SavedRequests";
import { ErrorMessage } from "../components/ErrorMessage";
import { SeverityBadge } from "../findings/badges";
import { plural } from "../plural";
import { CapabilityGate, LARGER_SCREEN } from "../ui/CapabilityGate";
import { EmptyState } from "../ui/EmptyState";
import { ExternalLink } from "../ui/ExternalLink";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
});

export function formatDay(day: string): string {
  return dayFormat.format(new Date(`${day}T00:00:00Z`));
}

/** Places shown before the rest fold away. */
const SHOWN = 5;

const sections: { kind: RequestKind; title: string; intro: string }[] = [
  {
    kind: "setting",
    title: "Changes to ask for",
    intro: "Each clears its findings once the next collection shows it was made.",
  },
  {
    kind: "past_activity",
    title: "Past activity",
    intro:
      "Changes that already happened. Their findings clear by themselves as the changes leave " +
      "the rule's window; an exception can cover them until then. Ask for the setting that stops " +
      "new ones.",
  },
  {
    kind: "not_a_problem",
    title: "Not a problem",
    intro: "Nothing to ask for.",
  },
];

function PlaceRow({ place }: { place: RequestPlace }) {
  return (
    <li className="mb-2">
      {place.url ? <ExternalLink href={place.url}>{place.label}</ExternalLink> : place.label}
      {place.clears_on && (
        <span className="text-secondary">{` · clears ${formatDay(place.clears_on)}`}</span>
      )}
      <span className="text-secondary">
        {" · "}
        {place.finding_ids.map((id, index) => (
          <span key={id}>
            {index > 0 && ", "}
            <Link to={`/findings/${String(id)}`} className="tap">{`finding ${String(id)}`}</Link>
          </span>
        ))}
      </span>
      {place.detail && <span className="d-block small text-secondary">{place.detail}</span>}
    </li>
  );
}

function PlaceList({ places, className }: { places: RequestPlace[]; className: string }) {
  return (
    <ul className={`list-unstyled ${className}`}>
      {places.map((place) => (
        <PlaceRow key={place.label} place={place} />
      ))}
    </ul>
  );
}

function RequestCard({ request, onChanged }: { request: ChangeRequest; onChanged: () => void }) {
  const shown = request.places.slice(0, SHOWN);
  const folded = request.places.slice(SHOWN);
  const places = request.places.length;
  return (
    <article className="card mb-3" aria-labelledby={`request-${request.key}`}>
      <div className="card-body">
        <div className="d-flex flex-wrap align-items-start gap-2 mb-2">
          <SeverityBadge severity={request.severity} />
          <h3 id={`request-${request.key}`} className="card-title mb-0 flex-fill">
            {request.change}
          </h3>
        </div>
        <dl className="row mb-2 small">
          <dt className="col-sm-3">Who</dt>
          <dd className="col-sm-9">{request.who_text}</dd>
          <dt className="col-sm-3">Clears</dt>
          <dd className="col-sm-9">
            {plural(request.finding_count, "finding")}
            {places > 1 && ` in ${String(places)} places`}
            {request.clears_on && ` by ${formatDay(request.clears_on)}`}
            <span className="text-secondary">{` · ${kindLabels[request.kind]}`}</span>
          </dd>
          {request.saved && (
            <>
              <dt className="col-sm-3">Request</dt>
              <dd className="col-sm-9">
                {`Request ${String(request.saved.id)}: ${savedText(
                  request.saved.state,
                  request.saved.sent_via,
                  request.saved.sent_at,
                )}`}
              </dd>
            </>
          )}
        </dl>
        <PlaceList places={shown} className="mb-0" />
        {folded.length > 0 && (
          <details>
            <summary className="tap">{`${String(folded.length)} more`}</summary>
            <PlaceList places={folded} className="mt-2 mb-0" />
          </details>
        )}
        {request.baluarte_fix && (
          <p className="mb-0 mt-2">
            Baluarte can make this change itself: <Link to="/fixes">plan a fix</Link>.
          </p>
        )}
        {request.kind !== "not_a_problem" && (
          <RequestActions
            changeKey={request.key}
            saved={request.saved && { ...request.saved, kind: request.kind }}
            newFindings={request.saved?.new_findings ?? 0}
            onChanged={onChanged}
          />
        )}
      </div>
    </article>
  );
}

/** Open findings as the changes that clear them: what, who and where (ADR-0030). */
export function ChangeRequestsPage() {
  const [version, setVersion] = useState(0);
  const changed = () => {
    setVersion((current) => current + 1);
  };
  const issues = useLoad("change-request-issues", (signal) => getIssueWrites(signal));
  const loaded = useKeptLoad("change-requests", version, (signal) => getChangeRequests(signal));
  const provider = providerLabels[currentProvider()] ?? "GitLab";
  const items = loaded.data?.items ?? [];
  const asks = items.filter((request) => request.kind !== "not_a_problem");
  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Changes to request"
        subtitle={`Open findings grouped by the one change in ${provider} that clears them, with who makes it and where.`}
      />
      {loaded.error && <ErrorMessage error={loaded.error} retry={loaded.retry} />}
      {loaded.loading && <Loading />}
      {loaded.data && (
        <IssueWritesContext value={issues.data ?? null}>
          <p>
            {asks.length === 0
              ? "No changes to ask for."
              : `${plural(asks.length, "change")} would clear ${plural(
                  asks.reduce((total, request) => total + request.finding_count, 0),
                  "open finding",
                )}.`}
            {loaded.data.cannot_tell > 0 && (
              <>
                {" "}
                <Link to="/findings?state=open&outcome=unknown">
                  {plural(loaded.data.cannot_tell, "finding")}
                </Link>{" "}
                cannot be judged yet, so there is nothing to ask for them.
              </>
            )}
          </p>
          <CapabilityGate
            capability="write"
            permission={CAN_SEND}
            fallback={
              <p className="text-secondary small">{`Saving and sending requests: ${LARGER_SCREEN.toLowerCase()}`}</p>
            }
          >
            {null}
          </CapabilityGate>
          {items.length === 0 && (
            <EmptyState title="Nothing to request" icon={IconCircleCheck}>
              Every open finding is either passing or waiting to be judged.
            </EmptyState>
          )}
          {sections.map((section) => {
            const inSection = items.filter((request) => request.kind === section.kind);
            if (inSection.length === 0) return null;
            return (
              <section key={section.kind} aria-labelledby={`section-${section.kind}`}>
                <h2 id={`section-${section.kind}`} className="h3 mt-4">
                  {section.title}
                </h2>
                <p className="text-secondary">{section.intro}</p>
                {inSection.map((request) => (
                  <RequestCard key={request.key} request={request} onChanged={changed} />
                ))}
              </section>
            );
          })}
          {issues.data && !issues.data.available && (
            <CapabilityGate capability="write" permission={CAN_SEND} fallback={<></>}>
              <p className="text-secondary small mt-4">{`${issueProvider(issues.data)} issues: ${issues.data.reason ?? ""}`}</p>
            </CapabilityGate>
          )}
          <SavedRequests version={version} onChanged={changed} />
          <CapabilityGate capability="write" permission={CAN_SEND} fallback={<></>}>
            <SandboxCollect onCollected={changed} />
          </CapabilityGate>
        </IssueWritesContext>
      )}
    </section>
  );
}
