import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ExchangeRate, PeopleRates, Rate } from "../api/finance";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const finance: CurrentUser = {
  ...analyst,
  roles: ["finance"],
  permissions: [...analyst.permissions, "rates:read", "rates:manage"],
};

const money = { actor: "user:3", user_id: 3, display_name: "Grace Hopper" };

const anaRate: Rate = {
  id: 1,
  person_id: 10,
  person: "Ana",
  kind: "employee",
  hourly_amount: "50.0000",
  currency: "USD",
  loaded_factor: "1.3000",
  loaded_hourly: "65.00000000",
  effective_from: "2026-01-01",
  note: null,
  created_by: money,
  created_at: "2026-11-30T10:00:00Z",
  ended_by: null,
  ended_at: null,
  end_reason: null,
};

const people: PeopleRates = {
  on: "2026-12-01",
  reporting_currency: "USD",
  people: [
    {
      person_id: 10,
      display_name: "Ana",
      active: true,
      rate: anaRate,
      conversion_missing: false,
    },
    { person_id: 11, display_name: "Ben", active: true, rate: null, conversion_missing: false },
  ],
  missing_rates: 1,
  missing_conversions: 0,
};

const eur: ExchangeRate = {
  id: 4,
  currency: "EUR",
  reporting_currency: "USD",
  rate: "1.0800000000",
  effective_from: "2026-01-01",
  source: "ECB",
  created_by: money,
  created_at: "2026-11-30T10:00:00Z",
  ended_by: null,
  ended_at: null,
  end_reason: null,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

const fiscal = {
  start_month: 1,
  period: {
    month: "2026-12-01",
    year: 2026,
    year_label: "FY2026",
    year_start: "2026-01-01",
    year_end: "2026-12-01",
    quarter: 4,
    quarter_label: "FY2026 Q4",
    quarter_start: "2026-10-01",
    quarter_end: "2026-12-01",
    short: false,
  },
  history: [],
};

describe("RatesPage", () => {
  it("flags people without a rate, adds a rate and ends an exchange rate", async () => {
    const user = userEvent.setup();
    let rateBody: unknown = null;
    let endBody: unknown = null;
    let fiscalBody: unknown = null;
    mockApi({
      "GET /api/v1/auth/me": () => json(finance),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/finance/currency": () => json({ currency: "USD", history: [] }),
      "GET /api/v1/organization/fiscal-calendar": () => json(fiscal),
      "POST /api/v1/organization/fiscal-calendar": (init) => {
        fiscalBody = JSON.parse(String(init?.body));
        return json({ ...fiscal, start_month: 7 }, 201);
      },
      "GET /api/v1/finance/people": () => json(people),
      "GET /api/v1/finance/rates?include_ended=false": () => json([anaRate]),
      "GET /api/v1/finance/exchange-rates?include_ended=false": () => json([eur]),
      "POST /api/v1/finance/rates": (init) => {
        rateBody = JSON.parse(String(init?.body));
        return json({ ...anaRate, id: 2, person_id: 11, person: "Ben" }, 201);
      },
      "POST /api/v1/finance/exchange-rates/4/end": (init) => {
        endBody = JSON.parse(String(init?.body));
        return json({ ...eur, ended_at: "2026-12-01T10:00:00Z", end_reason: "Typo" });
      },
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/rates"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "Rates", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText(/Costs are reported in/)).toBeInTheDocument();
    expect(
      await screen.findByText(/1 active person has no rate; their approved time will be unpriced/),
    ).toBeInTheDocument();
    expect(screen.getByText("No rate")).toBeInTheDocument();
    expect(screen.getAllByText("65 USD")[0]).toBeInTheDocument();
    expect(await screen.findByText("1 EUR = 1.08 USD")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Person"), "11");
    await user.selectOptions(screen.getByLabelText("Kind"), "contractor");
    await user.type(screen.getByLabelText("Hourly amount"), "80");
    const [rateFrom] = screen.getAllByLabelText("From");
    if (!rateFrom) throw new Error("no date input");
    await user.type(rateFrom, "2026-03-01");
    await user.click(screen.getByRole("button", { name: "Add rate" }));
    expect(rateBody).toEqual({
      person_id: 11,
      kind: "contractor",
      hourly_amount: "80",
      currency: "USD",
      loaded_factor: "1",
      effective_from: "2026-03-01",
      note: null,
    });
    expect(await screen.findByText("Ben has a rate from 2026-03-01.")).toBeInTheDocument();

    // The fiscal year starts in another month from the first such year.
    const year = screen.getByRole("region", { name: "Fiscal year" });
    expect(within(year).getByText("FY2026 Q4")).toBeInTheDocument();
    await user.selectOptions(within(year).getByLabelText("Start month"), "7");
    await user.click(within(year).getByRole("button", { name: "Change the fiscal year" }));
    expect(fiscalBody).toEqual({
      start_month: 7,
      effective_from: expect.stringMatching(/^\d{4}-07-01$/) as string,
      reason: null,
    });
    expect(await screen.findByText(/Fiscal years start in July from/)).toBeInTheDocument();

    const exchange = screen.getByRole("region", { name: "Exchange rates" });
    await user.click(within(exchange).getByRole("button", { name: "End" }));
    await user.type(within(exchange).getByLabelText(/Why end the EUR rate/), "Typo");
    await user.click(within(exchange).getByRole("button", { name: "End" }));
    expect(endBody).toEqual({ reason: "Typo" });
  });

  it("sets the reporting currency chosen by name", async () => {
    const user = userEvent.setup();
    let sent: unknown = null;
    mockApi({
      "GET /api/v1/auth/me": () => json(finance),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/finance/currency": () => json({ currency: null, history: [] }),
      "POST /api/v1/finance/currency": (init) => {
        sent = JSON.parse(String(init?.body));
        return json({ currency: "EUR", history: [] }, 201);
      },
      "GET /api/v1/organization/fiscal-calendar": () => json(fiscal),
      "GET /api/v1/finance/people": () => json({ ...people, reporting_currency: null }),
      "GET /api/v1/finance/rates?include_ended=false": () => json([anaRate]),
      "GET /api/v1/finance/exchange-rates?include_ended=false": () => json([]),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/rates"] });
    render(<RouterProvider router={router} />);

    const card = await screen.findByRole("region", { name: "Reporting currency" });
    const set = within(card).getByRole("button", { name: "Set the currency" });
    expect(set).toBeDisabled();
    await user.type(within(card).getByRole("combobox", { name: "Currency" }), "euro");
    await user.click(await within(card).findByRole("option", { name: "EUR Euro" }));
    await user.click(set);

    expect(await screen.findByText("Costs are reported in EUR.")).toBeInTheDocument();
    expect(sent).toEqual({ currency: "EUR", reason: null });
  });

  it("is read-only without rates:manage", async () => {
    mockApi({
      "GET /api/v1/auth/me": () =>
        json({ ...finance, permissions: [...analyst.permissions, "rates:read"] }),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/finance/currency": () => json({ currency: null, history: [] }),
      "GET /api/v1/organization/fiscal-calendar": () => json(fiscal),
      "GET /api/v1/finance/people": () => json({ ...people, reporting_currency: null }),
      "GET /api/v1/finance/rates?include_ended=false": () => json([anaRate]),
      "GET /api/v1/finance/exchange-rates?include_ended=false": () => json([]),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/rates"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByText(/No reporting currency is set/)).toBeInTheDocument();
    expect(await screen.findByText("No exchange rates yet.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add rate" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Set the currency" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Change the fiscal year" })).toBeNull();
  });
});
