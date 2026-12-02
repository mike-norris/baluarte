import { useState } from "react";

import {
  getCostReport,
  listItems,
  setBudget,
  type CostCell,
  type CostRow,
  type PlanItem,
} from "../api/portfolio";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { usePlanChange } from "./usePlanChange";

const DEPTH: Record<string, number> = { portfolio: 0, program: 1, initiative: 2 };

function money(value: string | null): string {
  return value === null ? "Withheld" : Number(value).toFixed(2);
}

function thisMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

/** Rows in plan order: each portfolio, then its programs and their initiatives. */
function ordered(rows: CostRow[]): CostRow[] {
  const byParent = new Map<number | null, CostRow[]>();
  for (const row of rows) {
    const list = byParent.get(row.parent_id) ?? [];
    list.push(row);
    byParent.set(row.parent_id, list);
  }
  const out: CostRow[] = [];
  const visit = (parent: number | null) => {
    for (const row of byParent.get(parent) ?? []) {
      out.push(row);
      if (row.item_id !== null) visit(row.item_id);
    }
  };
  visit(null);
  return out;
}

function Cells({ cell }: { cell: CostCell }) {
  return (
    <>
      <td className="text-end">{Number(cell.hours).toFixed(2)}</td>
      <td className="text-end">{money(cell.actual)}</td>
      <td className="text-end">{money(cell.provisional)}</td>
      <td className="text-end">
        {cell.capex === null ? "Withheld" : `${money(cell.capex)} / ${money(cell.opex)}`}
      </td>
      <td className="text-end">{Number(cell.planned_hours).toFixed(2)}</td>
      <td className="text-end">{money(cell.estimated)}</td>
    </>
  );
}

function BudgetForm({
  items,
  csrf,
  onSaved,
}: {
  items: PlanItem[];
  csrf: string;
  onSaved: () => void;
}) {
  const { problems, busy, run } = usePlanChange();
  const [item, setItem] = useState("");
  const [from, setFrom] = useState(thisMonth());
  const [to, setTo] = useState(thisMonth());
  const [hours, setHours] = useState("");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  return (
    <section aria-labelledby="budget-title" className={cardClass}>
      <h2 id="budget-title" className="card-title">
        Set a budget
      </h2>
      <p className="text-secondary">
        A change to an existing period is a new version and needs a reason; earlier versions stay.
      </p>
      <Problems messages={problems} />
      <form
        className="row g-2 align-items-end"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await setBudget(
              Number(item),
              {
                start_month: `${from}-01`,
                end_month: `${to}-01`,
                hours: hours || null,
                amount: amount || null,
                reason: reason.trim() || null,
              },
              csrf,
            );
            setReason("");
            onSaved();
          });
        }}
      >
        <label className="col-sm-3 fw-medium">
          Initiative
          <select
            required
            value={item}
            onChange={(event) => {
              setItem(event.currentTarget.value);
            }}
            className="form-select mt-1"
          >
            <option value="">Choose…</option>
            {items
              .filter((i) => i.level === "initiative")
              .map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
          </select>
        </label>
        <label className="col-sm-2 fw-medium">
          From
          <input
            type="month"
            required
            value={from}
            onChange={(event) => {
              setFrom(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="col-sm-2 fw-medium">
          To
          <input
            type="month"
            required
            value={to}
            onChange={(event) => {
              setTo(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="col-sm-1 fw-medium">
          Hours
          <input
            inputMode="decimal"
            value={hours}
            onChange={(event) => {
              setHours(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="col-sm-2 fw-medium">
          Amount
          <input
            inputMode="decimal"
            value={amount}
            onChange={(event) => {
              setAmount(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="col-sm-2 fw-medium">
          Reason
          <input
            maxLength={2000}
            value={reason}
            onChange={(event) => {
              setReason(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <div className="col-12">
          <button type="submit" className="btn" disabled={busy || !item || (!hours && !amount)}>
            Set budget
          </button>
        </div>
      </form>
    </section>
  );
}

/** Approved time, cost, estimates and budgets per initiative (M18.5). */
export function PortfolioCostsPage() {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const csrf = user?.csrf_token ?? "";
  const canBudget = user?.permissions.includes("budgets:manage") ?? false;
  const [since, setSince] = useState(thisMonth());
  const [until, setUntil] = useState(thisMonth());
  const [version, setVersion] = useState(0);
  const found = useLoad(`plan-costs-${since}-${until}#${String(version)}`, (signal) =>
    getCostReport(`${since}-01`, `${until}-01`, signal),
  );
  const items = useLoad(`plan-items#${String(version)}`, (signal) => listItems(signal));
  const names = new Map((items.data ?? []).map((i) => [i.id, i.name]));
  return (
    <div className="stack-3">
      <PageHeader
        title="Portfolio costs"
        subtitle="Approved time and its cost per initiative, beside budgets and planned estimates."
      />
      <div className="d-flex gap-2">
        <label className="fw-medium">
          From
          <input
            type="month"
            value={since}
            onChange={(event) => {
              if (event.currentTarget.value) setSince(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          To
          <input
            type="month"
            value={until}
            onChange={(event) => {
              if (event.currentTarget.value) setUntil(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
      </div>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Calculating cost…" rows={4} />
      ) : (
        <>
          <section aria-labelledby="costs-title" className={cardClass}>
            <h2 id="costs-title" className="card-title">
              By initiative{found.data.currency ? ` (${found.data.currency})` : ""}
            </h2>
            <p className="text-secondary">
              Amounts drawn from fewer than three people are withheld, and so is any total they
              could be worked out from. Planned hours and estimates come from allocations and are
              never added to actuals.{" "}
              {found.data.months.some((m) => m.source === "closed") &&
                "Closed months show their frozen cost."}
            </p>
            <div className="table-responsive">
              <table className="table table-vcenter">
                <thead>
                  <tr>
                    <th>Plan</th>
                    <th className="text-end">Approved hours</th>
                    <th className="text-end">Actual</th>
                    <th className="text-end">Provisional</th>
                    <th className="text-end">CapEx / OpEx</th>
                    <th className="text-end">Planned hours</th>
                    <th className="text-end">Estimated</th>
                  </tr>
                </thead>
                <tbody>
                  {ordered(found.data.rows).map((row) => (
                    <tr key={row.item_id ?? "none"}>
                      <td
                        style={{ paddingLeft: `${String((DEPTH[row.level ?? ""] ?? 0) + 1)}rem` }}
                      >
                        {row.name}
                        {row.total.withheld && (
                          <>
                            {" "}
                            <Badge tone="secondary">Withheld</Badge>
                          </>
                        )}
                      </td>
                      <Cells cell={row.total} />
                    </tr>
                  ))}
                  <tr>
                    <td>{found.data.unassigned.name}</td>
                    <Cells cell={found.data.unassigned.total} />
                  </tr>
                  <tr className="fw-bold">
                    <td>{found.data.total.name}</td>
                    <Cells cell={found.data.total.total} />
                  </tr>
                </tbody>
              </table>
            </div>
          </section>
          <section aria-labelledby="budgets-title" className={cardClass}>
            <h2 id="budgets-title" className="card-title">
              Budget versus actual
            </h2>
            {found.data.budgets.length === 0 ? (
              <p className="mb-0">No budgets in this range.</p>
            ) : (
              <ul className="mb-0">
                {found.data.budgets.map((b) => (
                  <li key={b.budget.id}>
                    {names.get(b.budget.item_id) ?? `#${String(b.budget.item_id)}`},{" "}
                    {b.budget.start_month.slice(0, 7)} to {b.budget.end_month.slice(0, 7)} (version{" "}
                    {String(b.budget.version)}):{" "}
                    {b.budget.hours !== null &&
                      `${Number(b.actual.hours).toFixed(2)} of ${b.budget.hours} hours`}
                    {b.budget.hours !== null && b.budget.amount !== null && "; "}
                    {b.budget.amount !== null &&
                      (b.remaining_amount === null
                        ? `${b.budget.amount} budgeted, spent withheld`
                        : `${Number(b.remaining_amount).toFixed(2)} of ${b.budget.amount} left`)}
                    {!b.covered && " (part of the period could not be read)"}
                  </li>
                ))}
              </ul>
            )}
          </section>
          {canBudget && items.data && (
            <BudgetForm
              items={items.data}
              csrf={csrf}
              onSaved={() => {
                setVersion((v) => v + 1);
              }}
            />
          )}
        </>
      )}
    </div>
  );
}
