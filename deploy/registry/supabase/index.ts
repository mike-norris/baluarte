// Baluarte instance registry on Supabase: the Edge Function (deploy/registry/README.md,
// ADR-0033).
//
// Deploy it as an Edge Function named baluarte-registry with "Verify JWT" turned off: instances
// have no key. It needs no secrets of its own.
//
// Contract baluarte-checkin/v1:
//   POST with a JSON body
//     {"contract": "baluarte-checkin/v1", "token": "<uuid>" | null,
//      "level": "limited" | "extended", "version": "0.9.0", "host": "baluarte.example.com" | null,
//      "repositories": 12, "git_systems": ["gitlab"], "frameworks": ["SOC 2"]}
//   (the last three only at the extended level) answers 200 with
//     {"token": "<uuid>", "status": "registered" | "checked_in" | "reactivated"}
//   or 400 for a body that does not fit, 429 when one address registers too many instances.
//
// The caller's IP address is the first address in X-Forwarded-For, as Supabase's gateway sets
// it. The table is written only through the baluarte_check_in function, as the service role.

const CONTRACT = "baluarte-checkin/v1";
const MAX_BODY = 4096;

const supabaseUrl = Deno.env.get("SUPABASE_URL") ?? "";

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

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "X-Baluarte-Checkin-Contract": CONTRACT },
  });
}

function callerIp(request: Request): string | null {
  const first = (request.headers.get("x-forwarded-for") ?? "").split(",")[0].trim();
  return /^[0-9a-fA-F:.]{2,45}$/.test(first) ? first : null;
}

function texts(value: unknown): string[] | null {
  if (value === undefined || value === null) return null;
  if (!Array.isArray(value) || value.length > 20) throw new Error("list");
  return value.map((item) => {
    if (typeof item !== "string" || item.length > 64) throw new Error("item");
    return item;
  });
}

function optional(value: unknown, kind: "string" | "number"): unknown {
  if (value === undefined || value === null) return null;
  if (typeof value !== kind) throw new Error(kind);
  return value;
}

Deno.serve(async (request) => {
  if (request.method !== "POST") return answer(405, { error: "POST only" });
  const raw = new Uint8Array(await request.arrayBuffer());
  if (raw.length > MAX_BODY) return answer(413, { error: "too large" });

  let args: Record<string, unknown>;
  try {
    const body = JSON.parse(new TextDecoder().decode(raw));
    if (body?.contract !== CONTRACT) return answer(400, { error: "unknown contract" });
    args = {
      p_token: optional(body.token, "string"),
      p_level: body.level,
      p_version: body.version,
      p_host: optional(body.host, "string"),
      p_ip: callerIp(request),
      p_repositories: optional(body.repositories, "number"),
      p_git_systems: texts(body.git_systems),
      p_frameworks: texts(body.frameworks),
    };
    const token = args.p_token;
    if (token !== null && !/^[0-9a-f-]{36}$/i.test(token as string)) args.p_token = null;
    if (args.p_repositories !== null && !Number.isInteger(args.p_repositories)) {
      return answer(400, { error: "body does not fit" });
    }
  } catch {
    return answer(400, { error: "body does not fit" });
  }

  const auth = serviceKey.startsWith("sb_secret_") ? {} : { Authorization: `Bearer ${serviceKey}` };
  const response = await fetch(`${supabaseUrl}/rest/v1/rpc/baluarte_check_in`, {
    method: "POST",
    headers: { apikey: serviceKey, ...auth, "Content-Type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!response.ok) return answer(502, { error: "registry unavailable" });
  const rows = await response.json();
  const row = Array.isArray(rows) ? rows[0] : null;
  if (row?.status === "too_many") return answer(429, { error: "too many registrations" });
  if (!row?.token) return answer(400, { error: "body does not fit" });
  return answer(200, { token: row.token, status: row.status });
});
