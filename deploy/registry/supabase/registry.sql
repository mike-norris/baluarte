-- Baluarte instance registry on Supabase: the table, the check-in function and the archive job
-- (deploy/registry/README.md, ADR-0033).
--
-- Paste all of this into the registry project's SQL Editor and click Run. It is safe to run
-- again.
--
-- One row per Baluarte instance. Only the service role (the Edge Function) can call
-- baluarte_check_in; nobody can read or write the tables through the public API: row-level
-- security is on, with no policies.

create table if not exists public.baluarte_instance (
  token uuid primary key default gen_random_uuid(),
  registered_at timestamptz not null default now(),
  registered_from inet,
  last_seen_at timestamptz not null default now(),
  check_ins bigint not null default 1,
  level text not null check (level in ('limited', 'extended')),
  version text not null,
  host text,
  ip inet,
  repositories integer,
  git_systems text[],
  frameworks text[],
  archived_at timestamptz
);

create index if not exists baluarte_instance_last_seen_at
  on public.baluarte_instance (last_seen_at) where archived_at is null;
create index if not exists baluarte_instance_registered_from
  on public.baluarte_instance (registered_from, registered_at);

alter table public.baluarte_instance enable row level security;
revoke all on public.baluarte_instance from public, anon, authenticated;

-- How many new instances one IP address may register in an hour.
create or replace function public.baluarte_registrations_per_hour() returns integer
  language sql immutable as $$ select 20 $$;

create or replace function public.baluarte_clean_list(items text[]) returns text[]
  language sql immutable as $$
    select coalesce(array_agg(distinct item order by item), '{}')
    from unnest(coalesce(items, '{}')) as item
    where item ~ '^[A-Za-z0-9][A-Za-z0-9 ._:()/+-]{0,63}$'
  $$;

-- Registers an unknown or missing token, otherwise records a check-in. Status: registered,
-- checked_in, reactivated, refused (bad input) or too_many (registration limit).
create or replace function public.baluarte_check_in(
  p_token uuid,
  p_level text,
  p_version text,
  p_host text,
  p_ip inet,
  p_repositories integer default null,
  p_git_systems text[] default null,
  p_frameworks text[] default null
) returns table (token uuid, status text)
  language plpgsql
  security definer
  set search_path = public, pg_temp
as $$
declare
  extended boolean := p_level = 'extended';
  host_value text := lower(nullif(btrim(p_host), ''));
  found_row public.baluarte_instance%rowtype;
begin
  if p_level is null or p_level not in ('limited', 'extended')
     or p_version is null or p_version !~ '^[0-9A-Za-z][0-9A-Za-z.+-]{0,39}$'
     or (host_value is not null and (length(host_value) > 253
         or host_value !~ '^[a-z0-9]([a-z0-9.:-]*[a-z0-9])?$'))
     or (extended and p_repositories is not null
         and (p_repositories < 0 or p_repositories > 10000000)) then
    return query select null::uuid, 'refused'::text;
    return;
  end if;

  if p_token is not null then
    select * into found_row from public.baluarte_instance i where i.token = p_token for update;
  end if;

  if found_row.token is null then
    if p_ip is not null and (
      select count(*) from public.baluarte_instance i
      where i.registered_from = p_ip and i.registered_at > now() - interval '1 hour'
    ) >= public.baluarte_registrations_per_hour() then
      return query select null::uuid, 'too_many'::text;
      return;
    end if;
    insert into public.baluarte_instance as i (
      registered_from, level, version, host, ip, repositories, git_systems, frameworks
    ) values (
      p_ip, p_level, p_version, host_value, p_ip,
      case when extended then p_repositories end,
      case when extended then public.baluarte_clean_list(p_git_systems) end,
      case when extended then public.baluarte_clean_list(p_frameworks) end
    ) returning i.token into found_row.token;
    return query select found_row.token, 'registered'::text;
    return;
  end if;

  update public.baluarte_instance i set
    last_seen_at = now(),
    check_ins = i.check_ins + 1,
    level = p_level,
    version = p_version,
    host = host_value,
    ip = p_ip,
    repositories = case when extended then p_repositories end,
    git_systems = case when extended then public.baluarte_clean_list(p_git_systems) end,
    frameworks = case when extended then public.baluarte_clean_list(p_frameworks) end,
    archived_at = null
  where i.token = found_row.token;
  return query select found_row.token,
    case when found_row.archived_at is null then 'checked_in' else 'reactivated' end;
end
$$;

-- Answers how many instances it archived.
create or replace function public.baluarte_archive_silent() returns integer
  language plpgsql
  security definer
  set search_path = public, pg_temp
as $$
declare
  archived integer;
begin
  update public.baluarte_instance set archived_at = now()
  where archived_at is null and last_seen_at < now() - interval '90 days';
  get diagnostics archived = row_count;
  return archived;
end
$$;

revoke all on function public.baluarte_check_in(uuid, text, text, text, inet, integer, text[], text[])
  from public, anon, authenticated;
revoke all on function public.baluarte_archive_silent() from public, anon, authenticated;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    grant execute on function
      public.baluarte_check_in(uuid, text, text, text, inet, integer, text[], text[])
      to service_role;
  end if;
end
$$;

-- The daily archive job, with pg_cron (Supabase: Database → Extensions → pg_cron).
do $$
begin
  if exists (select 1 from pg_available_extensions where name = 'pg_cron') then
    create extension if not exists pg_cron;
    perform cron.schedule(
      'baluarte-archive-silent', '17 3 * * *', 'select public.baluarte_archive_silent()'
    );
  else
    raise notice 'pg_cron is not available: run select public.baluarte_archive_silent() daily';
  end if;
end
$$;
