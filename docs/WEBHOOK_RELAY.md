# Webhook relay

Roadmap steps **M22.5** and **M31.5** (Bitbucket Cloud, [below](#bitbucket-cloud); [GITHUB_INTEGRATION.md](GITHUB_INTEGRATION.md#live-organization-m22), [ADR-0025](architecture/ADR-0025-github-live-organization.md)). This guide is written for whoever sets Baluarte up. You do not need to write code or use a command line: everything is done in web pages.

## Do you need a relay?

Baluarte reads GitHub on a schedule whether or not you set anything up here. A **webhook** makes GitHub tell Baluarte about changes as they happen, so evidence arrives in seconds instead of at the next scheduled collection.

GitHub sends webhooks over the internet. If Baluarte runs **inside a private network** (the usual case: a company network, a VPN, a laptop), GitHub cannot reach it. A **relay** solves that:

```
GitHub ──► relay on the internet ◄── Baluarte pulls every few seconds (from inside your network)
```

- GitHub sends each webhook to the relay, which keeps it exactly as received.
- Baluarte, from inside your network, collects what is waiting every few seconds. Nothing inbound is opened in your firewall: Baluarte only makes outgoing HTTPS requests, as it already does to GitHub.
- The relay never sees the webhook's secret. Baluarte checks GitHub's signature on every delivery itself, so a relay cannot invent or change a delivery.
- Once Baluarte has a delivery, the relay deletes it. Anything not collected is deleted after 7 days.

| Where Baluarte runs | Choose |
|---|---|
| GitHub can reach it from the internet (a public address with HTTPS) | **Directly** |
| Inside a private network | **Through a relay** (this guide) |
| Not sure | Through a relay: it works in both cases |

## What you need

- An **admin** account in Baluarte, and a GitHub connection already added (Connections page).
- Someone who can change the **GitHub App's settings** (an owner of the GitHub organization).
- A free **Supabase** account (supabase.com). Any other host can be used instead, following [the contract](#relay-contract) below; this guide uses Supabase because it needs no servers.

About 20 minutes. Keep two browser tabs open: Baluarte and Supabase.

## Step 1: create the relay on Supabase

1. Sign in at **supabase.com** and click **New project**. Name it, for example, `baluarte-relay`. Choose a region near your GitHub organization's users, and let Supabase generate the database password. You will not need the password again. Wait until the project is ready.
2. **Create the table.** In the left menu open **SQL Editor**. Open [`deploy/webhook-relay/supabase/relay.sql`](../deploy/webhook-relay/supabase/relay.sql), copy all of it, paste it into the editor and click **Run**. It should say it succeeded.
3. **Create the function.**
   1. In the left menu open **Edge Functions**, click **Deploy a new function**, then **Via Editor**.
   2. Name the function `baluarte-relay`.
   3. Replace everything in the editor with all of [`deploy/webhook-relay/supabase/index.ts`](../deploy/webhook-relay/supabase/index.ts).
   4. Click **Deploy function**. Deploying takes up to half a minute.
4. **Let GitHub call it.** In **Edge Functions**, open `baluarte-relay`, then its **Details** tab. Under **Function configuration** turn off **Verify JWT**, then save. GitHub does not send a Supabase login. The function checks its own token instead, and Baluarte checks GitHub's signature.
5. **Copy the function's address.** It looks like `https://<your project>.supabase.co/functions/v1/baluarte-relay`.

## Step 2: tell Baluarte about the relay

1. In Baluarte open **Connections**, find the GitHub connection and its **Webhook** panel.
2. Under *How GitHub reaches Baluarte* choose **Through a relay**.
3. Paste the function's address into **Relay address** and click **Use this relay**.
4. Baluarte shows a **pull token** once. Copy it.
5. Back in Supabase:
   1. Open **Edge Functions**, then **Secrets** (Edge Function Secrets).
   2. Add a secret with **Key** `PULL_TOKEN` and the token as its **Value**.
   3. Click **Save**. The function sees it at once; nothing needs redeploying.
6. In Baluarte click **Test relay**. It should say *The relay answered with 0 waiting*. If it does not, see [When something is wrong](#when-something-is-wrong).

## Step 3: turn on GitHub's webhook

1. In Baluarte's Webhook panel click **Set up webhook**. Baluarte shows a **secret** once, the **payload URL** (your relay's address) and the list of **events**. Keep this on screen.
2. On GitHub open the organization's **Settings**, then **GitHub Apps**, then the Baluarte App's **Configure** or **App settings** (an owner can also reach it from the owner's *Developer settings*).
3. Under **Webhook**:
   1. Tick **Active**.
   2. Set **Webhook URL** to the payload URL.
   3. Set **Webhook secret** to the secret.
   4. Save.
4. Open the App's **Permissions & events**, tick the events Baluarte listed under **Subscribe to events**, and save. GitHub may ask the organization to accept changed permissions; the events need no new permissions, since the App can already read what they are about.

If the organization is connected with a token instead of the App, add the webhook in the organization's **Settings**, then **Webhooks**, then **Add webhook**. Use the same URL and secret, content type `application/json`, and choose *Let me select individual events*.

GitHub sends a `ping` straight away. Within a few seconds Baluarte's Webhook panel lists it under *Latest deliveries* with *Via: Relay* and status *Ignored* (a ping needs no reading). From now on, a merged pull request, a release or a changed setting appears within about half a minute.

To check the whole path yourself, add a label on GitHub: open any repository, then **Issues**, then **Labels**, then **New label**, give it any name and click **Create label**. Within a few seconds the panel lists a `label` delivery with *Via: Relay* and status *Processed*. Delete the label afterwards if you like; that is a delivery too.

## Bitbucket Cloud

A Bitbucket connection (M31.5) uses the same relay, set up the same way, from its own **Webhook** panel on the Connections page. Only step 3 differs:

1. In Baluarte's Webhook panel click **Set up webhook**. Keep the secret, the URL and the events on screen.
2. On Bitbucket open a repository, then **Repository settings** (at the bottom of the left menu), then **Webhooks**, then **Add webhook**. You need to be the repository's administrator. On the Free plan a webhook belongs to one repository, so add one to each repository whose changes should arrive at once; the others are read on schedule. Where the workspace's settings offer **Webhooks**, one workspace webhook covers every repository instead.
3. Give it a title such as `Baluarte`, set **URL** to the URL Baluarte showed and **Secret** to the secret, tick **Active**, choose **Choose from a full list of triggers**, tick the events Baluarte listed (under *Repository*: Push, Updated, Build status created, Build status updated; under *Pull request*: Merged, Approved, Approval removed), and save.

Bitbucket sends no `ping`. To check the whole path, push a commit to the repository, to any branch: within a few seconds the panel lists a `repo:push` delivery with *Via: Relay* and status *Processed*. Bitbucket shows each delivery under the webhook's **View requests**.

Branch restrictions and permissions have no webhook events on Bitbucket: scheduled collection reads them.

### A second relay in the same Supabase project

One relay serves one connection. Secrets belong to the whole Supabase project, so to run the GitHub connection's relay and a Bitbucket connection's relay in one project, give the second one a name, for example `bitbucket`:

1. In a copy of [`relay.sql`](../deploy/webhook-relay/supabase/relay.sql), replace every `baluarte_webhook_delivery` with `baluarte_webhook_delivery_bitbucket`, and run it.
2. Deploy a second function, for example `baluarte-relay-bitbucket`, from [`index.ts`](../deploy/webhook-relay/supabase/index.ts) with `const RELAY_NAME = "bitbucket";` near the top. Turn off **Verify JWT** for it too.
3. Save its pull token as the secret `PULL_TOKEN_BITBUCKET` instead of `PULL_TOKEN`.

A separate Supabase project for each relay works as well and needs no changes.

## When something is wrong

The Webhook panel shows when Baluarte last pulled, what is waiting at the relay, how many deliveries it accepted and refused, and the last error.

| The panel says | What to do |
|---|---|
| *the relay refused the pull token* | The `PULL_TOKEN` secret in Supabase is not the token Baluarte showed. Click **New pull token** and put the new one in Supabase. |
| *nothing answers at the relay's address (404)* | Check the address: it ends with `/functions/v1/baluarte-relay` and the function is deployed. |
| *the relay answered 401* on **Test relay**, while GitHub's deliveries also fail | **Verify JWT** is still on for the function (step 1.4). |
| *the relay answered 500* | The table is missing: run `relay.sql` again (step 1.2). |
| *set up the webhook secret first* | Click **Set up webhook** (step 3). Deliveries wait at the relay until then. |
| *could not be reached* | Baluarte cannot make outgoing HTTPS requests to Supabase. Ask your network team to allow `*.supabase.co`. If your network requires a proxy, set `HTTPS_PROXY` for Baluarte's worker. |
| Deliveries counted as **refused** | *Latest refused* says why. Usually the signature did not match: the secret on GitHub is not the one Baluarte showed. Click **Rotate secret** and put the new secret on GitHub. |

On GitHub, the App's **Advanced** tab lists every delivery and the relay's answer. A delivery the relay stored shows `202`. **Redeliver** sends one again; Baluarte records each delivery once, so a repeat does nothing.

**Free Supabase projects** pause after a week without activity. Baluarte's pulls every few seconds keep the project active while Baluarte runs. If the project was paused anyway, restore it from the Supabase dashboard. GitHub's deliveries during the pause failed; scheduled collection reads what they were about.

To stop: click **Stop using the relay** in Baluarte, turn the webhook off on GitHub, and delete the Supabase project.

## What is stored, and where

| Where | What | For how long |
|---|---|---|
| The relay | Each delivery's body as GitHub sent it (it holds repository names, logins and titles of changes) and its GitHub headers, including the signature | Until Baluarte collects it (seconds), at most 7 days |
| Baluarte | The pull token, sealed like other secrets; for each delivery its ID, event, repository and the body's SHA-256, never the body | As other evidence |

The webhook secret stays in Baluarte and on GitHub; the relay never has it.

## Relay contract

Any host can be a relay: a cloud function, a small container, an API gateway with a queue. It needs one HTTPS address that answers three requests. The contract is `baluarte-relay/v1`; the Supabase function is one implementation of it.

| Request | From | Answer |
|---|---|---|
| `POST <address>` with a GitHub or Bitbucket delivery | GitHub or Bitbucket Cloud | Store the raw body and these headers exactly as received: `content-type`, `user-agent`, `x-github-event`, `x-github-delivery`, `x-github-hook-id`, `x-github-hook-installation-target-id`, `x-github-hook-installation-target-type`, `x-hub-signature-256` (GitHub); `x-event-key`, `x-request-uuid`, `x-hook-uuid`, `x-attempt-number`, `x-hub-signature` (Bitbucket). Answer `202` quickly. Refuse bodies over 5 MiB (`413`). No token |
| `GET <address>?limit=<n>` with `Authorization: Bearer <pull token>` | Baluarte | `200` with `{"deliveries": [{"id", "received_at", "headers", "body_base64", "body_sha256"}], "waiting": <total stored>}`, oldest first, at most `n` (1 to 100). `headers` is an object of lower-case names. `id` is a string or number unique at the relay. Delete anything older than 7 days first. `401` for a wrong token |
| `DELETE <address>?ids=<id>,<id>` with the token | Baluarte | Delete those deliveries; `200` |

Baluarte sends `X-Baluarte-Relay-Contract: baluarte-relay/v1` with each request. It checks each body against its SHA-256 and GitHub's signature, records it once per GitHub delivery ID, and only then asks the relay to delete it. A relay that loses an acknowledgement and lists a delivery again does no harm.

## How Baluarte pulls

- Each worker checks for relays that are due between jobs (`BALUARTE_RELAY_POLL_SECONDS`, default 10, at least 2). A relay is pulled by one worker at a time. A worker busy with a long collection pulls once it finishes; with more than one worker, another pulls meanwhile.
- Each pull asks for up to 50 deliveries; when 50 came back, the next pull follows at once.
- A delivery Baluarte accepted (acted on, ignored, or already seen) or refused for good (signature, headers, not JSON, damaged body) is deleted at the relay. Refusals are counted, not recorded; the panel shows the latest one's GitHub delivery ID, time and reason.
- When the webhook secret cannot be read, nothing is deleted and the pull stops until it can.
- The relay's address must be HTTPS on a public address, checked like a connection's address, when it is saved and before each pull. It is pulled with no cookies or redirects. The token is sent only to that address.
- Setting the relay, a new pull token and removing it are audited (`connection.webhook_relay_set`, `connection.webhook_relay_removed`), never with the token. Removing the connection forgets its relay too.

API: `PUT`, `DELETE /api/v1/connections/{id}/webhook/relay` and `POST /api/v1/connections/{id}/webhook/relay/test` (`settings:manage`); `GET /api/v1/connections/{id}/webhook` includes the relay. The sandbox never pulls a relay.
