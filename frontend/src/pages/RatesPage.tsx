import { useState, type ReactNode } from "react";
import { CurrencyField } from "../ui/CurrencyField";

import {
  addExchangeRate,
  addRate,
  endExchangeRate,
  endRate,
  getCurrency,
  getPeopleRates,
  listExchangeRates,
  listRates,
  money,
  plain,
  setCurrency,
  type RateKind,
} from "../api/finance";
import { personName } from "../api/manager";
import { getFiscalCalendar, monthNames, setFiscalCalendar } from "../api/organization";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { firstReason, MoreOptions, SubmitButton } from "../ui/FormParts";
import { Loading } from "../ui/Loading";
import { Offcanvas } from "../ui/Offcanvas";
import { PageHeader } from "../ui/PageHeader";

function useCsrf(): string {
  const { session } = useAuth();
  return session.status === "signed_in" ? session.user.csrf_token : "";
}

/** Runs a change, collecting its error as problems; resolves true when it succeeded. */
function useChange(): {
  problems: string[];
  busy: boolean;
  run: (change: () => Promise<unknown>) => Promise<boolean>;
} {
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  async function run(change: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setProblems([]);
    try {
      await change();
      return true;
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { problems, busy, run };
}

type Panel = "rate" | "exchange" | "currency" | "fiscal";

interface Section {
  csrf: string;
  version: number;
  canManage: boolean;
  onChanged: (message: string) => void;
  /** The form panel open on the page, if any; one at a time. */
  panel: Panel | null;
  setPanel: (panel: Panel | null) => void;
}

/** A card's heading with its one secondary action on the right. */
function CardHeading({ id, title, action }: { id: string; title: string; action?: ReactNode }) {
  return (
    <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
      <h2 id={id} className="card-title mb-0">
        {title}
      </h2>
      {action}
    </div>
  );
}

const KINDS: Record<RateKind, string> = { employee: "Employee", contractor: "Contractor" };

/** A reason field and button that end a rate or exchange rate entered in error. */
function EndForm({
  label,
  busy,
  onEnd,
}: {
  label: string;
  busy: boolean;
  onEnd: (reason: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  if (!open)
    return (
      <button
        type="button"
        className="btn btn-sm"
        onClick={() => {
          setOpen(true);
        }}
      >
        End
      </button>
    );
  return (
    <form
      className="d-flex gap-1"
      onSubmit={(event) => {
        event.preventDefault();
        onEnd(reason.trim());
      }}
    >
      <input
        required
        aria-label={`Why end ${label}`}
        placeholder="Reason"
        value={reason}
        maxLength={1000}
        onChange={(event) => {
          setReason(event.currentTarget.value);
        }}
        className="form-control form-control-sm"
      />
      <button type="submit" className="btn btn-sm" disabled={busy || !reason.trim()}>
        End
      </button>
    </form>
  );
}

function CurrencySection({ csrf, version, canManage, onChanged, panel, setPanel }: Section) {
  const found = useLoad(`finance-currency#${String(version)}`, (signal) => getCurrency(signal));
  const { problems, busy, run } = useChange();
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the reporting currency…" rows={2} />;
  const current = found.data;
  return (
    <section aria-labelledby="currency-title" className={cardClass}>
      <CardHeading
        id="currency-title"
        title="Reporting currency"
        action={
          canManage && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setPanel("currency");
              }}
            >
              {current.currency ? "Change the currency" : "Set the currency"}
            </button>
          )
        }
      />
      <p className="mt-2">
        {current.currency ? (
          <>
            Costs are reported in <strong>{current.currency}</strong>. Rates in other currencies are
            converted with the exchange rate in force on each work date.
          </>
        ) : (
          "No reporting currency is set. Set one before adding exchange rates; costs cannot be priced without it."
        )}
      </p>
      {current.history.length > 1 && (
        <ul className="list-unstyled stack-1 text-secondary">
          {current.history.map((row) => (
            <li key={row.id}>
              {row.currency} from {row.set_at.slice(0, 10)}
              {row.reason ? `, ${row.reason}` : ""} (set by {personName(row.set_by)})
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "currency"}
        title={current.currency ? "Change the reporting currency" : "Set the reporting currency"}
        onClose={() => {
          setPanel(null);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            const value = code.trim().toUpperCase();
            void run(() => setCurrency(value, reason, csrf)).then((ok) => {
              if (ok) {
                setCode("");
                setReason("");
                setPanel(null);
                onChanged(`Costs are reported in ${value}.`);
              }
            });
          }}
        >
          <CurrencyField value={code} onChange={setCode} required />
          <label className="fw-medium">
            Reason
            <input
              value={reason}
              maxLength={1000}
              onChange={(event) => {
                setReason(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <SubmitButton
            busy={busy}
            reason={firstReason([[code.trim().length !== 3, "Choose a currency."]])}
          >
            {current.currency
              ? `Report costs in ${code.trim().toUpperCase() || "it"}`
              : "Set the currency"}
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

/** The first day of the next year starting in ``month`` (1–12), as YYYY-MM-DD. */
function nextStart(month: number): string {
  const now = new Date();
  const year = month > now.getMonth() + 1 ? now.getFullYear() : now.getFullYear() + 1;
  return `${String(year)}-${String(month).padStart(2, "0")}-01`;
}

function FiscalSection({ csrf, version, canManage, onChanged, panel, setPanel }: Section) {
  const found = useLoad(`finance-fiscal#${String(version)}`, (signal) =>
    getFiscalCalendar(undefined, signal),
  );
  const { problems, busy, run } = useChange();
  const [start, setStart] = useState(7);
  const [from, setFrom] = useState(nextStart(7));
  const [reason, setReason] = useState("");

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the fiscal calendar…" rows={2} />;
  const current = found.data;
  const period = current.period;
  return (
    <section aria-labelledby="fiscal-title" className={cardClass}>
      <CardHeading
        id="fiscal-title"
        title="Fiscal year"
        action={
          canManage && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setPanel("fiscal");
              }}
            >
              Change the fiscal year
            </button>
          )
        }
      />
      <p className="mt-2">
        Fiscal years start in <strong>{monthNames[current.start_month - 1]}</strong>, with
        three-month quarters, and are named by the calendar year they end in. This month is in{" "}
        <strong>{period.quarter_label}</strong> ({period.year_start.slice(0, 7)} to{" "}
        {period.year_end.slice(0, 7)}
        {period.short ? ", a short year" : ""}). Reports group whole months, so a month&apos;s
        figures never change by being regrouped.
      </p>
      {current.history.length > 0 && (
        <ul className="list-unstyled stack-1 text-secondary">
          {current.history.map((row) => (
            <li key={row.id}>
              {monthNames[row.start_month - 1]} from {row.effective_from}
              {row.reason ? `, ${row.reason}` : ""} (set by {personName(row.set_by)})
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "fiscal"}
        title="Change the fiscal year"
        onClose={() => {
          setPanel(null);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() =>
              setFiscalCalendar(
                { start_month: start, effective_from: from, reason: reason.trim() || null },
                csrf,
              ),
            ).then((ok) => {
              if (!ok) return;
              setReason("");
              setPanel(null);
              onChanged(`Fiscal years start in ${monthNames[start - 1]} from ${from}.`);
            });
          }}
        >
          <label className="fw-medium">
            Start month
            <select
              value={String(start)}
              onChange={(event) => {
                const month = Number(event.currentTarget.value);
                setStart(month);
                setFrom(nextStart(month));
              }}
              className="form-select mt-1"
            >
              {monthNames.map((name, index) => (
                <option key={name} value={String(index + 1)}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label className="fw-medium">
            First fiscal year from
            <input
              type="date"
              required
              value={from}
              onChange={(event) => {
                setFrom(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Reason
            <input
              value={reason}
              maxLength={1000}
              onChange={(event) => {
                setReason(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <SubmitButton busy={busy} reason={firstReason([[!from, "Choose when it starts."]])}>
            Start fiscal years in {monthNames[start - 1]}
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

function PeopleSection({ csrf, version, canManage, onChanged, panel, setPanel }: Section) {
  const found = useLoad(`finance-people#${String(version)}`, (signal) =>
    getPeopleRates(null, signal),
  );
  const { problems, busy, run } = useChange();
  const [personId, setPersonId] = useState("");
  const [kind, setKind] = useState<RateKind>("employee");
  const [amount, setAmount] = useState("");
  const [currency, setCurrencyCode] = useState("");
  const [factor, setFactor] = useState("1");
  const [from, setFrom] = useState("");
  const [note, setNote] = useState("");

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading people and their rates…" rows={3} />;
  const data = found.data;
  const active = data.people.filter((person) => person.active);
  const code = (currency.trim() || data.reporting_currency || "").toUpperCase();
  return (
    <section aria-labelledby="people-rates-title" className={cardClass}>
      <h2 id="people-rates-title" className="card-title">
        Rates in force today
      </h2>
      <p className="text-secondary">
        {data.missing_rates === 0
          ? "Every active person has a rate."
          : `${String(data.missing_rates)} active ${data.missing_rates === 1 ? "person has" : "people have"} no rate; their approved time will be unpriced.`}
        {data.missing_conversions > 0 &&
          ` ${String(data.missing_conversions)} ${data.missing_conversions === 1 ? "rate has" : "rates have"} no exchange rate to the reporting currency.`}
      </p>
      {active.length === 0 ? (
        <EmptyState title="No people yet">
          Rates belong to people. Administrators add them on the People page.
        </EmptyState>
      ) : (
        <div className="table-responsive">
          <table className="table table-vcenter">
            <thead>
              <tr>
                <th>Person</th>
                <th>Kind</th>
                <th>Hourly</th>
                <th>Loaded factor</th>
                <th>Loaded hourly</th>
                <th>Since</th>
              </tr>
            </thead>
            <tbody>
              {active.map((person) => (
                <tr key={person.person_id}>
                  <td>{person.display_name}</td>
                  {person.rate ? (
                    <>
                      <td>{KINDS[person.rate.kind]}</td>
                      <td>
                        {money(person.rate.hourly_amount, person.rate.currency)}{" "}
                        {person.conversion_missing && (
                          <Badge tone="warning">No exchange rate</Badge>
                        )}
                      </td>
                      <td>{plain(person.rate.loaded_factor)}</td>
                      <td>{money(person.rate.loaded_hourly, person.rate.currency)}</td>
                      <td>{person.rate.effective_from}</td>
                    </>
                  ) : (
                    <td colSpan={5}>
                      <Badge tone="danger">No rate</Badge>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Offcanvas
        open={panel === "rate" && canManage}
        title="Add a rate"
        onClose={() => {
          setPanel(null);
        }}
      >
        {active.length === 0 && (
          <p className="text-warning-emphasis">
            There is nobody to give a rate to yet: administrators add people on the People page.
          </p>
        )}
        <p className="text-secondary">
          A rate applies from its date until a later one. Rates are never edited: add a new one, or
          end one entered in error.
        </p>
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            const person = active.find((p) => String(p.person_id) === personId);
            void run(() =>
              addRate(
                {
                  person_id: Number(personId),
                  kind,
                  hourly_amount: amount.trim(),
                  currency: code,
                  loaded_factor: factor.trim() || "1",
                  effective_from: from,
                  note: note.trim() || null,
                },
                csrf,
              ),
            ).then((ok) => {
              if (ok) {
                setAmount("");
                setNote("");
                setPanel(null);
                onChanged(`${person?.display_name ?? "The person"} has a rate from ${from}.`);
              }
            });
          }}
        >
          <label className="fw-medium">
            Person
            <select
              required
              value={personId}
              onChange={(event) => {
                setPersonId(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              <option value="">Choose…</option>
              {active.map((person) => (
                <option key={person.person_id} value={String(person.person_id)}>
                  {person.display_name}
                </option>
              ))}
            </select>
          </label>
          <label className="fw-medium">
            Kind
            <select
              value={kind}
              onChange={(event) => {
                setKind(event.currentTarget.value as RateKind);
              }}
              className="form-select mt-1"
            >
              <option value="employee">Employee</option>
              <option value="contractor">Contractor</option>
            </select>
          </label>
          <label className="fw-medium">
            Hourly amount
            <input
              required
              inputMode="decimal"
              pattern="[0-9]+(\.[0-9]{1,4})?"
              value={amount}
              onChange={(event) => {
                setAmount(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            From
            <input
              type="date"
              required
              value={from}
              onChange={(event) => {
                setFrom(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <MoreOptions
            set={
              [
                currency.trim() !== "",
                factor.trim() !== "1" && factor.trim() !== "",
                note.trim() !== "",
              ].filter(Boolean).length
            }
          >
            <CurrencyField
              value={currency}
              onChange={setCurrencyCode}
              hint={`Empty means ${data.reporting_currency ?? "the reporting currency"}.`}
            />
            <label className="fw-medium">
              Loaded factor
              <input
                inputMode="decimal"
                pattern="[0-9]+(\.[0-9]{1,4})?"
                value={factor}
                aria-describedby="factor-help"
                onChange={(event) => {
                  setFactor(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <p id="factor-help" className="small text-secondary mb-0">
              The loaded factor covers benefits, taxes and overhead: 1.3 prices an hour at 130% of
              the hourly amount. From 1 to 10.
            </p>
            <label className="fw-medium">
              Note
              <input
                value={note}
                maxLength={1000}
                onChange={(event) => {
                  setNote(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
          </MoreOptions>
          <SubmitButton
            busy={busy}
            reason={firstReason([
              [!personId, "Choose a person."],
              [!amount.trim(), "Enter the hourly amount."],
              [!from, "Choose when it starts."],
              [code.length !== 3, "Set the reporting currency or choose one under More options."],
            ])}
          >
            Add the rate
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

function HistorySection({ csrf, version, canManage, onChanged }: Section) {
  const [ended, setEnded] = useState(false);
  const found = useLoad(`finance-rates-${String(ended)}#${String(version)}`, (signal) =>
    listRates(ended, signal),
  );
  const { problems, busy, run } = useChange();
  return (
    <section aria-labelledby="history-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="history-title" className="card-title mb-0">
          Rate history
        </h2>
        <label className="form-check mb-0">
          <input
            type="checkbox"
            className="form-check-input"
            checked={ended}
            onChange={(event) => {
              setEnded(event.currentTarget.checked);
            }}
          />
          <span className="form-check-label">Show ended rates</span>
        </label>
      </div>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading rates…" rows={3} />
      ) : found.data.length === 0 ? (
        <p className="mt-2">No rates yet.</p>
      ) : (
        <div className="table-responsive mt-2">
          <table className="table table-vcenter">
            <thead>
              <tr>
                <th>Person</th>
                <th>From</th>
                <th>Kind</th>
                <th>Hourly</th>
                <th>Loaded factor</th>
                <th>Added by</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {found.data.map((rate) => (
                <tr key={rate.id}>
                  <td>{rate.person}</td>
                  <td>{rate.effective_from}</td>
                  <td>{KINDS[rate.kind]}</td>
                  <td>{money(rate.hourly_amount, rate.currency)}</td>
                  <td>{plain(rate.loaded_factor)}</td>
                  <td>
                    {personName(rate.created_by)}
                    {rate.note ? `: ${rate.note}` : ""}
                  </td>
                  <td>
                    {rate.ended_at ? (
                      `Ended: ${rate.end_reason ?? ""}`
                    ) : canManage ? (
                      <EndForm
                        label={`${rate.person}'s rate from ${rate.effective_from}`}
                        busy={busy}
                        onEnd={(reason) => {
                          void run(() => endRate(rate.id, reason, csrf)).then((ok) => {
                            if (ok)
                              onChanged(
                                `${rate.person}'s rate from ${rate.effective_from} was ended.`,
                              );
                          });
                        }}
                      />
                    ) : (
                      "In use"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ExchangeSection({ csrf, version, canManage, onChanged, panel, setPanel }: Section) {
  const [ended, setEnded] = useState(false);
  const found = useLoad(`finance-exchange-${String(ended)}#${String(version)}`, (signal) =>
    listExchangeRates(ended, signal),
  );
  const { problems, busy, run } = useChange();
  const [currency, setCurrencyCode] = useState("");
  const [rate, setRate] = useState("");
  const [from, setFrom] = useState("");
  const [source, setSource] = useState("");

  return (
    <section aria-labelledby="exchange-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="exchange-title" className="card-title mb-0">
          Exchange rates
        </h2>
        <div className="d-flex flex-wrap align-items-center gap-3">
          <label className="form-check mb-0">
            <input
              type="checkbox"
              className="form-check-input"
              checked={ended}
              onChange={(event) => {
                setEnded(event.currentTarget.checked);
              }}
            />
            <span className="form-check-label">Show ended rates</span>
          </label>
          {canManage && (
            <button
              type="button"
              className="btn"
              onClick={() => {
                setPanel("exchange");
              }}
            >
              Add an exchange rate
            </button>
          )}
        </div>
      </div>
      <p className="text-secondary mt-2">
        A cost uses the latest exchange rate on or before its work date. With none, it is left
        unpriced and flagged, never converted at a guess.
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading exchange rates…" rows={2} />
      ) : found.data.length === 0 ? (
        <EmptyState
          title={ended ? "No exchange rates" : "No exchange rates yet"}
          action={
            canManage && (
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setPanel("exchange");
                }}
              >
                Add the first exchange rate
              </button>
            )
          }
        >
          Rates in another currency need one to be priced.
        </EmptyState>
      ) : (
        <div className="table-responsive">
          <table className="table table-vcenter">
            <thead>
              <tr>
                <th>Currency</th>
                <th>From</th>
                <th>Rate</th>
                <th>Source</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {found.data.map((row) => (
                <tr key={row.id}>
                  <td>{row.currency}</td>
                  <td>{row.effective_from}</td>
                  <td>
                    1 {row.currency} = {money(row.rate, row.reporting_currency)}
                  </td>
                  <td>{row.source}</td>
                  <td>
                    {row.ended_at ? (
                      `Ended: ${row.end_reason ?? ""}`
                    ) : canManage ? (
                      <EndForm
                        label={`the ${row.currency} rate from ${row.effective_from}`}
                        busy={busy}
                        onEnd={(reason) => {
                          void run(() => endExchangeRate(row.id, reason, csrf)).then((ok) => {
                            if (ok)
                              onChanged(
                                `The ${row.currency} rate from ${row.effective_from} was ended.`,
                              );
                          });
                        }}
                      />
                    ) : (
                      "In use"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Offcanvas
        open={panel === "exchange" && canManage}
        title="Add an exchange rate"
        onClose={() => {
          setPanel(null);
        }}
      >
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            const code = currency.trim().toUpperCase();
            void run(() =>
              addExchangeRate(
                {
                  currency: code,
                  rate: rate.trim(),
                  effective_from: from,
                  source: source.trim(),
                },
                csrf,
              ),
            ).then((ok) => {
              if (ok) {
                setRate("");
                setSource("");
                setPanel(null);
                onChanged(`${code} has an exchange rate from ${from}.`);
              }
            });
          }}
        >
          <CurrencyField value={currency} onChange={setCurrencyCode} required />
          <label className="fw-medium">
            Rate
            <input
              required
              inputMode="decimal"
              pattern="[0-9]+(\.[0-9]{1,10})?"
              value={rate}
              onChange={(event) => {
                setRate(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            From
            <input
              type="date"
              required
              value={from}
              onChange={(event) => {
                setFrom(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Source
            <input
              required
              value={source}
              maxLength={500}
              placeholder="Where the rate came from"
              onChange={(event) => {
                setSource(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <SubmitButton
            busy={busy}
            reason={firstReason([
              [currency.trim().length !== 3, "Choose a currency."],
              [!rate.trim(), "Enter the rate."],
              [!from, "Choose when it starts."],
              [!source.trim(), "Say where the rate came from."],
            ])}
          >
            Add the exchange rate
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

/** The reporting currency, each person's rate and exchange rates (M17.1). Finance only. */
export function RatesPage() {
  const csrf = useCsrf();
  const { session } = useAuth();
  const canManage =
    session.status === "signed_in" && session.user.permissions.includes("rates:manage");
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel | null>(null);

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  const section = { csrf, version, canManage, onChanged: changed, panel, setPanel };
  return (
    <div className="stack-3">
      <PageHeader
        title="Rates"
        subtitle="Hourly rates per person, the reporting currency, the fiscal year and exchange rates. Only finance sees this page."
        actions={
          canManage && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setPanel("rate");
              }}
            >
              Add a rate
            </button>
          )
        }
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <CurrencySection {...section} />
      <FiscalSection {...section} />
      <PeopleSection {...section} />
      <HistorySection {...section} />
      <ExchangeSection {...section} />
    </div>
  );
}
