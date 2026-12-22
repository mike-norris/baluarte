/** Control reviews (M28.2): each own control's review schedule and the reviews of it. */

import { getJson } from "./client";
import type { Accountable } from "./ownControls";
import { postJson } from "./send";

export type Unit = "weekly" | "monthly" | "quarterly" | "semiannual" | "annual";
export type Outcome = "works" | "does_not_work";
export type PeriodState = "reviewed" | "overdue" | "due" | "upcoming";

export const unitLabels: Record<Unit, string> = {
  weekly: "Every week",
  monthly: "Every month",
  quarterly: "Every quarter",
  semiannual: "Every half year",
  annual: "Every year",
};

export const outcomeLabels: Record<Outcome, string> = {
  works: "Works",
  does_not_work: "Does not work",
};

export const periodStateLabels: Record<PeriodState, string> = {
  reviewed: "Reviewed",
  overdue: "Overdue",
  due: "Due",
  upcoming: "Upcoming",
};

export interface ReviewPeriod {
  start: string;
  end: string;
  state: PeriodState;
  review_ids: number[];
  assessment_ids: number[];
}

export interface ControlReview {
  id: number;
  period_start: string;
  period_end: string;
  outcome: Outcome;
  note: string | null;
  version: number;
  evidence_item_ids: number[];
  reviewed_by: Accountable;
  reviewed_at: string;
  late: boolean;
}

export interface ReviewSchedule {
  control_id: number;
  key: string;
  name: string;
  reviewed: Unit | null;
  accountable: Accountable | null;
  can_review: boolean;
  periods: ReviewPeriod[];
  overdue: number;
  problem: ControlReview | null;
  reviews: ControlReview[];
}

export interface ReviewStanding {
  control_id: number;
  key: string;
  name: string;
  reviewed: Unit | null;
  accountable: Accountable | null;
  due: ReviewPeriod | null;
  overdue: ReviewPeriod[];
  next: ReviewPeriod | null;
  last_review: ControlReview | null;
  problem: ControlReview | null;
}

export interface ReviewStandings {
  today: string;
  controls: ReviewStanding[];
}

export interface ReviewInput {
  period_start: string;
  outcome: Outcome;
  note: string | null;
  evidence_item_ids: number[];
}

const reviewsOf = (controlId: number) => `/api/v1/own-controls/${String(controlId)}/reviews`;

export function getReviewSchedule(controlId: number, signal: AbortSignal): Promise<ReviewSchedule> {
  return getJson(reviewsOf(controlId), {}, signal);
}

export function reviewControl(
  controlId: number,
  input: ReviewInput,
  csrfToken: string,
): Promise<ReviewSchedule> {
  return postJson(reviewsOf(controlId), input, csrfToken);
}

export function getReviewStandings(signal: AbortSignal): Promise<ReviewStandings> {
  return getJson("/api/v1/control-reviews", {}, signal);
}

/** A period as "2026-10-01 to 2026-12-31". */
export function periodText(period: { start: string; end: string }): string {
  return `${period.start} to ${period.end}`;
}
