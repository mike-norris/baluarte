import { useState } from "react";
import { Link } from "react-router";

import { CLASSIFIED_BY, treatmentLabel } from "../api/classifications";
import {
  REASONS,
  getCosts,
  monthOf,
  type CostLine,
  type CostState,
  type CostTotals,
} from "../api/costs";
import { plain } from "../api/finance";
import { CLASSIFIED, SOURCES as LABEL_SOURCES } from "../api/labelMaps";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { cardClass } from "../settings/parts";
import { Badge, type Tone } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

const STATES: Record<CostState, { label: string; tone: Tone }> = {
  actual: { label: "Actual", tone: "success" },
  provisional: { label: "Provisional", tone: "warning" },
  unpriced: { label: "Unpriced", tone: "danger" },
};

function Summary({ totals, currency }: { totals: CostTotals; currency: string }) {
  const unpriced = Object.entries(totals.unpriced_reasons);
  return (
    <dl className="row mb-0">
      <dt className="col-sm-4">Hours</dt>
      <dd className="col-sm-8">{plain(totals.hours)}</dd>
      <dt className="col-sm-4">Actual</dt>
      <dd className="col-sm-8">
        {plain(totals.actual)} {currency}: CapEx {plain(totals.capex)}, OpEx {plain(totals.opex)}
      </dd>
      <dt className="col-sm-4">Provisional</dt>
      <dd className="col-sm-8">
        {plain(totals.provisional)} {currency}, classification pending
      </dd>
      <dt className="col-sm-4">Unpriced</dt>
      <dd className="col-sm-8">
        {plain(totals.unpriced_hours)} h
        {unpriced.length > 0 &&
          ` (${unpriced
            .map(
              ([reason, count]) =>
                `${String(count)} lines: ${REASONS[reason as keyof typeof REASONS]}`,
            )
            .join("; ")})`}
      </dd>
    </dl>
  );
}

/** A line's treatment and what classified it, or why it is pending. */
function classificationText(line: CostLine): string {
  if (!line.classification) {
    if (line.label_source && !CLASSIFIED.includes(line.label_source)) {
      return `Pending (${LABEL_SOURCES[line.label_source].toLowerCase()})`;
    }
    return "Pending";
  }
  const treatment = treatmentLabel(line.classification, line.capex_percent);
  if (!line.classified_by) return treatment;
  const labels =
    line.labels.length && line.classified_by.endsWith("label") ? `: ${line.labels.join(", ")}` : "";
  return `${treatment} (by ${CLASSIFIED_BY[line.classified_by]}${labels})`;
}

/** Approved time priced and classified. Finance only. */
export function CostsPage() {
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const { since, until } = monthOf(`${month}-01`);
  const found = useLoad(`costs-${since}`, (signal) => getCosts(since, until, signal));

  return (
    <div className="stack-3">
      <PageHeader
        title="Labor cost"
        subtitle="Approved time priced at each person's rate, as CapEx and OpEx. Finance only."
      />
      <label className="fw-medium">
        Month
        <input
          type="month"
          value={month}
          onChange={(event) => {
            if (event.currentTarget.value) setMonth(event.currentTarget.value);
          }}
          className="form-control mt-1"
          style={{ maxWidth: "12rem" }}
        />
      </label>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Calculating costs…" rows={4} />
      ) : (
        <>
          <section aria-labelledby="totals-title" className={cardClass}>
            <h2 id="totals-title" className="card-title">
              {found.data.since} to {found.data.until}
            </h2>
            {found.data.reporting_currency === null && (
              <p className="text-danger-emphasis">
                No reporting currency is set, so nothing can be priced. Set one on the Rates page.
              </p>
            )}
            {found.data.closed_through !== null &&
              found.data.until <= found.data.closed_through && (
                <p className="text-secondary">
                  This month is closed. These figures are worked out from today's records; the
                  figures it closed with, and any adjustments, are on{" "}
                  <Link to="/closing">Closing</Link>.
                </p>
              )}
            <Summary totals={found.data.totals} currency={found.data.reporting_currency ?? ""} />
            <p className="text-secondary mt-2 mb-0">
              Only approved timesheets are priced. Leave ({plain(found.data.leave_hours)} h) is not
              priced.
            </p>
          </section>
          <section aria-labelledby="people-title" className={cardClass}>
            <h2 id="people-title" className="card-title">
              By person
            </h2>
            {found.data.people.length === 0 ? (
              <p>No approved time in this month.</p>
            ) : (
              <div className="table-responsive">
                <table className="table table-vcenter">
                  <thead>
                    <tr>
                      <th>Person</th>
                      <th>Hours</th>
                      <th>CapEx</th>
                      <th>OpEx</th>
                      <th>Provisional</th>
                      <th>Unpriced hours</th>
                    </tr>
                  </thead>
                  <tbody>
                    {found.data.people.map((row) => (
                      <tr key={row.person_id}>
                        <td>{row.person}</td>
                        <td>{plain(row.totals.hours)}</td>
                        <td>{plain(row.totals.capex)}</td>
                        <td>{plain(row.totals.opex)}</td>
                        <td>{plain(row.totals.provisional)}</td>
                        <td>{plain(row.totals.unpriced_hours)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          {found.data.lines.length > 0 && (
            <section aria-labelledby="lines-title" className={cardClass}>
              <h2 id="lines-title" className="card-title">
                Lines
              </h2>
              <div className="table-responsive">
                <table className="table table-vcenter">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Work</th>
                      <th>Hours</th>
                      <th>Rate</th>
                      <th>Amount</th>
                      <th>Treatment</th>
                      <th>State</th>
                    </tr>
                  </thead>
                  <tbody>
                    {found.data.lines.map((line) => (
                      <tr key={line.line_id}>
                        <td>{line.work_date}</td>
                        <td>{line.reference ?? line.category ?? ""}</td>
                        <td>{plain(line.hours)}</td>
                        <td>
                          {line.hourly_amount && line.rate_currency
                            ? `${plain(line.hourly_amount)} ${line.rate_currency} × ${plain(line.loaded_factor ?? "1")}`
                            : "None"}
                        </td>
                        <td>
                          {line.reporting_amount
                            ? `${plain(line.reporting_amount)} ${found.data?.reporting_currency ?? ""}`
                            : line.amount
                              ? `${plain(line.amount)} ${line.rate_currency ?? ""}`
                              : ""}
                        </td>
                        <td>{classificationText(line)}</td>
                        <td>
                          <Badge tone={STATES[line.state].tone}>{STATES[line.state].label}</Badge>
                          {line.reason ? ` ${REASONS[line.reason]}` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
