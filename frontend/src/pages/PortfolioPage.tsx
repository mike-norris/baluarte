import { useState } from "react";
import { WorkItemField } from "../ui/WorkItemField";

import { personName } from "../api/manager";
import {
  LEVELS,
  LINK_KINDS,
  PARENT,
  PRIORITIES,
  STATES,
  addLink,
  addProduct,
  changeItem,
  createItem,
  endLink,
  getDelivery,
  getItem,
  labelItem,
  listItems,
  listLinks,
  listProducts,
  type Level,
  type PlanItem,
  type PlanState,
  type Priority,
} from "../api/portfolio";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { Timeline } from "../portfolio/Timeline";
import { cardClass, Problems } from "../settings/parts";
import { Badge, type Tone } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { Offcanvas } from "../ui/Offcanvas";
import { PageHeader } from "../ui/PageHeader";
import { Standing } from "./PortfolioStanding";
import { usePlanChange } from "./usePlanChange";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const STATE_TONES: Record<PlanState, Tone> = {
  proposed: "secondary",
  active: "primary",
  on_hold: "warning",
  done: "success",
  cancelled: "secondary",
};

const useChange = usePlanChange;

function dates(item: PlanItem): string {
  if (item.start_on && item.target_on) return `${item.start_on} to ${item.target_on}`;
  if (item.target_on) return `by ${item.target_on}`;
  return item.start_on ? `from ${item.start_on}` : "";
}

function Tree({
  items,
  parent,
  selected,
  onSelect,
}: {
  items: PlanItem[];
  parent: number | null;
  selected: number | null;
  onSelect: (id: number) => void;
}) {
  const here = items.filter((i) => i.parent_id === parent);
  if (here.length === 0) return null;
  return (
    <ul className={parent === null ? "list-unstyled mb-0" : "list-unstyled ms-4"}>
      {here.map((item) => (
        <li key={item.id} className="py-1">
          <button
            type="button"
            className={`btn btn-link p-0 text-start ${selected === item.id ? "fw-bold" : ""}`}
            aria-current={selected === item.id ? "true" : undefined}
            onClick={() => {
              onSelect(item.id);
            }}
          >
            <span className="text-secondary">{LEVELS[item.level]}:</span> {item.name}
          </button>{" "}
          <Badge tone={STATE_TONES[item.state]}>{STATES[item.state]}</Badge>{" "}
          <span className="text-secondary small">{dates(item)}</span>
          <Tree items={items} parent={item.id} selected={selected} onSelect={onSelect} />
        </li>
      ))}
    </ul>
  );
}

function NewItem({
  items,
  csrf,
  onCreated,
}: {
  items: PlanItem[];
  csrf: string;
  onCreated: (id: number) => void;
}) {
  const { problems, busy, run } = useChange();
  const [level, setLevel] = useState<Level>("portfolio");
  const [parent, setParent] = useState("");
  const [name, setName] = useState("");
  const [priority, setPriority] = useState<Priority>("medium");
  const [start, setStart] = useState("");
  const [target, setTarget] = useState("");
  const parentLevel = PARENT[level];
  const parents = parentLevel ? items.filter((i) => i.level === parentLevel) : [];
  return (
    <div className="stack-2">
      <Problems messages={problems} />
      <form
        className="stack-2"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            const made = await createItem(
              {
                level,
                parent_id: parentLevel ? Number(parent) : null,
                name: name.trim(),
                priority,
                start_on: start || null,
                target_on: target || null,
              },
              csrf,
            );
            setName("");
            onCreated(made.id);
          });
        }}
      >
        <label className="d-block fw-medium">
          Level
          <select
            value={level}
            onChange={(event) => {
              setLevel(event.currentTarget.value as Level);
              setParent("");
            }}
            className="form-select mt-1"
          >
            {(Object.keys(LEVELS) as Level[]).map((l) => (
              <option key={l} value={l}>
                {LEVELS[l]}
              </option>
            ))}
          </select>
        </label>
        {parentLevel && (
          <label className="d-block fw-medium">
            {LEVELS[parentLevel]}
            <select
              required
              value={parent}
              onChange={(event) => {
                setParent(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              <option value="">Choose…</option>
              {parents.map((p) => (
                <option key={p.id} value={String(p.id)}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="d-block fw-medium">
          Name
          <input
            required
            maxLength={200}
            value={name}
            onChange={(event) => {
              setName(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="d-block fw-medium">
          Priority
          <select
            value={priority}
            onChange={(event) => {
              setPriority(event.currentTarget.value as Priority);
            }}
            className="form-select mt-1"
          >
            {(Object.keys(PRIORITIES) as Priority[]).map((p) => (
              <option key={p} value={p}>
                {PRIORITIES[p]}
              </option>
            ))}
          </select>
        </label>
        <label className="d-block fw-medium">
          Start
          <input
            type="date"
            value={start}
            onChange={(event) => {
              setStart(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="d-block fw-medium">
          Target
          <input
            type="date"
            value={target}
            onChange={(event) => {
              setTarget(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <div>
          <button type="submit" className="btn btn-primary" disabled={busy || !name.trim()}>
            <Icon icon={ACTION_ICONS.add} size="md" inButton />
            Add
          </button>
        </div>
      </form>
    </div>
  );
}

function Work({
  id,
  version,
  canManage,
  csrf,
  onChanged,
}: {
  id: number;
  version: number;
  canManage: boolean;
  csrf: string;
  onChanged: () => void;
}) {
  const found = useLoad(`plan-links-${String(id)}#${String(version)}`, (signal) =>
    listLinks(id, signal),
  );
  const delivery = useLoad(`plan-delivery-${String(id)}#${String(version)}`, (signal) =>
    getDelivery(id, signal),
  );
  const { problems, busy, run } = useChange();
  const [reference, setReference] = useState("");
  const [from, setFrom] = useState("");
  const [ending, setEnding] = useState<number | null>(null);
  const [endOn, setEndOn] = useState("");
  const [reason, setReason] = useState("");
  return (
    <div className="mb-3">
      <h3 className="h4">Linked work</h3>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading links…" rows={2} />
      ) : found.data.length === 0 ? (
        <p>No work linked yet.</p>
      ) : (
        <ul>
          {found.data.map((link) => (
            <li key={link.id}>
              {LINK_KINDS[link.target_kind]} <code>{link.reference}</code> since{" "}
              {link.effective_from}
              {canManage && ending !== link.id && (
                <>
                  {" "}
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setEnding(link.id);
                    }}
                  >
                    End
                  </button>
                </>
              )}
              {ending === link.id && (
                <form
                  className="d-flex gap-1 mt-1"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void run(async () => {
                      await endLink(link.id, { effective_to: endOn, reason: reason.trim() }, csrf);
                      setEnding(null);
                      setReason("");
                      onChanged();
                    });
                  }}
                >
                  <input
                    type="date"
                    required
                    aria-label={`Last day ${link.reference} counts here`}
                    value={endOn}
                    onChange={(event) => {
                      setEndOn(event.currentTarget.value);
                    }}
                    className="form-control form-control-sm"
                  />
                  <input
                    required
                    aria-label={`Why end the link to ${link.reference}`}
                    placeholder="Reason"
                    maxLength={2000}
                    value={reason}
                    onChange={(event) => {
                      setReason(event.currentTarget.value);
                    }}
                    className="form-control form-control-sm"
                  />
                  <button
                    type="submit"
                    className="btn btn-sm"
                    disabled={busy || !endOn || !reason.trim()}
                  >
                    End link
                  </button>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
      {canManage && (
        <form
          className="row g-2 align-items-end"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await addLink(
                id,
                { reference: reference.trim(), effective_from: from || null, reason: null },
                csrf,
              );
              setReference("");
              onChanged();
            });
          }}
        >
          <div className="col-sm-5">
            <WorkItemField
              label="Link work"
              value={reference}
              onChange={setReference}
              kinds={["project", "epic", "issue", "merge_request"]}
              required
            />
          </div>
          <label className="d-block fw-medium">
            From
            <input
              type="date"
              value={from}
              onChange={(event) => {
                setFrom(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy || !reference.trim()}>
              Link
            </button>
          </div>
        </form>
      )}
      <h3 className="h4 mt-3">Delivery</h3>
      {delivery.data ? (
        <>
          <p className="mb-1">
            Issues: {String(delivery.data.issues_open)} open, {String(delivery.data.issues_closed)}{" "}
            closed, {String(delivery.data.issues_unknown)} not read. Merged:{" "}
            {String(delivery.data.merged)}
            {delivery.data.merge_requests_unknown > 0
              ? `, ${String(delivery.data.merge_requests_unknown)} not seen merged`
              : ""}
            .
          </p>
          <p className="text-secondary small mb-0">
            As read from GitLab and GitHub
            {delivery.data.read_at
              ? ` up to ${delivery.data.read_at.slice(0, 16).replace("T", " ")}`
              : ""}
            .{delivery.data.notes.map((note) => ` ${note}`).join("")}
          </p>
        </>
      ) : (
        <Loading label="Reading delivery…" rows={1} />
      )}
    </div>
  );
}

function shown(value: unknown): string {
  if (value === null || value === undefined || value === "") return "none";
  if (Array.isArray(value)) return value.map(String).join(", ") || "none";
  return typeof value === "string" ? value : JSON.stringify(value);
}

function Detail({
  id,
  version,
  canManage,
  csrf,
  onChanged,
}: {
  id: number;
  version: number;
  canManage: boolean;
  csrf: string;
  onChanged: () => void;
}) {
  const found = useLoad(`plan-item-${String(id)}#${String(version)}`, (signal) =>
    getItem(id, signal),
  );
  const products = useLoad(`plan-products#${String(version)}`, (signal) => listProducts(signal));
  const { problems, busy, run } = useChange();
  const [state, setState] = useState<PlanState | "">("");
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [product, setProduct] = useState("");
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading…" rows={3} />;
  const item = found.data;
  return (
    <section aria-labelledby="detail-title" className={cardClass}>
      <h2 id="detail-title" className="card-title">
        {LEVELS[item.level]}: {item.name}
      </h2>
      <dl className="row mb-2">
        <dt className="col-sm-3">State</dt>
        <dd className="col-sm-9">
          <Badge tone={STATE_TONES[item.state]}>{STATES[item.state]}</Badge>
        </dd>
        <dt className="col-sm-3">Priority</dt>
        <dd className="col-sm-9">{PRIORITIES[item.priority]}</dd>
        <dt className="col-sm-3">Dates</dt>
        <dd className="col-sm-9">{dates(item) || "None set"}</dd>
        <dt className="col-sm-3">Owner</dt>
        <dd className="col-sm-9">{item.owner ? personName(item.owner) : "Nobody"}</dd>
        {item.level === "initiative" && (
          <>
            <dt className="col-sm-3">Products</dt>
            <dd className="col-sm-9">{item.products.map((p) => p.name).join(", ") || "None"}</dd>
          </>
        )}
        {item.description && (
          <>
            <dt className="col-sm-3">Description</dt>
            <dd className="col-sm-9">{item.description}</dd>
          </>
        )}
      </dl>
      <Problems messages={problems} />
      {canManage && (
        <form
          className="row g-2 align-items-end mb-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await changeItem(
                item.id,
                {
                  ...(state ? { state } : {}),
                  ...(target ? { target_on: target } : {}),
                  reason: reason.trim() || null,
                },
                csrf,
              );
              setState("");
              setTarget("");
              setReason("");
              onChanged();
            });
          }}
        >
          <label className="d-block fw-medium">
            New state
            <select
              value={state}
              onChange={(event) => {
                setState(event.currentTarget.value as PlanState | "");
              }}
              className="form-select mt-1"
            >
              <option value="">Unchanged</option>
              {(Object.keys(STATES) as PlanState[]).map((s) => (
                <option key={s} value={s}>
                  {STATES[s]}
                </option>
              ))}
            </select>
          </label>
          <label className="d-block fw-medium">
            New target
            <input
              type="date"
              value={target}
              onChange={(event) => {
                setTarget(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="d-block fw-medium">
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
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy || (!state && !target)}>
              Change
            </button>
          </div>
        </form>
      )}
      {canManage && item.level === "initiative" && products.data && (
        <form
          className="d-flex gap-2 align-items-end mb-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              const name = product.trim();
              const existing = products.data?.find(
                (p) => p.name.toLowerCase() === name.toLowerCase(),
              );
              const chosen = existing ?? (await addProduct(name, csrf));
              await labelItem(item.id, [...item.products.map((p) => p.id), chosen.id], csrf);
              setProduct("");
              onChanged();
            });
          }}
        >
          <label className="fw-medium">
            Add a product label
            <input
              list="product-names"
              maxLength={100}
              value={product}
              onChange={(event) => {
                setProduct(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
            <datalist id="product-names">
              {products.data.map((p) => (
                <option key={p.id} value={p.name} />
              ))}
            </datalist>
          </label>
          <button type="submit" className="btn" disabled={busy || !product.trim()}>
            Label
          </button>
        </form>
      )}
      {(item.level === "initiative" || item.level === "milestone") && (
        <Work
          id={item.id}
          version={version}
          canManage={canManage}
          csrf={csrf}
          onChanged={onChanged}
        />
      )}
      {(item.level === "initiative" || item.level === "milestone") && (
        <Standing
          id={item.id}
          level={item.level}
          version={version}
          canManage={canManage}
          csrf={csrf}
          onChanged={onChanged}
        />
      )}
      <h3 className="h4">History</h3>
      {item.history.length === 0 ? (
        <p className="mb-0">
          Created {item.created_at.slice(0, 10)} by {personName(item.created_by)}; not changed
          since.
        </p>
      ) : (
        <ul className="mb-0">
          {item.history.map((c) => (
            <li key={c.id}>
              {c.changed_at.slice(0, 10)}, {personName(c.changed_by)}: {c.field.replace("_", " ")}{" "}
              from {shown(c.before)} to {shown(c.after)}
              {c.reason ? ` (${c.reason})` : ""}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Portfolios, programs, initiatives and milestones. */
export function PortfolioPage() {
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const canManage =
    session.status === "signed_in" && session.user.permissions.includes("portfolio:manage");
  const [version, setVersion] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const found = useLoad(`plan-items#${String(version)}`, (signal) => listItems(signal));

  return (
    <div className="stack-3">
      <PageHeader
        title="Portfolio"
        subtitle="Portfolios, programs, initiatives and milestones; the work stays in GitLab and GitHub."
        actions={
          canManage && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setAdding(true);
              }}
            >
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add to the plan
            </button>
          )
        }
      />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading the plan…" rows={4} />
      ) : (
        <>
          <section aria-labelledby="timeline-title" className={cardClass}>
            <h2 id="timeline-title" className="card-title">
              Timeline
            </h2>
            <Timeline items={found.data} selected={selected} onSelect={setSelected} />
          </section>
          <section aria-labelledby="tree-title" className={cardClass}>
            <h2 id="tree-title" className="card-title">
              Plan
            </h2>
            {found.data.length === 0 ? (
              <p className="mb-0">Nothing planned yet.</p>
            ) : (
              <Tree items={found.data} parent={null} selected={selected} onSelect={setSelected} />
            )}
          </section>
          {selected !== null && (
            <Detail
              id={selected}
              version={version}
              canManage={canManage}
              csrf={csrf}
              onChanged={() => {
                setVersion((v) => v + 1);
              }}
            />
          )}
          <Offcanvas
            open={adding}
            title="Add to the plan"
            onClose={() => {
              setAdding(false);
            }}
          >
            <NewItem
              items={found.data}
              csrf={csrf}
              onCreated={(id) => {
                setAdding(false);
                setSelected(id);
                setVersion((v) => v + 1);
              }}
            />
          </Offcanvas>
        </>
      )}
    </div>
  );
}
