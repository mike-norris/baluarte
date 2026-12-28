-- Baluarte webhook relay on Supabase: the table (docs/WEBHOOK_RELAY.md).
--
-- Paste all of this into the Supabase dashboard's SQL Editor and click Run. It is safe to run
-- again.
--
-- For a second relay in the same project, named for example "bitbucket" (RELAY_NAME in the
-- function), first replace every baluarte_webhook_delivery below with
-- baluarte_webhook_delivery_bitbucket.
--
-- Each webhook delivery is kept exactly as GitHub or Bitbucket sent it (the body, and its
-- headers with its signature) until Baluarte collects it, then deleted. Anything never
-- collected is deleted after 7 days by the relay function. Only the relay function (the service role) can read or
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
