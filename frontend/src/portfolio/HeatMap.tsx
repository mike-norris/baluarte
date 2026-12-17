import { getCapacity, type MonthPlan, type PersonMonth } from "../api/portfolio";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { Loading } from "../ui/Loading";

const MONTHS_AHEAD = 6;

/** "2026-12" plus `count` months, as "YYYY-MM". */
export function monthsFrom(month: string, count: number): string[] {
  const [year, index] = month.split("-").map(Number) as [number, number];
  return Array.from({ length: count }, (_, offset) => {
    const date = new Date(Date.UTC(year, index - 1 + offset, 1));
    return date.toISOString().slice(0, 7);
  });
}

/** Planned hours as a share of capacity, or null when the person has no capacity that month. */
export function load(person: PersonMonth | undefined): number | null {
  if (!person || person.capacity_minutes <= 0) return null;
  return Math.round((person.planned_minutes * 100) / person.capacity_minutes);
}

/** Over-allocation always reads the same colour; under-use stays plain rather than alarming. */
export function cellClass(share: number | null): string {
  if (share === null) return "text-secondary";
  if (share > 100) return "bg-danger text-white";
  if (share >= 80) return "bg-success text-white";
  return "";
}

/** People × the next six months, so over-allocation shows before the month starts. */
export function CapacityHeatMap({ month, version }: { month: string; version: number }) {
  const months = monthsFrom(month, MONTHS_AHEAD);
  const plans = useLoad(`plan-heatmap-${month}#${String(version)}`, (signal) =>
    Promise.all(months.map((m) => getCapacity(`${m}-01`, signal))),
  );
  return (
    <section aria-labelledby="heatmap-title" className="card card-body mb-3">
      <h2 id="heatmap-title" className="card-title">
        Looking ahead
      </h2>
      <p className="text-secondary">
        Planned hours as a share of each person's capacity. Red is over-allocated.
      </p>
      {plans.error ? (
        <ErrorMessage error={plans.error} retry={plans.retry} />
      ) : !plans.data ? (
        <Loading label="Calculating the months ahead…" rows={3} />
      ) : (
        <Grid months={months} plans={plans.data} />
      )}
    </section>
  );
}

function Grid({ months, plans }: { months: string[]; plans: MonthPlan[] }) {
  const names = new Map<number, string>();
  for (const plan of plans) for (const p of plan.people) names.set(p.person_id, p.name);
  if (names.size === 0) return <p className="mb-0">No one is on a team or allocated yet.</p>;
  const byMonth = plans.map((plan) => new Map(plan.people.map((p) => [p.person_id, p])));
  const people = [...names].sort((a, b) => a[1].localeCompare(b[1]));
  return (
    <div className="table-responsive">
      <table className="table table-sm table-bordered text-center mb-0">
        <caption className="visually-hidden">Planned share of capacity by person and month</caption>
        <thead>
          <tr>
            <th scope="col" className="text-start">
              Person
            </th>
            {months.map((m) => (
              <th key={m} scope="col">
                {m}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {people.map(([id, name]) => (
            <tr key={id}>
              <th scope="row" className="text-start fw-medium">
                {name}
              </th>
              {byMonth.map((monthPeople, index) => {
                const share = load(monthPeople.get(id));
                return (
                  <td key={months[index]} className={cellClass(share)}>
                    {share === null ? "–" : `${String(share)} %`}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
