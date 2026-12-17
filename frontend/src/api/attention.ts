/** Messages of the attention strip a person has put aside (docs/UX_REVIEW.md). */

import { getJson } from "./client";
import { sendJson } from "./send";

export interface Acknowledgement {
  key: string;
  level: number;
  until: string;
}

const ACKNOWLEDGEMENTS = "/api/v1/attention/acknowledgements";

export async function listAcknowledgements(signal?: AbortSignal): Promise<Acknowledgement[]> {
  const body = await getJson<{ items: Acknowledgement[] }>(ACKNOWLEDGEMENTS, undefined, signal);
  return body.items;
}

export function acknowledge(
  key: string,
  level: number,
  csrf: string,
): Promise<Acknowledgement | null> {
  return sendJson<Acknowledgement>("PUT", `${ACKNOWLEDGEMENTS}/${key}`, { level }, csrf);
}
