// Baluarte webhook relay on Supabase: the Edge Function (docs/WEBHOOK_RELAY.md).
//
// Paste all of this into a new Edge Function named baluarte-relay in the Supabase dashboard,
// turn off "Verify JWT" for it, and set the secret PULL_TOKEN to the pull token Baluarte shows.
//
// Contract baluarte-relay/v1:
//   POST (GitHub or Bitbucket): stores the delivery exactly as received; answers 202. No token.
//   GET  (Baluarte): ?limit=n (1-100, default 50) with "Authorization: Bearer <PULL_TOKEN>";
//                    the oldest deliveries first, as
//                    {"deliveries": [{id, received_at, headers, body_base64, body_sha256}],
//                     "waiting": <how many are stored>}.
//                    Deliveries older than 7 days are deleted first.
//   DELETE (Baluarte): ?ids=1,2,3 with the token; forgets those deliveries.
//
// The relay never holds the webhook secret and never parses a delivery: Baluarte checks the
// provider's signature itself.

const CONTRACT = "baluarte-relay/v1";
const MAX_BODY = 5 * 1024 * 1024;
const KEEP_DAYS = 7;
const KEPT_HEADERS = [
  "content-type",
  "user-agent",
  "x-github-event",
  "x-github-delivery",
  "x-github-hook-id",
  "x-github-hook-installation-target-id",
  "x-github-hook-installation-target-type",
  "x-hub-signature-256",
  // Bitbucket Cloud.
  "x-event-key",
  "x-request-uuid",
  "x-hook-uuid",
  "x-attempt-number",
  "x-hub-signature",
];

// Empty for a project's only relay. Secrets belong to the whole project, so a second relay in
// the same project (for another connection) gets a name, such as "bitbucket": it then reads the
// secret PULL_TOKEN_BITBUCKET and its own table baluarte_webhook_delivery_bitbucket (relay.sql).
const RELAY_NAME = "";
if (!/^[a-z0-9_]{0,20}$/.test(RELAY_NAME)) throw new Error("RELAY_NAME: a-z, 0-9 and _ only");
const suffix = RELAY_NAME ? `_${RELAY_NAME}` : "";

const supabaseUrl = Deno.env.get("SUPABASE_URL") ?? "";
const pullToken = Deno.env.get(`PULL_TOKEN${suffix.toUpperCase()}`) ?? "";
const table = `${supabaseUrl}/rest/v1/baluarte_webhook_delivery${suffix}`;

// The project's secret API key (SUPABASE_SECRET_KEYS, newer projects) or its legacy service
// role key; both are given to every function by Supabase.
function secretKey(): string {
  try {
    const keys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") ?? "{}");
    if (typeof keys?.default === "string" && keys.default) return keys.default;
  } catch {
    // not set, or not JSON: use the legacy key
  }
  return Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
}
const serviceKey = secretKey();

function rest(init: RequestInit = {}): RequestInit {
  // A legacy key is a JWT and goes in both headers; a new secret key only in apikey.
  const auth = serviceKey.startsWith("sb_secret_") ? {} : { Authorization: `Bearer ${serviceKey}` };
  return {
    ...init,
    headers: {
      apikey: serviceKey,
      ...auth,
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  };
}

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "X-Baluarte-Relay-Contract": CONTRACT },
  });
}

function base64(bytes: Uint8Array): string {
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(text);
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  return Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join("");
}

function allowed(request: Request): boolean {
  const given = (request.headers.get("authorization") ?? "").replace(/^Bearer\s+/i, "");
  if (pullToken.length < 20 || given.length !== pullToken.length) return false;
  let diff = 0;
  for (let i = 0; i < given.length; i++) diff |= given.charCodeAt(i) ^ pullToken.charCodeAt(i);
  return diff === 0;
}

async function store(request: Request): Promise<Response> {
  const github = request.headers.get("x-github-event") && request.headers.get("x-github-delivery");
  const bitbucket = request.headers.get("x-event-key") && request.headers.get("x-request-uuid");
  if (!github && !bitbucket) {
    return answer(400, { error: "not a GitHub or Bitbucket webhook delivery" });
  }
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (declared > MAX_BODY) return answer(413, { error: "too large" });
  const bytes = new Uint8Array(await request.arrayBuffer());
  if (bytes.length > MAX_BODY) return answer(413, { error: "too large" });
  const headers: Record<string, string> = {};
  for (const name of KEPT_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers[name] = value;
  }
  const row = { headers, body_base64: base64(bytes), body_sha256: await sha256(bytes) };
  const saved = await fetch(
    table,
    rest({ method: "POST", body: JSON.stringify(row), headers: { Prefer: "return=minimal" } }),
  );
  if (!saved.ok) {
    console.error("could not store a delivery", saved.status);
    return answer(500, { error: "could not store" });
  }
  return answer(202, { stored: true });
}

async function list(request: Request): Promise<Response> {
  const cutoff = new Date(Date.now() - KEEP_DAYS * 24 * 3600 * 1000).toISOString();
  await fetch(`${table}?received_at=lt.${cutoff}`, rest({ method: "DELETE" }));
  const asked = Number.parseInt(new URL(request.url).searchParams.get("limit") ?? "50", 10);
  const limit = Math.min(100, Math.max(1, Number.isFinite(asked) ? asked : 50));
  const found = await fetch(
    `${table}?order=id.asc&limit=${limit}&select=id,received_at,headers,body_base64,body_sha256`,
    rest({ headers: { Prefer: "count=exact" } }),
  );
  if (!found.ok) return answer(500, { error: "could not read" });
  const total = Number((found.headers.get("content-range") ?? "").split("/")[1]);
  return answer(200, {
    contract: CONTRACT,
    deliveries: await found.json(),
    waiting: Number.isFinite(total) ? total : null,
  });
}

async function forget(request: Request): Promise<Response> {
  const ids = (new URL(request.url).searchParams.get("ids") ?? "")
    .split(",")
    .filter((id) => /^[0-9]{1,18}$/.test(id))
    .slice(0, 100);
  if (ids.length === 0) return answer(400, { error: "no ids" });
  const deleted = await fetch(`${table}?id=in.(${ids.join(",")})`, rest({ method: "DELETE" }));
  if (!deleted.ok) return answer(500, { error: "could not delete" });
  return answer(200, { deleted: ids.length });
}

Deno.serve((request) => {
  if (!supabaseUrl || !serviceKey) return answer(500, { error: "not configured" });
  if (request.method === "POST") return store(request);
  if (!allowed(request)) return answer(401, { error: "unauthorized" });
  if (request.method === "GET") return list(request);
  if (request.method === "DELETE") return forget(request);
  return answer(405, { error: "method not allowed" });
});
