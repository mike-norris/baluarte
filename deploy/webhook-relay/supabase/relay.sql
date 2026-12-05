-- Baluarte webhook relay on Supabase: the table (docs/WEBHOOK_RELAY.md).
--
-- Paste all of this into the Supabase dashboard's SQL Editor and click Run. It is safe to run
-- again.
--
-- Each webhook delivery is kept exactly as GitHub sent it (the body, and GitHub's headers with
-- its signature) until Baluarte collects it, then deleted. Anything never collected is deleted
-- after 7 days by the relay function. Only the relay function (the service role) can read or
-- write the table: row-level security is on, with no policies.

create table if not exists public.baluarte_webhook_delivery (
  id bigint generated always as identity primary key,
  received_at timestamptz not null default now(),
  headers jsonb not null,
  body_base64 text not null,
  body_sha256 text not null check (body_sha256 ~ '^[0-9a-f]{64}$')
);

create index if not exists baluarte_webhook_delivery_received_at
  on public.baluarte_webhook_delivery (received_at);

alter table public.baluarte_webhook_delivery enable row level security;
revoke all on public.baluarte_webhook_delivery from anon, authenticated;
grant select, insert, delete on public.baluarte_webhook_delivery to service_role;
grant usage on sequence public.baluarte_webhook_delivery_id_seq to service_role;
