# Instance registry

Baluarte deployments check in once a day with the project's instance registry
([ADR-0033](../../docs/architecture/ADR-0033-instance-check-in.md)). This folder is the registry
itself, for whoever runs it. Operators of a Baluarte deployment do not need it.

The registry is a Supabase project of its own, holding nothing else:

- [`supabase/registry.sql`](supabase/registry.sql): the `baluarte_instance` table, the
  `baluarte_check_in` function that registers an instance or records its check-in, and a daily
  pg_cron job, `baluarte-archive-silent`, that archives instances silent for 90 days.
- [`supabase/index.ts`](supabase/index.ts): the `baluarte-registry` Edge Function that instances
  call. Its contract, `baluarte-checkin/v1`, is described at the top of the file.

## What it keeps

One row per instance: the token, when it registered and from which IP address, when it last
checked in and how many times, the level, the Baluarte version, the host name it sent, the IP
address of its last check-in, and, at the Extended level only, the repository count, git systems
and frameworks. When an instance moves from Extended to Limited, the Extended fields are cleared at
its next check-in. An archived instance that checks in again is active again under its token.

A token the registry does not know (for example after a restore) is treated as a new instance and
a new token is returned. One IP address can register at most 20 instances an hour.

Row-level security is on with no policies, and the table and functions are revoked from `anon`
and `authenticated`: nothing is readable or callable through the public API. Only the Edge
Function, with the project's secret key, calls `baluarte_check_in`.

## Set it up

1. Create a Supabase project for the registry. Use it for nothing else.
2. Under Database → Extensions, enable `pg_cron`.
3. In the SQL Editor, paste all of `supabase/registry.sql` and click Run. It is safe to run again.
4. Under Edge Functions, create a function named `baluarte-registry`, paste all of
   `supabase/index.ts`, turn off **Verify JWT**, and deploy. It needs no secrets of its own.
5. Check it:

   ```sh
   curl -s https://<project-ref>.supabase.co/functions/v1/baluarte-registry \
     -H 'Content-Type: application/json' \
     -d '{"contract":"baluarte-checkin/v1","token":null,"level":"limited","version":"0.0.0","host":null}'
   ```

   It answers `{"token": "...", "status": "registered"}`. Delete that row afterwards in the
   Table Editor.

The function's address, `https://<project-ref>.supabase.co/functions/v1/baluarte-registry`, is
built into each Baluarte release.

## Run the tests

`backend/tests/test_registry_sql.py` loads `registry.sql` into a throwaway PostgreSQL database and
checks registration, check-ins, the Limited and Extended fields, refusals, the registration limit,
archiving and the privileges. It runs with the backend's database tests
(`BALUARTE_TEST_DATABASE_URL`).
