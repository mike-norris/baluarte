import type { ReactNode } from "react";
import { Link } from "react-router";

import { DashboardDefinition, ReportDefinition } from "./Definitions";
import { ShowMe } from "./ShowMe";

/** Where a topic sits in the guide's table of contents: the sidebar's product areas (M19.5). */
export type HelpGroup =
  | "Start here"
  | "GitLab and Baluarte"
  | "Overview"
  | "Connections and inventory"
  | "Templates and bulk changes"
  | "Policies and findings"
  | "Compliance and evidence"
  | "Portfolios"
  | "Time and approvals"
  | "Finance and closing"
  | "Reports"
  | "Administration";

export const helpGroups: readonly HelpGroup[] = [
  "Start here",
  "GitLab and Baluarte",
  "Overview",
  "Connections and inventory",
  "Templates and bulk changes",
  "Policies and findings",
  "Compliance and evidence",
  "Portfolios",
  "Time and approvals",
  "Finance and closing",
  "Reports",
  "Administration",
];

export interface HelpTopic {
  slug: string;
  title: string;
  /** One line for the table of contents. */
  summary: string;
  group: HelpGroup;
  /** The app pages this topic explains, as path prefixes; "/" matches only the dashboard. */
  paths: readonly string[];
  body: ReactNode;
}

/** Numbered steps. */
function Steps({ children }: { children: ReactNode }) {
  return <ol className="mb-3">{children}</ol>;
}

/** A short aside that stands out from the text. */
function Note({ children }: { children: ReactNode }) {
  return (
    <div className="alert alert-info" role="note">
      {children}
    </div>
  );
}

function Table({
  head,
  rows,
}: {
  head: readonly string[];
  rows: readonly (readonly ReactNode[])[];
}) {
  return (
    <div className="table-responsive mb-3">
      <table className="table table-vcenter card-table border">
        <thead>
          <tr>
            {head.map((cell) => (
              <th key={cell}>{cell}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {row.map((cell, column) => (
                <td key={column}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A link to another topic of the guide. */
function See({ topic, children }: { topic: string; children: ReactNode }) {
  return <Link to={`/help/${topic}`}>{children}</Link>;
}

export const helpTopics: readonly HelpTopic[] = [
  {
    slug: "getting-started",
    title: "Getting started",
    summary: "What Baluarte does, the first steps after setup, and finding your way around.",
    group: "Start here",
    paths: ["/"],
    body: (
      <>
        <p>
          Baluarte watches a self-managed GitLab instance for you. It reads GitLab with a read-only
          token, checks every group and project against the security <strong>baselines</strong> you
          choose, and keeps a record of what it saw and when, so you can prove your posture to an
          auditor later. It does not replace GitLab&apos;s own settings: it tells you where they are
          missing or have drifted, and keeps the evidence.
        </p>
        <h2 className="h3">The cycle</h2>
        <Steps>
          <li>
            <strong>Discover.</strong> Baluarte lists the groups and projects the token can see and
            reads their settings, changes, labels and time logs on a schedule.
          </li>
          <li>
            <strong>Judge.</strong> Each rule of each applied baseline is checked for each project.
            A rule that fails opens a <strong>finding</strong>.
          </li>
          <li>
            <strong>Decide.</strong> Fix the finding in GitLab, plan a fix in Baluarte, waive it
            with a time-limited <strong>exception</strong>, or take the project out of monitoring
            with a reason.
          </li>
          <li>
            <strong>Prove.</strong> Export evidence, build an audit package or download the auditor
            report for any period.
          </li>
        </Steps>
        <h2 className="h3">First steps for an administrator</h2>
        <p>
          On a new installation, sign in as <code>admin</code> and choose a new password (
          <See topic="sign-in">Signing in</See>). Then:
        </p>
        <Steps>
          <li>
            In <Link to="/settings">Settings</Link>, connect your identity provider, or plan to give
            people local accounts instead.
          </li>
          <li>
            In <Link to="/settings">Settings</Link>, check the GitLab connection with{" "}
            <strong>Test connection</strong>. The token needs only <code>read_api</code>.
          </li>
          <li>
            Map your identity provider groups to Baluarte roles, so people get the right access when
            they sign in (<See topic="roles">Roles and access</See>).
          </li>
          <li>
            In <Link to="/governance">Governance</Link>, choose{" "}
            <strong>Use the recommended baseline</strong> and apply it to the GitLab instance (
            <See topic="baselines">Baselines</See>).
          </li>
          <li>
            Wait for the next discovery and evaluation. The freshness indicator in the header shows
            when GitLab was last read.
          </li>
          <li>
            Work through <Link to="/findings">Findings</Link>, starting with high severity.
          </li>
          <li>Turn on two-person review in Settings before your evidence is used in an audit.</li>
        </Steps>
        <h2 className="h3">Finding your way around</h2>
        <ul>
          <li>
            <strong>Home</strong> opens on what your role looks at first: <em>My week</em> for your
            own time, <em>Team pulse</em> for managers, <em>Fix queue</em> for security,{" "}
            <em>Audit readiness</em> for auditors, <em>Month close</em> for finance and{" "}
            <em>System health</em> for administrators. With several roles you get several, and Home
            remembers the one you chose last.
          </li>
          <li>
            The sidebar holds seven areas: <strong>Home</strong>, <strong>Fix</strong> (findings,
            exceptions, fixes), <strong>Change</strong> (baselines, templates, change sets, labels,
            releases), <strong>Audit</strong> (controls, evidence, assessments, the audit log),{" "}
            <strong>Plan</strong> (portfolio, reports, metrics), <strong>Team</strong> (time,
            timesheets, capacity, cost) and <strong>Admin</strong>. Each area&apos;s pages are tabs
            at the top. You see only the areas and pages your role allows.
          </li>
          <li>
            The search box at the top jumps to a project, a finding number or a page, and starts
            common actions: type &quot;log&quot;, &quot;approve&quot;, &quot;exception&quot; or
            &quot;change set&quot;. Press <kbd>⌘K</kbd> (<kbd>Ctrl</kbd>+<kbd>K</kbd>) or{" "}
            <kbd>/</kbd> to focus it, <kbd>g</kbd> then <kbd>h</kbd>, <kbd>d</kbd>, <kbd>r</kbd> or{" "}
            <kbd>f</kbd> to open Home, Posture, the Inbox or Findings, and <kbd>?</kbd> to list the
            shortcuts.
          </li>
          <li>
            <strong>View as of a past date</strong>, in the header, shows pages as they stood on
            that date, from the evidence recorded then. A banner says so while it is on.
          </li>
          <li>The help button in the header opens the topic for the page you are on.</li>
          <li>
            On a phone you can read every page and decide what is waiting for you; creating and
            editing are done on a larger screen.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "sandbox",
    title: "The sandbox",
    summary: "Try Baluarte with fictional data: who to sign in as, what to look at, what is off.",
    group: "Start here",
    paths: [],
    body: (
      <>
        <p>
          The sandbox is a separate deployment of Baluarte filled with fictional data: Tidewater
          Ledger, a made-up payments company with a GitLab instance and a GitHub organization.
          Nobody in it is real, and it is not connected to any provider. A <strong>Sandbox</strong>{" "}
          mark in the header of every page and <strong>[Sandbox]</strong> in the title say so.
        </p>
        <h2 className="h3">Who to sign in as</h2>
        <p>Choose a person on the sign-in page; no password is needed.</p>
        <Table
          head={["Person", "Role", "Try"]}
          rows={[
            [
              "Jordan Ellis",
              "Compliance manager (administrator)",
              "The Compliance home: our controls, the changes to ask for and requests sent; evidence snapshots and page captures.",
            ],
            [
              "Alex Rivera",
              "Administrator",
              "Baselines, templates and the change set waiting for approval; people and settings.",
            ],
            [
              "Morgan Lee",
              "Manager",
              "The timesheet waiting for approval, the missing week, what Omar still has to fix in GitLab, the manager space and the portfolio.",
            ],
            [
              "Fran Okafor",
              "Finance",
              "Closed months and their adjustment, rates, the pending classification, the label map and its coverage, and cost exports.",
            ],
            [
              "Riley Brooks",
              "Finance (controller)",
              "Approve or reject a label map Fran proposes; never their own.",
            ],
            [
              "Avery Chen",
              "Auditor",
              "Controls, evidence items, the approved assessment and audit packages.",
            ],
            [
              "Sam Patel",
              "Analyst (security)",
              "Findings and their owners, exceptions (one close to expiry) and the issue register.",
            ],
            [
              "Dana Kim",
              "Analyst (developer)",
              "My time and timesheets, including a rejected week; time is booked to work items, not projects.",
            ],
            [
              "Omar Haddad",
              "Analyst (time in GitLab)",
              "Fix in GitLab: a correction Morgan asked for, a missing week and an unlabelled issue; Done in GitLab, then Checking until confirmed.",
            ],
          ]}
        />
        <h2 className="h3">What is in it</h2>
        <ul>
          <li>
            GitLab and GitHub settings that are deliberately mixed, so findings, change evidence and
            the issue register have something to show. They were read by the same collection jobs
            and rule engine a live deployment uses.
          </li>
          <li>
            About three months of time, recorded in Baluarte and logged in GitLab, with approvals, a
            rejection and a correction.
          </li>
          <li>
            Rates, classifications, a label map with epics and labels in GitLab, two closed months
            and a portfolio with teams, risks and a budget.
          </li>
          <li>Dates are relative to the day the sandbox was started.</li>
        </ul>
        <h2 className="h3">Try it as the compliance manager</h2>
        <ol>
          <li>As Jordan Ellis, add a control of your own in Our controls, decided by rules.</li>
          <li>Add a rule to the baseline with the form and preview it on current data.</li>
          <li>
            In Changes to request, save each change as a request; open one as a GitLab issue and
            copy another as text.
          </li>
          <li>
            <strong>Collect again</strong> at the bottom of that page: the fictional GitLab and
            GitHub act as if the people you asked made each sent change, and the requests turn done.
          </li>
          <li>
            Add a snapshot of a project&apos;s settings and a picture of a browser tab as evidence.
          </li>
        </ol>
        <h2 className="h3">What is switched off</h2>
        <p>
          Adding a connection, collecting from a real provider, writing to GitLab or GitHub, sending
          notifications, shipping the audit log and webhooks are refused. Everything else works as
          in a live deployment, including permissions and two-person review. Exports work, and every
          manifest is marked <code>sandbox</code>, so its output can never pass as evidence.
        </p>
        <Note>
          To start again from nothing, delete the sandbox and its volume and start it again; see{" "}
          <code>docs/SANDBOX.md</code>.
        </Note>
      </>
    ),
  },
  {
    slug: "results",
    title: "Reading results",
    summary: "Pass, fail, unknown, unsupported and excepted, and why a result can be unknown.",
    group: "Start here",
    paths: [],
    body: (
      <>
        <p>
          Every rule, for every project, has one result. Baluarte only says a project passes or
          fails when it can back that with a recent reading from GitLab.
        </p>
        <Table
          head={["Result", "Meaning"]}
          rows={[
            [
              <strong key="o">Pass</strong>,
              "The project meets the rule, as GitLab last reported it.",
            ],
            [<strong key="o">Fail</strong>, "It does not. A failing rule opens a finding."],
            [
              <strong key="o">Unknown</strong>,
              "Baluarte could not decide, so it does not guess. Unknown never counts as compliant.",
            ],
            [
              <strong key="o">Unsupported</strong>,
              "This GitLab lacks the feature the rule checks, for example a feature of a higher tier.",
            ],
            [
              <strong key="o">Excepted</strong>,
              "A failure waived by an approved exception that has not expired.",
            ],
          ]}
        />
        <h2 className="h3">Why a result is unknown</h2>
        <p>The result names the reason. The common ones:</p>
        <ul>
          <li>
            <strong>The collection is stale or failed.</strong> GitLab has not been read
            successfully recently. Check the freshness indicator and the GitLab connection.
          </li>
          <li>
            <strong>The project is missing or inaccessible.</strong> It was deleted, or the token
            can no longer see it.
          </li>
          <li>
            <strong>The capability was not detected.</strong> Baluarte has not yet confirmed that
            this GitLab can answer the question.
          </li>
          <li>
            <strong>Incomplete ancestry.</strong> A group above the project could not be read, so a
            baseline applied there may be missing.
          </li>
          <li>
            <strong>The evidence does not check out.</strong> The stored reading no longer matches
            its digest, so it is not trusted.
          </li>
        </ul>
        <h2 className="h3">What each result shows</h2>
        <p>
          A result shows what the rule <strong>expected</strong>, what was <strong>observed</strong>
          , where the value came from in GitLab, and when GitLab last confirmed it. The observed
          value is hidden whenever the result is unknown or unsupported, so an untrusted value is
          never shown as current.
        </p>
        <Note>
          Results are evidence for your control objectives, not a certification. Your compliance
          owner decides what they mean for SOC 2, ISO 27001 or NIST 800-53.
        </Note>
      </>
    ),
  },
  {
    slug: "sign-in",
    title: "Signing in",
    summary: "Single sign-on, GitHub, local accounts and the built-in admin account.",
    group: "Start here",
    paths: ["/sign-in", "/change-password", "/accounts"],
    body: (
      <>
        <p>Baluarte offers three ways to sign in, and a deployment can use any of them together.</p>
        <Table
          head={["Way", "How it works"]}
          rows={[
            [
              "Single sign-on",
              "Your organization's identity provider, such as GitLab, Okta or Entra ID. Roles come from its groups, mapped in Settings.",
            ],
            [
              "GitHub",
              <>
                Members of one GitHub organization, with roles from its teams. See{" "}
                <Link to="/help/github-sign-in">Setting up GitHub sign-in</Link>.
              </>,
            ],
            [
              "Local account",
              "A username and password kept by Baluarte, for when there is no identity provider or it cannot be reached. An administrator gives it its roles.",
            ],
          ]}
        />
        <h2 className="h3">The built-in admin account</h2>
        <p>
          A new installation has one local account, <code>admin</code>, with the default password
          from the quickstart. That password only lets you choose a new one. Sign in straight away:
          until you do, anyone who can reach Baluarte can.
        </p>
        <p>
          <code>admin</code> is shared and its username is well known, so it is not a good account
          for daily work. While it can sign in, administrators see a message in the attention strip
          and the compliance profile shows the control{" "}
          <strong>The built-in administrator is disabled or deleted</strong>
          as not met. Give each administrator their own account, through single sign-on or a local
          account, then disable or delete <code>admin</code>.
        </p>
        <h2 className="h3">Managing local accounts</h2>
        <p>
          Administrators of the default workspace manage local accounts under{" "}
          <strong>Admin → Accounts</strong>: create one with a temporary password, give it roles in
          each workspace, reset its password, disable it for a while or delete it. The person
          chooses their own password at their next sign-in. Changing roles, a reset, disabling and
          deleting all sign the person out, so the change applies at once.
        </p>
        <ul>
          <li>Nobody can disable, delete or reset the password of their own account.</li>
          <li>
            The last enabled local administrator stays while no identity provider group or GitHub
            team is mapped to administrators, so there is always a way in.
          </li>
          <li>
            A deleted account&apos;s audit events and records keep its name, and its username can be
            used again.
          </li>
        </ul>
        <h2 className="h3">Passwords</h2>
        <ul>
          <li>
            At least 12 characters, not a common password, and not containing your username. A few
            unrelated words make a good one.
          </li>
          <li>
            After 5 wrong passwords in a row the account is locked for 15 minutes. Every refusal
            says the same thing, so nobody can learn which usernames exist.
          </li>
          <li>
            Change your own password from the account menu. Doing so signs you out of every other
            browser.
          </li>
          <li>
            When <strong>Require MFA</strong> is on in Settings → Compliance, local accounts also
            give a code from an authenticator app.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "github-sign-in",
    title: "Setting up GitHub sign-in",
    summary: "Let members of a GitHub organization sign in, with roles from its teams.",
    group: "Administration",
    paths: [],
    body: (
      <>
        <p>
          People in a GitHub organization can sign in with their GitHub account. Baluarte asks
          GitHub who they are and which of the organization&apos;s teams they are in, and the teams
          decide their roles, as identity provider groups do. Someone outside the organization, or
          in none of the mapped teams, cannot sign in.
        </p>
        <h2 className="h3">Before you start</h2>
        <ul>
          <li>You are an owner of the GitHub organization, to create the OAuth App and teams.</li>
          <li>You are an administrator in Baluarte&apos;s default workspace.</li>
          <li>
            Baluarte has its secret key (<code>BALUARTE_SECRET_KEY_FILE</code>), which encrypts the
            client secret. Settings says so if it is missing.
          </li>
        </ul>
        <h2 className="h3">1. Create the OAuth App on GitHub</h2>
        <Steps>
          <li>
            Open <code>github.com/organizations/your-org/settings/applications</code> and choose{" "}
            <strong>New OAuth App</strong>. Creating it under the organization rather than your own
            account keeps it working if you leave.
          </li>
          <li>
            Fill in the form:
            <Table
              head={["Field", "Value"]}
              rows={[
                [
                  "Application name",
                  "Baluarte, or a name people will recognize when GitHub asks them to authorize it",
                ],
                ["Homepage URL", "Baluarte's address, such as https://baluarte.example.com"],
                [
                  "Authorization callback URL",
                  <>
                    Baluarte&apos;s address followed by <code>/api/v1/auth/github/callback</code>.{" "}
                    <strong>Settings → GitHub sign-in</strong> shows the exact value with a Copy
                    button.
                  </>,
                ],
                ["Enable Device Flow", "Leave it off"],
              ]}
            />
          </li>
          <li>
            Choose <strong>Register application</strong>.
          </li>
          <li>
            Choose <strong>Generate a new client secret</strong> and copy it straight away: GitHub
            shows it only once. Note the <strong>Client ID</strong> too.
          </li>
        </Steps>
        <h2 className="h3">2. Choose the teams</h2>
        <p>
          Use teams you already have, or create them on the organization&apos;s{" "}
          <strong>Teams</strong> tab and add people to them directly. For example:
        </p>
        <Table
          head={["Team", "Role in Baluarte"]}
          rows={[
            [<code key="a">baluarte-admins</code>, "Administrator"],
            [<code key="b">baluarte-analysts</code>, "Analyst"],
            [<code key="c">baluarte-auditors</code>, "Auditor"],
          ]}
        />
        <p>
          Baluarte uses each team&apos;s slug, the last part of its address{" "}
          <code>github.com/orgs/your-org/teams/team-slug</code>. A person gets every role whose
          teams they are in.
        </p>
        <h2 className="h3">3. Turn it on in Baluarte</h2>
        <Steps>
          <li>
            Open <Link to="/settings">Settings</Link> and, under <strong>GitHub sign-in</strong>,
            choose <strong>Set up GitHub sign-in</strong>.
          </li>
          <li>
            Enter the organization, the client ID, the client secret and the teams for each role,
            then choose <strong>Save GitHub sign-in</strong>.
          </li>
          <li>
            The sign-in page now offers <strong>Sign in with GitHub</strong>. The first time, GitHub
            asks each person to authorize the app.
          </li>
        </Steps>
        <Note>
          Try it in a private window before you sign out, so a mistake in the teams cannot lock you
          out.
        </Note>
        <h2 className="h3">What GitHub shares</h2>
        <ul>
          <li>
            Baluarte asks only for <code>read:org</code>: enough to see the person&apos;s membership
            and teams. It cannot read code or change anything on GitHub.
          </li>
          <li>
            It reads the person&apos;s GitHub user ID, login, name and public email, then revokes
            the token. Baluarte keeps no GitHub token.
          </li>
          <li>
            People are recognized by their GitHub user ID, so changing their login does not make a
            new account.
          </li>
          <li>
            A GitHub sign-in is its own account. Someone who also signs in with single sign-on or a
            local account has a separate account for each, with the roles each one&apos;s mapping
            gives.
          </li>
        </ul>
        <h2 className="h3">Other workspaces</h2>
        <p>
          The teams in Settings give roles in the default workspace. Each other workspace maps its
          own under <Link to="/workspaces">Workspaces</Link> → <strong>Edit</strong> →{" "}
          <strong>GitHub teams</strong>. Teams and identity provider groups are kept apart: a team
          never gets the roles of a group with the same name.
        </p>
        <h2 className="h3">Multi-factor authentication</h2>
        <p>
          GitHub does not tell Baluarte whether a person used a second factor. With{" "}
          <strong>Require MFA</strong> on in Settings → Compliance, people who sign in with GitHub
          then give a code from an authenticator app, as local accounts do. To require GitHub&apos;s
          own two-factor authentication too, turn it on in the organization&apos;s settings on
          GitHub.
        </p>
        <h2 className="h3">If sign-in does not work</h2>
        <Table
          head={["What you see", "What to check"]}
          rows={[
            [
              "GitHub says the redirect_uri is not associated with this application",
              "The OAuth App's callback URL must match the one in Settings exactly, including http or https and the port.",
            ],
            [
              "Your account is not in a group or team that has access",
              "The person must be an active member of the organization (not an open invitation) and in at least one mapped team, spelled as its slug. The audit log's auth.login_failed event says which: not_an_organization_member or no_mapped_team.",
            ],
            [
              "Sign-in could not be completed",
              "The client secret may be wrong or was regenerated on GitHub; enter the new one in Settings. The audit log's reason starts with token_.",
            ],
            [
              "No Sign in with GitHub button",
              "GitHub sign-in is not saved yet, or has no client secret.",
            ],
          ]}
        />
        <h2 className="h3">Setting it in the deployment instead</h2>
        <p>
          Set <code>BALUARTE_GITHUB_SIGNIN_ORGANIZATION</code>,{" "}
          <code>BALUARTE_GITHUB_SIGNIN_CLIENT_ID</code>,{" "}
          <code>BALUARTE_GITHUB_SIGNIN_CLIENT_SECRET_FILE</code> and at least one of{" "}
          <code>BALUARTE_GITHUB_SIGNIN_ADMIN_TEAMS</code>, <code>_ANALYST_TEAMS</code>,{" "}
          <code>_AUDITOR_TEAMS</code>, <code>_MANAGER_TEAMS</code> or <code>_FINANCE_TEAMS</code>{" "}
          (comma-separated slugs). Settings then shows them read-only.
        </p>
      </>
    ),
  },
  {
    slug: "roles",
    title: "Roles and access",
    summary: "What administrators, analysts, auditors and managers can each do.",
    group: "Start here",
    paths: [],
    body: (
      <>
        <p>
          Roles come from your identity provider: an administrator maps provider groups to roles in
          Settings, and you get them when you sign in. A local account has the roles an
          administrator gave it (<See topic="sign-in">Signing in</See>). A person can hold more than
          one role.
        </p>
        <Table
          head={["Role", "Can"]}
          rows={[
            [
              "Administrator",
              "Everything: settings, write tokens, approving exceptions and plans, the audit log and Baluarte's own compliance.",
            ],
            [
              "Analyst",
              "Read everything monitored; propose baselines, mappings and exclusions; request exceptions; create remediation, label and issue plans; build audit packages; tag projects.",
            ],
            [
              "Auditor",
              "Read everything monitored; export evidence, build audit packages and the auditor report; read the audit log and Baluarte's own compliance. Changes nothing.",
            ],
            [
              "Manager",
              "Read everything monitored, the manager space and time summaries; see time per person for the groups assigned to them; tag projects. Cannot change baselines, settings or exceptions.",
            ],
          ]}
        />
        <h2 className="h3">Two-person review</h2>
        <p>
          When review is required, whoever proposes a change cannot approve it. That covers baseline
          and mapping changes, monitoring exclusions, exceptions, label taxonomies and every plan
          that would change GitLab. Items waiting for a decision are under{" "}
          <Link to="/inbox">Inbox</Link>.
        </p>
        <p>
          The page or button for an action you are not allowed is hidden, and the server refuses it
          regardless.
        </p>
      </>
    ),
  },
  {
    slug: "daily-work",
    title: "Dashboard and waiting for you",
    summary: "Your daily view of posture, and everything waiting for you.",
    group: "Start here",
    paths: ["/inbox", "/posture"],
    body: (
      <>
        <h2 className="h3">Posture</h2>
        <p>
          <Link to="/posture">Posture</Link> shows the latest evaluation: whether it ran, how many
          rule results pass, fail or are unknown, and open findings by severity. Each number links
          to the list behind it.
        </p>
        <h2 className="h3">Inbox</h2>
        <p>
          The <Link to="/inbox">Inbox</Link> lists every decision and task waiting for you, from
          every area. The count beside it in the menu, and in the browser tab, says how many; it
          turns red, with a message in the attention strip under the header, while anything is
          overdue.
        </p>
        <ul>
          <li>
            <strong>Your tasks:</strong> a timesheet to submit or fix, a month to close, and
            findings you own that are due within a week.
          </li>
          <li>
            <strong>Decisions:</strong> what others proposed that you may decide, such as baseline
            and mapping changes, plans, change sets, exceptions, evidence, assessments,
            classifications and timesheets. What you proposed is under Proposed by you, because
            someone else decides it.
          </li>
        </ul>
        <Steps>
          <li>Press the button on a row to open the item where it is decided.</li>
          <li>
            Approve it, or reject it with a note. A plan&apos;s approval names its digest, so it
            covers exactly the steps you saw.
          </li>
          <li>Approved changes take effect at once and are recorded in the audit log.</li>
        </Steps>
        <p>
          With notifications on, Baluarte sends a daily reminder for items waiting longer than a few
          days, and a weekly digest (<See topic="settings">Settings</See>).
        </p>
      </>
    ),
  },
  {
    slug: "gitlab-gaps",
    title: "Gaps in GitLab that Baluarte covers",
    summary: "What GitLab leaves to you, by tier, and how Baluarte fills each gap.",
    group: "GitLab and Baluarte",
    paths: [],
    body: (
      <>
        <p>
          GitLab enforces settings one group or project at a time, and several controls auditors ask
          about need GitLab Premium or Ultimate. Baluarte works the same on every tier. It checks
          the whole instance against one baseline, records evidence with digests, and keeps reviewed
          decisions with their reasons.
        </p>
        <Note>
          Baluarte <strong>detects and records</strong>; it does not block a push or a merge. Where
          GitLab can enforce a control on your tier, turn it on in GitLab too, and use Baluarte to
          prove it stays on everywhere.
        </Note>
        <Table
          head={["The gap in GitLab", "How Baluarte covers it", "Where"]}
          rows={[
            [
              "Settings are per project or group. Nothing shows which of hundreds of projects are public, have an unprotected default branch, or lack two-factor sign-in.",
              "One versioned baseline, applied to the instance or a group and inherited below, checks every project and opens a finding for each gap.",
              <Link key="w" to="/governance">
                Governance
              </Link>,
            ],
            [
              "On GitLab Free, GitLab records no audit events for setting changes such as project visibility or branch protection. Audit events need Premium or Ultimate.",
              "Every reading is kept as an observation with a SHA-256 digest, so you can show how a setting stood on any past date. Every decision in Baluarte is in its audit log.",
              <Link key="w" to="/evidence">
                Evidence
              </Link>,
            ],
            [
              "On GitLab Free, a project cannot require merge request approvals. Approval rules need Premium or Ultimate.",
              "The change rules check every merge request merged into the default branch: approved by someone other than its author, its pipeline passed, and only reviewed code deployed to production. Direct pushes are found and counted as unreviewed.",
              <Link key="w" to="/merged-changes">
                Changes
              </Link>,
            ],
            [
              "GitLab shows settings as they are now, not as they were during an audit period.",
              "Pick a past date in the header to see results, findings and controls as they stood then. Evidence packages cover a period and sample changes reproducibly.",
              <See key="w" topic="evidence">
                Evidence
              </See>,
            ],
            [
              "GitLab has no evidence package or report mapped to SOC 2, ISO 27001 or NIST 800-53 for every tier.",
              "Rules are mapped to framework controls. Export evidence per control, build an audit package with a change sample, or download the auditor report PDF, all verifiable offline.",
              <Link key="w" to="/controls">
                Controls
              </Link>,
            ],
            [
              "A setting GitLab does not meet can only be fixed or ignored; there is no record of an accepted risk.",
              "Exceptions waive one rule for one project with a justification, a second person's approval and an expiry of at most a year. When it expires, the finding reopens.",
              <Link key="w" to="/exceptions">
                Exceptions
              </Link>,
            ],
            [
              "Group labels are inherited, but nothing keeps names, colours and descriptions the same across top-level groups.",
              "One label taxonomy for every group, drift reported where it happens (missing, misnamed, misplaced, duplicate, wrong colour), and reviewed plans that fix it in GitLab.",
              <Link key="w" to="/labels">
                Labels
              </Link>,
            ],
            [
              "GitLab records time spent, but does not flag closed issues with commits and no time logged, or closed issues without an estimate.",
              "Closed-issue rules label issues missing time and set estimates from time spent, through reviewed plans. Time is summarized by group, label, milestone and tag, with timecards.",
              <Link key="w" to="/manager/time">
                Time
              </Link>,
            ],
            [
              "Groups follow how code is organized, not how teams report. Posture across teams that share groups is hard to compare.",
              "Tags such as team=payments group projects across the hierarchy. The manager space rolls posture, change review, label drift and time up by group or tag, with trends.",
              <Link key="w" to="/manager">
                Manager
              </Link>,
            ],
            [
              "Fixing many projects by hand leaves no plan, no second approver and no proof that each change took effect.",
              "Remediation plans list each change with its evidence, need a second person's approval of the exact digest, and, when allowed, apply each step once and read it back.",
              <Link key="w" to="/fixes">
                Remediation
              </Link>,
            ],
            [
              "Sandbox and personal projects sit next to production code, and leaving them out of a review is undocumented.",
              "Exclusions from monitoring carry a justification and are reviewed. Excluded projects stay listed and flagged, so an auditor sees what was left out and why.",
              <Link key="w" to="/inventory">
                Inventory
              </Link>,
            ],
            [
              "GitLab Ultimate's security policies (required scans and approval policies) are configured per group, with no single view of which projects they reach.",
              "On Ultimate, Baluarte reads the policies and shows which projects each reaches, and the security policy rules check that the required scans and approvals apply.",
              <Link key="w" to="/governance/gitlab-security-policies">
                Security policies
              </Link>,
            ],
          ]}
        />
        <h2 className="h3">Checks that work on every tier</h2>
        <p>
          The recommended baseline uses only rules that work on GitLab Free: project visibility,
          default branch protection, merge request approval settings, privileged members and
          inactive accounts, two-factor sign-in, project access token lifetime, the three change
          rules, and whether everyone with privileged access still uses it. On Free, set the
          approval rule&apos;s minimum to 0 to check only the approval settings, and rely on the
          change rules for proof of review. The two security policy rules are offered only when
          GitLab can report security policies.
        </p>
        <h2 className="h3">What Baluarte cannot see</h2>
        <ul>
          <li>
            Only what the token can see. A token that is not a GitLab administrator sees only its
            user&apos;s groups and projects; Posture and every export say which population was
            covered.
          </li>
          <li>
            Only what GitLab reports. Where a feature is missing on your tier or version, the result
            is unsupported or unknown, never a pass.
          </li>
          <li>
            On GitLab Free, Baluarte&apos;s audit log is the only record of a change it applies.
            Keep it, and ship it to your log platform (<See topic="audit-log">Audit log</See>).
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "inventory",
    title: "Inventory and monitoring scope",
    summary: "The groups and projects Baluarte sees, how fresh they are, and leaving some out.",
    group: "Connections and inventory",
    paths: ["/inventory"],
    body: (
      <>
        <p>
          <Link to="/inventory">Inventory</Link> lists every group and project the GitLab token can
          see, with when each was last read and any error reading it. Open one to see its details,
          its findings and the baselines that apply to it. Exclusions are listed on the{" "}
          <ShowMe to="/inventory" target="inventory-scope">
            Scope tab
          </ShowMe>
          .
        </p>
        <ul>
          <li>
            <strong>Archived projects</strong> are listed but never checked.
          </li>
          <li>
            <strong>Missing or inaccessible</strong> projects were not found, or were refused, at
            the last discovery. Their results become unknown.
          </li>
          <li>
            <strong>Freshness</strong> says when each kind of collection last succeeded. A failed
            collection is never hidden behind an older success.
          </li>
        </ul>
        <h2 className="h3">Leaving projects out of monitoring</h2>
        <p>
          Research, sandbox and personal projects often should not be judged against your baselines.
          To leave them out:
        </p>
        <Steps>
          <li>
            Open the project or group and choose <strong>Exclude from monitoring</strong>. You can
            also exclude every personal-namespace project at once.
          </li>
          <li>Give a justification. It is kept with the exclusion and shown to auditors.</li>
          <li>
            With review on, someone else approves it before it takes effect, as for baseline
            changes.
          </li>
        </Steps>
        <p>
          An excluded project stays in the inventory, flagged. It gets no results, its open findings
          resolve, and exports list it with the exclusion in force. Exclusion changes nothing in
          GitLab and deletes no evidence. Ending an exclusion brings the projects back at the next
          evaluation; it needs a reason but no second person, because it widens monitoring.
        </p>
      </>
    ),
  },
  {
    slug: "findings",
    title: "Findings",
    summary: "Failing rules, what they show, and the ways to deal with one.",
    group: "Policies and findings",
    paths: ["/findings"],
    body: (
      <>
        <p>
          A finding is opened when a rule fails for a project, and stays open until a later
          evaluation shows the project passes. It keeps its history, so the same problem returning
          reopens the same finding.
        </p>
        <p>
          <Link to="/findings">Findings</Link> can be filtered by state, result, severity, baseline,
          rule, project, owner and deadline. Open one to see the expected and observed values, where
          the value came from, every result over time, and the evidence behind it.
        </p>
        <p>
          The filters are under{" "}
          <ShowMe to="/findings" target="findings-filters">
            More filters
          </ShowMe>
          . To fix one rule everywhere, list findings{" "}
          <ShowMe to="/findings" target="findings-group">
            By rule
          </ShowMe>{" "}
          and plan one fix for all of its projects.
        </p>
        <h2 className="h3">Owners and deadlines</h2>
        <p>
          When a finding opens, its deadline is that day plus the days set for its severity in
          Settings (by default critical 7, high 30, medium 90, low 180). The finding&apos;s owner,
          an administrator, or a manager of the project&apos;s groups may change the owner or the
          deadline on the finding&apos;s page, giving a reason; each change is kept with the finding
          and in the audit log.
        </p>
        <p>
          A finding still open after its deadline is <strong>overdue</strong>. Overdue findings are
          marked in the list, counted on Posture and in the manager space, and, when notifications
          are on, sent once a day to the chosen channels and to each owner by email. A reopened
          finding gets a new deadline.
        </p>
        <h2 className="h3">Dealing with a finding</h2>
        <Table
          head={["If", "Then"]}
          rows={[
            [
              "It should be fixed",
              "Fix it in GitLab, or create a remediation plan for visibility and branch protection. The finding resolves at the next evaluation after GitLab is read again.",
            ],
            [
              "It is an accepted risk for now",
              <>
                Choose <strong>Request an exception</strong> with a justification and an expiry (
                <See topic="exceptions">Exceptions</See>).
              </>,
            ],
            [
              "The project should not be judged at all",
              <>
                Exclude it from monitoring (<See topic="inventory">Inventory</See>).
              </>,
            ],
            [
              "The rule is wrong for everyone",
              <>
                Propose a baseline change (<See topic="baselines">Baselines</See>).
              </>,
            ],
          ]}
        />
        <p>
          Findings are resolved, never deleted. A resolved finding records why: the project now
          passes, the rule no longer applies, the project was archived or excluded.
        </p>
      </>
    ),
  },
  {
    slug: "changes",
    title: "Merged changes",
    summary: "Merged merge requests, direct pushes and deployments, with their review evidence.",
    group: "Policies and findings",
    paths: ["/merged-changes"],
    body: (
      <>
        <p>
          Configuration rules say how a project is set up today. An auditor testing change
          management asks something else: for each change that reached the default branch, who
          approved it, did its pipeline pass, and what was deployed.{" "}
          <Link to="/merged-changes">Changes</Link> answers that per change.
        </p>
        <Table
          head={["Kind", "What it is"]}
          rows={[
            ["Merge request", "A merge request merged into the project's default branch."],
            ["Direct push", "A commit on the default branch that no merged merge request brought."],
            ["Deployment", "A successful deployment to a production environment."],
          ]}
        />
        <p>Each change is judged:</p>
        <ul>
          <li>
            <strong>Review:</strong> approved by enough people other than its author. A direct push
            fails unless your baseline allows it.
          </li>
          <li>
            <strong>Pipeline:</strong> the newest pipeline for its last commit succeeded, with
            passing tests when the baseline requires them.
          </li>
          <li>
            <strong>Deployment:</strong> what went to production was a reviewed change.
          </li>
        </ul>
        <p>
          The three change rules in a baseline (<code>changes-reviewed</code>,{" "}
          <code>changes-pipeline-passed</code> and <code>deployments-reviewed</code>) fail a project
          when any change in their window fails. Administrators name the production environments in
          Settings.
        </p>
      </>
    ),
  },
  {
    slug: "control-reviews",
    title: "Control reviews",
    summary: "Who confirms each of your controls works, how often, and what is due or missed.",
    group: "Policies and findings",
    paths: ["/control-reviews"],
    body: (
      <>
        <p>
          Each of your own controls is reviewed by its <strong>accountable person</strong> on a
          fixed schedule from how often it is checked. Controls checked continuously are reviewed
          every quarter. Weeks run Monday to Sunday and months are calendar months; quarters, halves
          and years follow your fiscal year.
        </p>
        <ul>
          <li>
            The accountable person opens the control in <Link to="/own-controls">Our controls</Link>{" "}
            and chooses <strong>Review this control</strong>: whether it works, a note, and any
            evidence the control already has. Saying it does not work needs a note, and shows the
            control here as <strong>owner reports a problem</strong> until a later review says it
            works.
          </li>
          <li>
            A review not done by the end of its period is <strong>overdue</strong>. It stays due
            until it is done, and doing it late never moves later due dates.
          </li>
          <li>
            An assessment of the control, once approved, also counts as its review for the period it
            was approved in.
          </li>
          <li>
            A control with no accountable person shows <strong>no one to ask</strong>. Change the
            control to choose someone. Retired and not applicable controls are not reviewed.
          </li>
          <li>Reviews are never changed. To correct one, review the period again.</li>
          <li>
            Due and missed reviews appear in the accountable person&apos;s Inbox and on the
            compliance home. With the <strong>Control reviews</strong> notification on, the person
            is also emailed once when a review is due and once when it is overdue.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "evidence-calendar",
    title: "Evidence calendar",
    summary: "What is due when: reviews, evidence going stale, records to review and exceptions.",
    group: "Policies and findings",
    paths: ["/evidence-calendar"],
    body: (
      <>
        <p>
          One list of what is due in the coming days, with anything overdue first. Choose how far
          ahead to look (90 days by default) and export the list as CSV for your own calendar.
        </p>
        <ul>
          <li>
            <strong>Control reviews</strong> due, missed, and the next one coming.
          </li>
          <li>
            <strong>Evidence freshness</strong>: accepted evidence that goes stale, or went stale in
            the last 90 days and has no correction. Restricted evidence is listed only for evidence
            reviewers and whoever added it.
          </li>
          <li>
            Controls <strong>met outside Baluarte</strong> or <strong>out of scope</strong> that
            reach the date their record is to be reviewed by.
          </li>
          <li>
            <strong>Exceptions</strong> ending: policy and template exceptions, and operating
            profile exceptions for those who can see them.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "own-controls",
    title: "Our controls",
    summary: "Your organization's own controls, the rules that decide them and their status.",
    group: "Policies and findings",
    paths: ["/own-controls"],
    body: (
      <>
        <p>
          <Link to="/own-controls">Our controls</Link> keeps your organization&apos;s own control
          catalogue, by your own IDs and names, with an owner and how often each is checked.
        </p>
        <ul>
          <li>
            The <strong>accountable person</strong> is someone with a Baluarte account who will be
            asked to review the control. The owner&apos;s title or team, such as &quot;Head of
            Engineering&quot;, is kept alongside.
          </li>
        </ul>
        <ul>
          <li>
            A control is <strong>met</strong> when every result of the baseline rules you chose for
            it passes or is excepted, the same way framework controls are judged. Without rules it
            is <strong>not covered</strong>, unless you record that it is met outside Baluarte or
            not applicable, with a review date.
          </li>
          <li>
            The SOC 2, ISO 27001 and NIST 800-53 controls you map it to are a crosswalk for reports
            and exports. They never change whether your control is met.
          </li>
          <li>
            Every change adds a version; nothing is overwritten. Changing which rules decide a
            control, how it is met, or retiring it needs a reason and, where review is required,
            someone else&apos;s approval. Names, descriptions, owners, the accountable person and
            how often it is checked change at once.
          </li>
          <li>
            A control&apos;s page lists its <strong>evidence</strong>: items added for it, and items
            for the framework controls it maps to. <strong>Add evidence</strong> there starts an
            evidence item for the control. Its <strong>assessments</strong> are listed there too;
            <strong>Assess this control</strong> starts one.
          </li>
          <li>
            <strong>Import a spreadsheet</strong> (CSV or Excel) to add or change many at once.
            Start from the template: one control per row with your ID, name, owner, frequency, the
            rules that decide it (by name) and framework controls such as &quot;SOC 2 CC8.1&quot;.
            You see what each row does before anything is saved, and nothing is imported while any
            row has a problem. On a control you already have, an empty cell keeps what it says now;
            write None to clear it.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "controls",
    title: "Controls",
    summary: "SOC 2, ISO 27001 and NIST 800-53 controls, and how rules support them.",
    group: "Policies and findings",
    paths: ["/controls"],
    body: (
      <>
        <p>
          <Link to="/controls">Controls</Link> lists the controls of each framework and their status
          from the latest evaluation of the rules mapped to them. Open one to see the mapped rule
          types, results per rule and the failing projects.
        </p>
        <ul>
          <li>
            A control is <strong>met</strong> when every result of its mapped rules passes or is
            excepted, <strong>not met</strong> when one fails, and <strong>unknown</strong> when
            none fails but some cannot be decided.
          </li>
          <li>
            A control with no applied rule has no automated evidence. Add the rule to a baseline, or
            record how it is met another way.
          </li>
        </ul>
        <h2 className="h3">Changing the mapping</h2>
        <p>
          The built-in mapping is guidance. Your compliance owner can change it: add or remove a
          rule type from a control, or choose <strong>Mark not applicable</strong> or manual with a
          justification and a review-by date. Changes follow the same review as baseline changes and
          are listed in every export.
        </p>
        <p>
          <strong>Export evidence for this control</strong> exports just the results, findings and
          exceptions behind one control (<See topic="evidence">Evidence</See>).
        </p>
      </>
    ),
  },
  {
    slug: "baselines",
    title: "Baselines",
    summary: "The rules every project is checked against, where they apply, and changing them.",
    group: "Policies and findings",
    paths: ["/governance", "/policies", "/policy-versions"],
    body: (
      <>
        <p>
          A <strong>baseline</strong> is a named, versioned set of rules. It applies to nothing
          until it is assigned to the GitLab instance, a group or a project; groups and projects
          below inherit it. An assignment pins one exact version, so saving a new version never
          silently changes what is enforced.
        </p>
        <h2 className="h3">Starting with the recommended baseline</h2>
        <Steps>
          <li>
            In <Link to="/governance">Governance</Link>, choose{" "}
            <strong>Use the recommended baseline</strong>. It turns on every rule that works on any
            GitLab tier, with values chosen for a typical audit.
          </li>
          <li>
            Adjust values where your organization differs, then propose it.{" "}
            <strong>In plain words</strong>, under the form, says each rule as a sentence as you
            change it, and <strong>Preview on current data</strong> shows which projects it would
            fail before you save.
          </li>
          <li>Assign it to the GitLab instance, or to the groups it should cover.</li>
          <li>With review on, another person approves each change before it takes effect.</li>
        </Steps>
        <h2 className="h3">Rules</h2>
        <Table
          head={["Rule", "Checks"]}
          rows={[
            ["Project visibility", "The project is private or internal, as allowed."],
            ["Protected default branch", "A protection covers the default branch."],
            [
              "Merge request approvals",
              "The project requires approvals, authors cannot approve their own, and pushes reset approvals.",
            ],
            [
              "Privileged members",
              "Few Maintainers and Owners, and no blocked or deactivated account keeps access.",
            ],
            ["Two-factor required", "A group above the project, or the instance, requires it."],
            ["Access token lifetime", "Project access tokens expire within the limit."],
            [
              "Changes reviewed, pipeline passed, deployments reviewed",
              <>
                Every change in the window was reviewed and passed its pipeline (
                <See topic="changes">Merged changes</See>).
              </>,
            ],
            [
              "Required scans and approval policies",
              "GitLab Ultimate security policies run the required scans and require approvals.",
            ],
            [
              "Label consistency",
              <>
                No drift from the label taxonomy (<See topic="labels">Labels</See>).
              </>,
            ],
          ]}
        />
        <h2 className="h3">Coverage and changes</h2>
        <ul>
          <li>
            The <strong>Rule coverage</strong> card shows how many rule types are in force and which
            controls have no automated evidence. <strong>Add recommended rules</strong> adds any you
            are missing to a new version.
          </li>
          <li>
            Each version shows what changed from the last, who proposed it and who approved it.
            Removing a rule resolves its findings as no longer applying.
          </li>
          <li>
            GitLab security policies, which GitLab itself enforces on Ultimate, are listed under
            Governance with the projects each reaches.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "templates",
    title: "Configuration templates",
    summary: "Exact settings for repositories, where they apply and where each value comes from.",
    group: "Templates and bulk changes",
    paths: ["/governance/templates", "/governance/change-sets"],
    body: (
      <>
        <p>
          A <strong>configuration template</strong> names exactly how repositories should be set up:
          visibility, default branch protection, merge request approvals, GitHub security features
          and label consistency. A baseline says what is acceptable; a template says what to set.
          Assigning a template changes nothing on GitLab or GitHub yet, and it does not make a
          project compliant: baselines still judge that.
        </p>
        <h2 className="h3">Versions and inheritance</h2>
        <p>
          Saving changed YAML under a name adds its next version; saved versions never change. A
          template can extend one exact version of another with <code>extends</code>, such as{" "}
          <code>base-repository@2</code>, and replaces the settings it names.
        </p>
        <h2 className="h3">Where templates apply</h2>
        <Steps>
          <li>
            In <Link to="/governance/templates">Change, Templates</Link>, assign a version to the
            whole connection, a group or a project. Each holds one template.
          </li>
          <li>
            For each setting, the nearest assignment that sets it decides: the project&apos;s own,
            then its group and that group&apos;s parents, then the connection.
          </li>
          <li>
            An assignment can override settings for its target, with a reason of at least 20
            characters.
          </li>
          <li>
            Look up a project to see every setting in force, which template, version and assignment
            decided it, and what it replaced.
          </li>
        </Steps>
        <p>
          Some settings have no equivalent on a provider, or depend on its plan; the page lists
          which.
        </p>
        <h2 className="h3">Drift</h2>
        <p>
          Each setting in force is compared with what was last collected: <strong>aligned</strong>,{" "}
          <strong>drift</strong>, <strong>excepted</strong>, <strong>unknown</strong> when the
          evidence cannot tell (never counted as aligned), or <strong>unsupported</strong> when the
          provider or plan has no such setting. <strong>Alignment</strong> sums this up for the
          connection by template and group and lists the projects needing attention.
        </p>
        <p>
          To let one project differ from one setting for a while, request an exception on its
          drifting row with a justification. Someone else approves or rejects it; it waives that
          drift until it ends, and the page flags those ending within 14 days. To keep one, choose{" "}
          <strong>Reassess</strong>: a new request, approved afresh, that replaces it once approved.
        </p>
        <p>
          To put drift right, choose <strong>Propose a fix</strong> on a project&apos;s drift, or
          for every drifting project under Alignment. It builds a change set from each
          project&apos;s own templates and overrides, to review and approve like any other.
        </p>
        <p>
          An assignment can also <strong>propose fixes for drift automatically</strong>. After each
          evaluation, Baluarte builds such a change set for what that assignment decides. People
          still approve and apply it; a rejected proposal is not repeated unless the drift changes.
        </p>
        <h2 className="h3">Change sets</h2>
        <p>
          In <Link to="/governance/change-sets">Change, Change sets</Link>, choose projects by
          group, path, tag (such as owner or business unit), template, drift or findings, and the
          values wanted (a template version, settings, each project&apos;s own templates to fix
          drift, or chosen tag keys written to topics: key:value on GitLab, key-value on GitHub).
          Baluarte lists each project&apos;s current value from evidence and the value after, and
          skips what it cannot tell, what an approved exception allows, what a baseline would forbid
          and what the provider lacks. On GitHub, protection and approvals are changed only through
          Baluarte&apos;s own ruleset, so a branch that classic protection or another ruleset covers
          is left to people.
        </p>
        <p>
          Someone other than its creator approves a set; one that weakens protection or removes
          access needs two such people. Approval is refused if the evidence has moved since the set
          was built. Whoever approved it never applies, continues or rolls it back: someone else
          does. Each set records why it was wanted, who asked, approved and ran it, and the controls
          its settings support, and evidence packages include it.
        </p>
        <p>
          An approved set is applied in stages only when the deployment turns template writes on and
          an admin stores a template write token in Settings. On GitHub it needs{" "}
          <code>BALUARTE_GITHUB_TEMPLATE_WRITES=true</code> and the connection's App with
          Administration write instead, and protection is changed only in Baluarte's own ruleset.
          Each setting is read again first, a value someone changed since is left alone, and each
          write is read back. A set can be continued, cancelled and rolled back; changes that cannot
          be fully undone, such as making a public GitHub repository private, are named before
          applying.
        </p>
        <p>
          After each stage, discovery collects the projects again. The{" "}
          <strong>evidence check</strong> then shows each applied change as verified, changed again,
          awaiting collection, or cannot tell.
        </p>
      </>
    ),
  },
  {
    slug: "release-practices",
    title: "Release practices",
    summary: "How projects are meant to reach production, and whether their releases do.",
    group: "Policies and findings",
    paths: ["/governance/release-practices", "/governance/releases"],
    body: (
      <>
        <p>
          A <strong>release practice</strong> says how projects are meant to reach production. Start
          from a preset and adjust its parameters, or build a custom one:
        </p>
        <ul>
          <li>
            <strong>Merge request to the default branch</strong>: production deploys the default
            branch, and each change is reviewed by someone other than its author.
          </li>
          <li>
            <strong>Protected release tag with deployment approval</strong>: production deploys a
            tag such as <code>*-release</code>, approved through GitLab&apos;s deployment approvals.
            Whoever created the tag may not approve it, and the deployer may not be an approver.
          </li>
          <li>
            <strong>Release branch</strong>: production deploys a branch such as{" "}
            <code>release/*</code>.
          </li>
        </ul>
        <p>
          Assign a practice to the whole connection, a group or a project; the nearest assignment
          decides. Changing a practice is audited with its values before and after.
        </p>
        <p>
          <strong>Projects and their releases</strong> compares each project&apos;s production
          deployments in the last 90 days with its practice: it follows it, differs (with the refs
          it did not expect), is not known, or has no releases. The deployer is who GitLab records
          on the deployment: a deploy job that runs automatically after approval is recorded as
          whoever started the pipeline, for a tag its creator.
        </p>
        <p>
          The baseline rule <code>gitlab.release.follows_practice</code> judges each release against
          its practice, including who approved it. <strong>Releases</strong> lists recorded
          production releases with who started, approved and deployed each, and{" "}
          <strong>Export audit release</strong> builds a package of one release for an auditor: the
          release, its notes, the merge requests since the previous release with their approvals,
          pipelines and tests, the protections in force and the pipeline&apos;s reports. It never
          holds source code, and <code>baluarte-verify-export</code> checks it offline.
        </p>
        <p>
          GitLab can let whoever starts a pipeline approve its deployments, so a tag&apos;s creator
          could approve their own release. The rule{" "}
          <code>gitlab.deployment.triggerer_cannot_approve</code> fails when it does, and the
          template setting <code>deployments.forbid_pipeline_triggerer_approval</code> turns it off
          through a change set.
        </p>
        <p>
          GitHub repositories are judged the same way. Who started a release is whoever pushed its
          tag, the approvers are the reviewers of its production environment, and the rule checks
          that the environment has <strong>Prevent self-review</strong> on. Only deployments made by
          GitHub Actions workflows record who approved them.
        </p>
      </>
    ),
  },
  {
    slug: "labels",
    title: "Labels",
    summary: "One label taxonomy for every group, label drift, and reviewed label plans.",
    group: "Templates and bulk changes",
    paths: ["/labels"],
    body: (
      <>
        <p>
          A <strong>label taxonomy</strong> names the labels every group should have, with their
          colours, descriptions and old names (aliases). Each label is defined once, on the
          top-level group, so every project below inherits it.
        </p>
        <Steps>
          <li>
            In <Link to="/labels">Labels</Link>, choose <strong>Propose a label taxonomy</strong>,
            list the labels and the groups it covers, and propose it. With review on, someone else
            approves it.
          </li>
          <li>
            After the next collection, the page shows the <strong>drift</strong> per group and
            project.
          </li>
          <li>Add the label consistency rule to a baseline to turn drift into findings.</li>
        </Steps>
        <Table
          head={["Drift", "Meaning"]}
          rows={[
            ["Missing", "The label is defined nowhere in the hierarchy."],
            ["Misnamed", "It exists under an alias, or another case or spacing."],
            ["Misplaced", "It is defined below the top-level group only."],
            ["Duplicate", "It is defined below the top-level group as well, shadowing it."],
            ["Colour, description", "They differ from the taxonomy."],
            ["Unknown label", "A label the taxonomy does not name (strict taxonomies only)."],
          ]}
        />
        <h2 className="h3">Fixing drift with a label plan</h2>
        <p>
          A <Link to="/labels/plans">label plan</Link> lists the changes that would remove the
          drift. Another person approves it with <strong>Approve this digest</strong>, then{" "}
          <strong>Apply in GitLab</strong> (or <strong>Apply in GitHub</strong>) makes the changes.
          Applying needs label writes switched on in the deployment and a label write token in
          Settings; on GitHub it needs <code>BALUARTE_GITHUB_LABEL_WRITES=true</code> and the
          App&apos;s Issues permission at Read and write instead. Without them, follow the plan by
          hand. A plan not applied within 24 hours expires.
        </p>
      </>
    ),
  },
  {
    slug: "changes-to-request",
    title: "Changes to request",
    summary: "Turning open findings into changes to ask GitLab and GitHub administrators for.",
    group: "Templates and bulk changes",
    paths: ["/changes-to-request"],
    body: (
      <>
        <p>
          Many findings share one cause: a single instance setting can fail a rule on every project.
          This page groups the open findings by the one change that clears them and says, for each
          change, who makes it and where, with a link to the page in GitLab or GitHub.
        </p>
        <ul>
          <li>
            <strong>Changes to ask for</strong> clear their findings once the next collection shows
            the change was made.
          </li>
          <li>
            <strong>Past activity</strong>, such as changes merged without review, cannot be undone.
            Those findings clear by themselves on the date shown, when the changes leave the
            rule&apos;s window; an exception can cover them until then. Ask for the setting that
            stops new ones.
          </li>
          <li>
            <strong>Not a problem</strong> needs nobody: for example, projects that no longer exist
            close their findings after three project discoveries miss them.
          </li>
        </ul>
        <p>
          Where Baluarte can make a change itself, such as making a project private or protecting a
          default branch, the change links to <Link to="/fixes">Fixes</Link>.
        </p>
        <p>
          Save a change to follow it as a request. &quot;Copy as text&quot; shows a message for an
          email or chat and records that it was sent; &quot;Export as CSV&quot; sends several at
          once. Where an administrator has allowed it, &quot;Open as GitLab issue&quot; (or GitHub
          issue) opens the request as an issue in a project or repository you choose. A request is
          done once every finding it lists is resolved, which the next evaluation after the change
          shows. For past activity, &quot;Request exceptions until it clears&quot; asks for
          exceptions that end the day after the findings clear by themselves.
        </p>
      </>
    ),
  },
  {
    slug: "remediation",
    title: "Fixes",
    summary: "Planning, approving and applying fixes for failing findings.",
    group: "Templates and bulk changes",
    paths: ["/fixes"],
    body: (
      <>
        <p>
          A remediation plan lists the GitLab changes that would fix a set of failing findings, each
          with the evidence it rests on. Creating, submitting and approving a plan change nothing in
          GitLab. Two fixes can be planned:
        </p>
        <ul>
          <li>
            <strong>Restrict a project&apos;s visibility</strong> to the least visible level the
            rule allows. A plan never makes a project more visible.
          </li>
          <li>
            <strong>Protect an unprotected default branch</strong>, with push, merge and unprotect
            access for Maintainers.
          </li>
        </ul>
        <p>Other fixes, such as group visibility or approval rules, are made by hand in GitLab.</p>
        <h2 className="h3">From findings to a fix</h2>
        <Steps>
          <li>
            In <Link to="/fixes">Remediation</Link>, choose <strong>Create a dry-run plan</strong>{" "}
            and pick the findings, a rule or a project. Findings that cannot be planned are listed
            with the reason.
          </li>
          <li>
            Check each step&apos;s current and intended value, then{" "}
            <strong>Submit for approval</strong>.
          </li>
          <li>
            Someone else with approval rights approves it. The approval binds to the plan&apos;s
            digest, and is refused if the findings or evidence have changed.
          </li>
          <li>
            Apply it before it expires (24 hours by default): either{" "}
            <strong>Apply to GitLab</strong>, or make the changes by hand following the steps.
          </li>
        </Steps>
        <h2 className="h3">Applying from Baluarte</h2>
        <p>
          <strong>Apply to GitLab</strong> is offered only when the deployment allows remediation
          writes and an administrator has stored a remediation write token in Settings. Then each
          step is:
        </p>
        <ol>
          <li>read again with the read-only token, and skipped if already done;</li>
          <li>left alone if the project changed since the plan was made;</li>
          <li>otherwise written once, never retried;</li>
          <li>counted as applied only when a fresh read shows the intended value.</li>
        </ol>
        <p>
          The plan stops at the first failed step. Every request and its outcome is in the audit
          log, and the project is read again so findings resolve the normal way.
        </p>
        <Note>
          On GitLab Free, GitLab keeps no audit record of these changes, so Baluarte&apos;s audit
          log is the record. When applying by hand, note the plan ID and digest in your ticket.
        </Note>
        <h2 className="h3">GitHub repositories</h2>
        <p>
          Plans for a GitHub connection make a repository private, or add a ruleset named{" "}
          <strong>Baluarte: protect</strong> and the branch name that stops deletion and force
          pushes of the default branch and takes changes by pull request, with no bypass. An
          existing protection or ruleset is never changed.
        </p>
        <p>
          <strong>Apply to GitHub</strong> is offered only when the deployment allows fixes on
          GitHub and the connection&apos;s GitHub App has Administration set to Read and write. The
          connection&apos;s <strong>Fixes for findings</strong> panel in{" "}
          <Link to="/connections">Connections</Link> shows both. Each write uses a token for that
          one repository, and a read-only token reads it back.
        </p>
        <p>
          GitHub Free has no branch rules for private repositories, so a plan that fixes both
          protects the branch first and then makes the repository private.
        </p>
      </>
    ),
  },
  {
    slug: "exceptions",
    title: "Exceptions",
    summary: "Time-limited, approved waivers for a failing rule on one project.",
    group: "Policies and findings",
    paths: ["/exceptions"],
    body: (
      <>
        <p>
          An exception records an accepted risk: one rule, for one project, until a date. While it
          is in force, the failure shows as <strong>excepted</strong> and its control counts it as
          met, but the expected and observed values and the evidence are kept.
        </p>
        <Steps>
          <li>
            On a failing finding, choose <strong>Request an exception</strong>.
          </li>
          <li>Give a justification and an expiry, at most a year away.</li>
          <li>
            An administrator other than you approves or rejects it; it waits for them under{" "}
            <Link to="/inbox">Inbox</Link>.
          </li>
        </Steps>
        <ul>
          <li>Only a confirmed failure can be waived; an unknown result cannot.</li>
          <li>
            When the exception expires or is revoked, the finding reopens. Nothing is extended on
            its own: to keep one, open it and choose <strong>Ask for reassessment</strong> before it
            ends. That is a new request, with its own justification and expiry, which someone else
            must approve; the old one stays in force until then. Approving it marks the old one{" "}
            <strong>replaced</strong> and moves its findings across, so they never reopen in
            between.
          </li>
          <li>
            Approved exceptions show <strong>ends soon</strong> in their last 14 days. The daily{" "}
            <strong>Exceptions ending soon</strong> notification (Settings) tells the channels, the
            requester and the approver once, a set number of days before the end (14 by default).
          </li>
          <li>
            Exceptions are never deleted. <Link to="/exceptions">Exceptions</Link> lists them all,
            with who requested and decided each.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "time",
    title: "Time tracking",
    summary: "Time spent and estimated across groups, timecards, and closed-issue rules.",
    group: "Time and approvals",
    paths: ["/manager/time", "/manager/timecard", "/time"],
    body: (
      <>
        <p>
          Baluarte reads the time people log in GitLab and the estimates on issues, so you can see
          effort across groups, projects, labels, milestones and tags without a separate timesheet
          tool. Time is never judged by a rule or mapped to a control.
        </p>
        <ul>
          <li>
            <strong>Summaries</strong> (<Link to="/manager/time">Manager → Time</Link>) total time
            spent and estimated, filtered by period, group, tag, label or milestone.
          </li>
          <li>
            <strong>Time per person</strong> and <strong>timecards</strong> are for administrators
            and managers only, and a manager sees only the groups assigned to them. Every view of
            time per person is recorded in the audit log.
          </li>
        </ul>
        <h2 className="h3">Closed issues</h2>
        <p>Every closed issue should account for its time. Two rules apply:</p>
        <ul>
          <li>
            A closed issue with commits but no time logged gets a <code>missing-time</code> label.
          </li>
          <li>
            A closed issue with time spent but no estimate gets the time spent, rounded up, as its
            estimate. An existing estimate is never changed.
          </li>
        </ul>
        <p>
          <Link to="/time/issue-plans">Closed issue time</Link> shows what a plan would change now.
          The changes reach GitLab only through a plan that another person approves and that is then
          applied, which needs issue writes switched on in the deployment and the label write token.
        </p>
      </>
    ),
  },
  {
    slug: "manager",
    title: "Manager space and tags",
    summary: "Posture, change review, label drift and time by group or tag, with trends.",
    group: "Overview",
    paths: ["/manager"],
    body: (
      <>
        <p>
          The <Link to="/manager">Manager</Link> space answers the questions managers ask across
          many groups: how each team&apos;s posture compares, whether changes are reviewed, whether
          labels are consistent, and where the effort goes.
        </p>
        <ul>
          <li>
            <strong>Overview:</strong> rules passing, open findings, changes reviewed, label drift
            and time spent, rolled up by group or by tag.
          </li>
          <li>
            <strong>Trends:</strong> the same figures over weeks or months.
          </li>
        </ul>
        <h2 className="h3">Tags</h2>
        <p>
          Tags are <code>key=value</code> pairs kept in Baluarte, such as <code>team=payments</code>{" "}
          or <code>tier=1</code>, that group projects across the GitLab hierarchy. Create them under{" "}
          <Link to="/manager/tags">Manager → Tags</Link> and assign them to groups or projects; a
          tag on a group applies to everything below it, and the nearest value wins. Tags never
          change GitLab and are not evidence: they only group results.
        </p>
        <h2 className="h3">Manager scopes</h2>
        <p>
          An administrator assigns groups to each manager in Settings. Scopes decide only whose time
          per person a manager may see; the overview and trends show every group.
        </p>
      </>
    ),
  },
  {
    slug: "issue-register",
    title: "Issue register",
    summary: "Which issues are auditable, why, and how to change that.",
    group: "Compliance and evidence",
    paths: ["/register", "/register/rules", "/register/issues", "/register/controls"],
    body: (
      <>
        <p>
          The register lists the issues an auditor should look at. An issue is in it when a
          selection rule matches it or someone included it, and each row says which.
        </p>
        <ul>
          <li>
            <strong>Selection rules</strong> match issues by label (any of the rule&apos;s labels),
            project and issue type; an issue must meet every criterion a rule sets. Each rule gives
            its issues a category: engineering, security finding, exception or remediation. When
            several rules match, the oldest one&apos;s category counts.
          </li>
          <li>
            <strong>Including</strong> an issue makes it auditable whatever the rules say, and can
            set its category. <strong>Excluding</strong> one takes a rule-selected issue out. Both
            need a reason of at least 20 characters. Excluded issues stay listed, with the reason,
            under &ldquo;Show excluded issues&rdquo;, so nothing leaves the register unseen.
          </li>
          <li>
            Rules and decisions are ended, never edited or deleted, and every change is in the{" "}
            <Link to="/audit-log">audit log</Link>. Administrators, analysts and auditors can change
            the register; everyone can read it.
          </li>
          <li>
            Issues are read from GitLab after each project discovery, and only for workspaces with a
            register. &ldquo;Read issues now&rdquo; reads them at once. For auditable issues
            Baluarte then captures the description, comments, history, linked issues, merge requests
            with approvals and pipelines, releases and attachments; open an issue to see them.
            Anything it could not read is listed as a gap, and attachments are kept with their
            SHA-256 and only offered as downloads.
          </li>
          <li>
            <strong>GitHub</strong> issues are read after each GitHub collection, pull requests left
            out. Their evidence is the description, comments, timeline, and the issues and pull
            requests that mention them, with reviews and workflow runs. Files attached on GitHub are
            listed as gaps rather than downloaded.
          </li>
          <li>
            <strong>Controls</strong>: on an issue&apos;s page, map it to a framework control and
            cite the captured items that show the control working, each with why. While review is
            required someone else with permission to change baselines approves the mapping, from the
            issue or the review queue. Mappings are revised or withdrawn, never edited, and rest on
            the capture they cite.
          </li>
          <li>
            The <strong>Controls</strong> tab counts the issues mapped to each control and their
            gaps. Choose an <strong>audit period</strong> to see which cited evidence falls inside
            it and which is later remediation.
          </li>
          <li>
            <strong>Export</strong> a package for one issue (on its page), the issues you tick in
            the register, or the controls you tick on the Controls tab, against the chosen period.
            It holds a summary, the issue-to-control index, the cited evidence, each attachment
            once, gaps and redactions. Check it with <code>baluarte-verify-export</code> and the
            manifest hash from the <code>register.export_completed</code> audit event.
          </li>
          <li>
            &ldquo;Open between&rdquo; keeps issues open at any time in the period. Closing an issue
            is never taken as proof that a control works.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "evidence",
    title: "Evidence for audits",
    summary: "Exports, audit packages with change samples, the auditor report, and verifying them.",
    group: "Compliance and evidence",
    paths: ["/evidence"],
    body: (
      <>
        <p>
          Every reading Baluarte takes from GitLab is kept as an <strong>observation</strong> with a
          SHA-256 digest, and every result names the observation it judged. Evidence is kept for the
          retention period your operating profile sets, 365 days or more for SOC 2, ISO 27001 and
          NIST 800-53.
        </p>
        <p>
          To start an export from a common request, such as last quarter for SOC 2, use{" "}
          <ShowMe to="/evidence" target="evidence-needs">
            What do you need to show?
          </ShowMe>
        </p>
        <Table
          head={["Output", "Use it for", "Who"]}
          rows={[
            [
              <strong key="o">Evidence export</strong>,
              "Results, findings, exceptions and inventory for a scope: a group, projects, a rule, a control or a period. JSON, or a ZIP of CSV files.",
              "Administrators and auditors",
            ],
            [
              <strong key="o">Audit package</strong>,
              "Everything for an audit period, with a reproducible random sample of changes for the auditor to test.",
              "Administrators, analysts and auditors",
            ],
            [
              <strong key="o">Auditor report</strong>,
              "A PDF for one framework and period: each control's status, failing projects, exceptions, attestations and exclusions.",
              "Administrators and auditors",
            ],
          ]}
        />
        <h2 className="h3">Building an audit package</h2>
        <Steps>
          <li>
            In <Link to="/evidence">Evidence</Link>, choose the period, and optionally a framework
            control and groups.
          </li>
          <li>
            Set the sample size. Keep the seed shown with the package: the same seed draws the same
            sample again.
          </li>
          <li>Hand the ZIP to the auditor, with the report included if they want one.</li>
        </Steps>
        <h2 className="h3">Verifying</h2>
        <p>
          Every export carries a manifest with the SHA-256 of each file. Anyone can check a ZIP
          offline, without Baluarte or its database, with <code>sha256sum -c SHA256SUMS</code>, or
          more fully with <code>baluarte-verify-export</code>. The report is a summary; to check it,
          compare it with the package for the same period.
        </p>
        <Note>
          Exports name people only by internal ID (<code>user:42</code>). The audit log resolves who
          that was.
        </Note>
      </>
    ),
  },
  {
    slug: "evidence-items",
    title: "Evidence items",
    summary: "Files and links people add for controls, reviewed by someone else, and kept fresh.",
    group: "Compliance and evidence",
    paths: ["/evidence-items"],
    body: (
      <>
        <p>
          Some evidence Baluarte cannot collect: change board minutes, a policy document, a
          screenshot of a setting outside GitLab. In{" "}
          <Link to="/evidence-items">Evidence, Evidence items</Link>, add it as a file (PDF, image,
          text, CSV, JSON, Word, Excel or PowerPoint, up to 25 MiB) or as a link, and name the
          controls it supports: your own controls, framework controls, or both.
        </p>
        <p>
          For a setting Baluarte reads, choose{" "}
          <strong>A snapshot of a project&apos;s settings</strong> instead: Baluarte saves a PDF of
          the project&apos;s settings exactly as it last read them, with when each was read and its
          SHA-256 digest. This is the strongest evidence for a setting, and its file can&apos;t be
          replaced.
        </p>
        <p>
          For a page no API shows, choose <strong>A picture of a browser tab</strong>. Open the page
          in another tab first; your browser asks which tab to share, and Baluarte keeps one picture
          and stops sharing at once. Confirm the page&apos;s address and save. Baluarte records the
          address as you confirmed it, and the item says so.
        </p>
        <p>
          An item starts as a draft that only you can change. Submit it, and someone else with
          review permission accepts or rejects it; an accepted item never changes, and a correction
          is a new item that supersedes it. Set <strong>Fresh until</strong> to the day the evidence
          stops counting; after that it shows as stale. A restricted item is seen only by reviewers
          and by you.
        </p>
        <p>
          Files are stored once by their SHA-256 and always downloaded, never shown in the browser.
          Links are checked only when the deployment allows their host. After the evidence retention
          period, retention removes an old item&apos;s file but keeps the item and the file&apos;s
          SHA-256.
        </p>
      </>
    ),
  },
  {
    slug: "assessments",
    title: "Control assessments",
    summary: "A person's conclusion about a control, citing evidence, approved by someone else.",
    group: "Compliance and evidence",
    paths: ["/assessments"],
    body: (
      <>
        <p>
          Baluarte's automated status says what it observed. An assessment says what a person
          concluded. In <Link to="/assessments">Evidence, Assessments</Link>, assess a control for a
          period: one of your own controls or a framework control. Choose a conclusion (effective,
          partially effective, not effective or not tested) and say what was tested and how.
        </p>
        <p>
          Then cite the evidence, each with why it supports the conclusion: accepted evidence items,
          collected observations, changes, template change sets, or the control&apos;s automated
          status as it stands. Baluarte records a SHA-256 of what was cited, so an export can show
          it is unchanged, and retention keeps what an assessment still relies on.
        </p>
        <p>
          Submit the draft, and someone else with review permission approves or rejects it; only an
          approved assessment counts, and it never changes. A later assessment of the same control
          supersedes it, and both stay. The control&apos;s page shows the latest approved assessment
          beside the automated status. When they disagree, both are shown; neither changes the
          other.
        </p>
      </>
    ),
  },
  {
    slug: "evidence-gaps",
    title: "Evidence gaps",
    summary: "Which controls lack evidence for a period, and why.",
    group: "Compliance and evidence",
    paths: ["/evidence-gaps"],
    body: (
      <>
        <p>
          Before an audit, <Link to="/evidence-gaps">Evidence, Evidence gaps</Link> shows each
          control of a framework for a period with what its evidence lacks:
        </p>
        <ul>
          <li>
            <strong>Missing:</strong> no accepted evidence item and no collected result.
          </li>
          <li>
            <strong>Stale:</strong> every accepted item stopped being fresh before the period ended,
            or the collected evidence is older than its freshness window.
          </li>
          <li>
            <strong>Inaccessible:</strong> an assessment cites a link whose last check failed, or a
            file retention removed.
          </li>
          <li>
            <strong>Incomplete:</strong> no approved assessment covers the period, or one cites
            nothing.
          </li>
        </ul>
        <p>
          Items and assessments count when their own period overlaps the one chosen; an item without
          a period counts for any. Controls you decided are not applicable show no gaps. The report
          is worked out from the records as they stand and is not stored.
        </p>
        <p>
          Choose <strong>Our controls</strong> instead of a framework to see your own controls. A
          control's evidence is what is linked to it, plus what is linked to the framework controls
          it maps to.
        </p>
      </>
    ),
  },
  {
    slug: "audit-log",
    title: "Audit log and Baluarte's own compliance",
    summary: "Who did what in Baluarte, and how Baluarte itself meets your frameworks.",
    group: "Compliance and evidence",
    paths: ["/audit-log", "/own-security"],
    body: (
      <>
        <h2 className="h3">Audit log</h2>
        <p>
          The <Link to="/audit-log">Audit log</Link> records every action in Baluarte: sign-ins,
          settings, proposals and decisions, exports, plans and every write to GitLab. Events cannot
          be edited or deleted through Baluarte. Each shows whether its digest still matches its
          details.
        </p>
        <p>
          Turn on audit log shipping in Settings to copy every event to your syslog or log search
          platform. The shipped copy is the independent record if the database is restored or
          tampered with.
        </p>
        <h2 className="h3">Baluarte's own security</h2>
        <p>
          Baluarte keeps audit evidence, so it is itself in scope for an audit. The{" "}
          <strong>operating profile</strong> says which frameworks Baluarte is run to, and{" "}
          <Link to="/own-security">Compliance</Link> checks Baluarte against them:
        </p>
        <ul>
          <li>
            <strong>Settings</strong> such as retention, session timeouts, two-person review and
            backups, met when the value meets the framework&apos;s minimum.
          </li>
          <li>
            <strong>Checks</strong> Baluarte observes itself, such as audit log shipping, off-site
            backup copies and restore tests. Some also accept an attestation when you do it another
            way.
          </li>
          <li>
            <strong>Attestations</strong> an administrator makes for what Baluarte cannot see, such
            as encryption at rest. They expire and must be renewed.
          </li>
        </ul>
        <p>
          A setting below the minimum is refused unless a compliance exception, approved by a second
          person and with an expiry, is in force for that control.
        </p>
        <Note>
          Development mode lets one person decide their own items while testing. The attention strip
          says so while it is on. Never use it on an instance whose evidence is meant for an audit.
        </Note>
      </>
    ),
  },
  {
    slug: "workspaces",
    title: "Workspaces",
    summary: "Keep organizations apart: their connections, data, evidence and who may see them.",
    group: "Administration",
    paths: ["/workspaces"],
    body: (
      <>
        <p>
          A workspace holds its own connections, inventory, baselines, findings, exceptions, plans,
          tags, exports and audit trail. Nothing in one workspace is visible from another.
        </p>
        <ul>
          <li>
            <strong>Who works where:</strong> each workspace maps identity provider groups to roles.
            The default workspace uses the groups on the <Link to="/settings">Settings</Link> page.
            Roles are read at sign-in, so a change applies from each person&apos;s next sign-in.
          </li>
          <li>
            <strong>Switching:</strong> when you can work in more than one workspace or connection,
            a selector appears at the top of every page. Switching starts again from the dashboard.
          </li>
          <li>
            <strong>Managing:</strong> administrators of the default workspace create workspaces and
            change their groups on <Link to="/workspaces">Workspaces</Link>. To add a
            workspace&apos;s first connection, switch to it and use{" "}
            <Link to="/connections">Connections</Link>.
          </li>
          <li>
            Every audit event records the workspace it happened in. Sign-ins and deployment settings
            belong to the default workspace.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "people",
    title: "People",
    summary:
      "Whose time is recorded: their provider usernames, where their issue time comes from, who approves it, and their department and cost center.",
    group: "Administration",
    paths: ["/people"],
    body: (
      <>
        <p>
          <Link to="/people">People</Link> lists the people whose time Baluarte records.
          Administrators keep them; every change is recorded in the audit log.
        </p>
        <ul>
          <li>
            <strong>Provider links:</strong> time logged in GitLab counts for a person only once
            their username on that connection is linked to them. Baluarte suggests links for people
            who signed in through the same GitLab, and lists usernames with time that no one is
            linked to, but it never links anyone by itself.
          </li>
          <li>
            <strong>Source of record:</strong> a person&apos;s issue time comes either from time
            logged in GitLab or from entries and timers in Baluarte, from a date, never both, so the
            same work is never counted twice. Work outside issues, such as meetings and training, is
            always recorded in Baluarte.
          </li>
          <li>
            <strong>Approvers:</strong> each person has an approver, normally their manager, and may
            have a backup. No one approves their own time.
          </li>
          <li>
            <strong>Schedule and holidays:</strong> the work schedule and holiday calendar a person
            follows, each from a date, set what time is expected of them (
            <See topic="calendars">Calendars</See>).
          </li>
          <li>
            <strong>Department and cost center:</strong> administrators keep both lists on the same
            page, as short codes and names, and set each person&apos;s from a date. Reports group
            time and cost by the ones a person was in on the work date, so a move never changes past
            months. A date inside a closed month is refused. A department or cost center nobody is
            in today or later can be archived; it stays in the history.
          </li>
          <li>
            <strong>People who never sign in</strong> can still be listed, so their imported time is
            reported; they cannot submit time until they are linked to a Baluarte user.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "my-time",
    title: "My time",
    summary: "Record your work and leave, by entry or with a timer, against your expected hours.",
    group: "Time and approvals",
    paths: ["/my-time"],
    body: (
      <>
        <p>
          <Link to="/my-time">My time</Link> is where you record your own time, once an
          administrator has added you on the People page.
        </p>
        <ul>
          <li>
            <strong>Entries:</strong> a day, a duration to the minute, a category, and what the work
            was for: an epic, a story, an issue, a task or a merge request, or nothing for work such
            as meetings and training. Some categories, such as development, always need a work item.
            Time is not booked to a project alone; entries made on a project before stay as they
            are.
          </li>
          <li>
            <strong>Leave</strong> is an entry in the Leave category with a leave type, and can be
            planned up to a year ahead. Work can be recorded up to today.
          </li>
          <li>
            <strong>Timer:</strong> one runs at a time; starting another stops the first. A timer
            that runs past midnight records one entry per day. One left running more than a day is
            stopped at the end of its first day and its entry flagged for you to check.
          </li>
          <li>
            <strong>Issue time</strong> is recorded here only from the date your issue time comes
            from Baluarte; before that, log it in GitLab so it is never counted twice.
          </li>
          <li>
            <strong>Fix in GitLab:</strong> while your issue time comes from GitLab, My time lists
            what to change there: time missing from a period you have not submitted, corrections
            your approver asks for, and issues whose time no finance label classifies. Make the
            change in GitLab, then choose <em>Done in GitLab</em>. Baluarte reads those projects
            again at once and shows <em>Checking</em> until it sees the change; if it does not, the
            item shows <em>Not confirmed</em> and you can try again. Baluarte never changes GitLab
            for you, and only you can mark an item done. The items also wait in your Inbox.
          </li>
          <li>Each day shows what you recorded against what your work schedule expects.</li>
          <li>
            <strong>Timesheet:</strong> from the last day of a period, submit its timesheet. It
            holds your entries and, on days your issue time comes from GitLab, the time you logged
            there, rounded as the deployment sets. Once submitted, the period is locked until your
            approver decides (<See topic="timesheets">Timesheets</See>).
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "timesheets",
    title: "Timesheets",
    summary:
      "Submit, approve, reject and correct timesheets, with every version and decision kept.",
    group: "Time and approvals",
    paths: ["/timesheets"],
    body: (
      <>
        <p>
          A timesheet is one person&apos;s counted time for one period. Each version is kept, with
          its lines, its digest and who decided it.
        </p>
        <ul>
          <li>
            <strong>Submitting</strong> fixes the lines as they stand: entries recorded in Baluarte,
            and time logged in GitLab under the person&apos;s linked usernames on days their issue
            time comes from there. The period&apos;s entries are then locked.
          </li>
          <li>
            <strong>Deciding:</strong> <Link to="/timesheets">Timesheets</Link> lists those waiting
            for you. The person&apos;s approver or backup decides; an administrator may step in, and
            that is recorded. Approvers, managers and administrators may decide their own timesheet,
            recorded as their own; nobody else may.
          </li>
          <li>
            <strong>Rejecting</strong> needs a reason. The rejected version is kept, and a new open
            version lets the person fix their entries and submit again.
          </li>
          <li>
            <strong>Changing someone&apos;s time:</strong> a person&apos;s approver or an
            administrator opens their time from the team grid or a review, and adds, changes or
            removes entries and submits for them. Each entry shows who changed it, and an approval
            by someone who changed entries says so.
          </li>
          <li>
            <strong>Corrections:</strong> the person opens a correction of an approved timesheet
            with a reason, changes their entries and submits it. Approving it supersedes the old
            version, which stays on record, and the changes between the two are listed.
          </li>
          <li>
            <strong>Fix in GitLab:</strong> for people whose issue time comes from GitLab, open
            their time to see what they still have to change there, and ask for a correction: what
            GitLab should show on an issue or merge request on a day, and why. They make the change
            and mark it done; Baluarte confirms it when it next reads GitLab. Timesheets lists the
            people with changes still open.
          </li>
          <li>
            <strong>Changes in GitLab</strong> after approval, such as a removed time log, are
            listed under the approved timesheet as changes to correct; they are never applied
            silently.
          </li>
          <li>
            <strong>Earlier versions</strong> stay readable under the timesheet, as submitted, with
            what each correction changed. The evidence export with time per person includes every
            submitted version and its lines, with digests the offline verifier checks.
          </li>
          <li>
            <strong>Missing and short:</strong> the same page lists, for the people you approve
            (everyone, for an administrator), ended periods not submitted a few days after they
            ended, time short of the schedule (holidays and leave count), entries without the work
            item their category needs, and GitLab time logged under usernames no person is linked
            to. A daily notification of missing timesheets can be switched on under Settings,
            Notifications; it can also email each person and their approvers once per timesheet.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "calendars",
    title: "Calendars",
    summary:
      "The timesheet period for every workspace, the hours people are expected to work, holidays and leave types.",
    group: "Administration",
    paths: ["/calendars"],
    body: (
      <>
        <p>
          <Link to="/calendars">Calendars</Link> holds what time capture is measured against.
          Administrators keep it; every change is recorded in the audit log.
        </p>
        <ul>
          <li>
            <strong>Timesheet period:</strong> weekly from a chosen weekday, or monthly, for every
            workspace. A change takes effect from the first day of a later period, so no period
            already begun changes, and the period before a change ends the day before it. Weekly
            from Monday applies until you choose otherwise.
          </li>
          <li>
            <strong>Work schedules:</strong> the hours expected each weekday. A schedule never
            changes once made; add a new one and assign it on the <Link to="/people">People</Link>{" "}
            page from a date. A person with no schedule has no expected time.
          </li>
          <li>
            <strong>Holiday calendars:</strong> dated days off. No time is expected on a holiday in
            the calendar a person follows that day.
          </li>
          <li>
            <strong>Leave types:</strong> the kinds of leave people record, such as vacation and
            sick leave, each paid or unpaid.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "portfolio",
    title: "Portfolio",
    summary: "Portfolios, programs, initiatives and milestones, with every change to a plan kept.",
    group: "Portfolios",
    paths: ["/portfolio"],
    body: (
      <>
        <p>
          <Link to="/portfolio">Portfolio</Link> holds the plan. The work itself stays in GitLab and
          GitHub; Baluarte never writes plans back to them.
        </p>
        <ul>
          <li>
            <strong>Fixed levels:</strong> a portfolio holds programs, a program holds initiatives,
            and an initiative holds milestones. Each item has one parent, so totals add up without
            counting anything twice.
          </li>
          <li>
            Each item has a state, priority, owner and dates. Products are labels on initiatives for
            filtering; they never add up money.
          </li>
          <li>
            Every change is kept with who made it, when and why, so a target date that moves is seen
            to move. Items are never deleted: mark them done or cancelled.
          </li>
          <li>
            Initiatives and milestones link to GitLab and GitHub projects, epics, issues and merge
            or pull requests. A piece of work counts towards one initiative at a time; the most
            specific link wins (issue, then epic, then project). Delivery is shown as last read,
            with anything not read counted as unknown.
          </li>
          <li>
            Dependencies, risks and assumptions are kept with owners and dates. A dependency cycle
            is refused, and a dependency on late work is flagged. Accepting a risk needs a reason.
          </li>
          <li>
            Managers report each initiative&apos;s status. It is shown beside what GitLab and GitHub
            report and the milestones&apos; dates, never turned into a score.
          </li>
          <li>
            Administrators and managers change the plan. Everyone else except auditors can read it.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "dashboards",
    title: "Metrics",
    summary:
      "Delivery and security over whole weeks, by project, team or initiative; never by person.",
    group: "Reports",
    paths: ["/metrics"],
    body: (
      <>
        <p>
          <Link to="/metrics">Metrics</Link> show two views over whole weeks, Monday to Sunday, for
          up to a year. Group them by project, by team (the projects its members logged time on in
          the window) or by initiative (through plan links). Groups are listed by name. No figure
          names or ranks a person.
        </p>
        <ul>
          <li>
            <strong>Delivery:</strong> deployment frequency, lead time for changes, change failure
            rate and time to restore. Each appears only where its source data exists; otherwise it
            shows as unavailable, with the reason. Review coverage and pipeline pass rate come from
            the checks already run on every change.
          </li>
          <li>
            <strong>Change failure rate</strong> counts a deployment as failed when the environment
            later goes back to an earlier commit, or when its change is reverted. Incidents are not
            linked to deployments.
          </li>
          <li>
            <strong>Time to restore</strong> reads incidents from the issue register: issues of type
            incident, or with an incident label set in the change evidence settings.
          </li>
          <li>
            <strong>Security and compliance:</strong> findings opened and resolved by severity;
            unresolved and overdue findings, exceptions active and expiring, and the rule pass rate
            at the end of each week. Rule coverage and evidence gaps apply to the whole deployment.
          </li>
          <li>
            Every figure lists what it counts: changes, deployments, incidents, findings or
            exceptions.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "reports",
    title: "Reports",
    summary:
      "Hours, cost, the capitalization schedule and budgets by any dimension; every figure lists the lines it sums.",
    group: "Reports",
    paths: ["/reports"],
    body: (
      <>
        <p>
          <Link to="/reports">Reports</Link> sums timesheet lines over whole months, grouped by up
          to two dimensions: person, team, department, cost center, project, epic, work category,
          initiative, program, portfolio, month, fiscal quarter and fiscal year, and for cost also
          the classification and whether the person is an employee or a contractor.
        </p>
        <ul>
          <li>
            <strong>Hours</strong> counts lines of submitted and approved timesheets, by approval
            state. Time not yet submitted is not included.
          </li>
          <li>
            <strong>Labor cost</strong> reads closed months from their frozen lines and open months
            as calculated today, labelled provisional, so its totals agree with the reconciliation.
          </li>
          <li>
            <strong>How it is calculated:</strong> each report shows its formulas, sources and
            limitations, and for each month where its lines came from, how many timesheets still
            wait for approval and how many lines are unpriced.
          </li>
          <li>
            <strong>Lines:</strong> every figure, totals included, lists the lines it sums. Finance
            sees how each was priced.
          </li>
          <li>
            <strong>Capitalization schedule:</strong> CapEx and OpEx per period. Adjustments to a
            closed month count in the period whose close posted them, never back in the closed
            month, and their lines name the month they adjust.
          </li>
          <li>
            <strong>Presets</strong> start a report from a common grouping, such as labor cost by
            department or the reconciliation by fiscal quarter.
          </li>
          <li>
            <strong>Budget versus actual:</strong> finance sets department and cost center budgets
            for whole months, usually a fiscal quarter or year, versioned with a reason. Each budget
            shows the cost report&apos;s actual over its whole period, withheld where the report
            withholds it. Initiative budgets are set on Portfolio costs.
          </li>
          <li>
            <strong>Export</strong> downloads the report as CSV or an .xlsx workbook in a zip, with
            its formulas, every line behind it as far as you may see them, and a manifest of SHA-256
            digests (<code>sha256sum -c SHA256SUMS</code> checks them).
          </li>
          <li>
            <strong>Access:</strong> grouping hours by person needs permission to see time per
            person and names only the people you approve (administrators and finance: everyone); the
            rest are grouped as Other people. Below finance, cost is shown as aggregates: money from
            fewer than three people is withheld, along with enough other groups that the withheld
            ones always cover at least three people, and lines show no person or amount.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "report-hours",
    title: "Hours report",
    summary: "What the hours report counts and how each measure is calculated.",
    group: "Reports",
    paths: [],
    body: (
      <>
        <p>
          The hours report on <Link to="/reports">Reports</Link> sums submitted and approved
          timesheet lines over whole months. The definition below is read from Baluarte, so it is
          always the one in force.
        </p>
        <ReportDefinition reportKey="hours" />
      </>
    ),
  },
  {
    slug: "report-cost",
    title: "Labor cost report",
    summary: "What the labor cost report counts, its formulas, sources and limitations.",
    group: "Reports",
    paths: [],
    body: (
      <>
        <p>
          The labor cost report prices the same lines with the rates in force, reading closed months
          from their frozen lines so its totals agree with the reconciliation.
        </p>
        <ReportDefinition reportKey="cost" />
      </>
    ),
  },
  {
    slug: "report-capitalization",
    title: "Capitalization schedule",
    summary: "CapEx and OpEx per period, with adjustments counted where they are posted.",
    group: "Reports",
    paths: [],
    body: (
      <>
        <p>
          The capitalization schedule adds to the cost lines the adjustments that later closes
          posted to earlier months, counting each in the period whose close posted it.
        </p>
        <ReportDefinition reportKey="capitalization" />
      </>
    ),
  },
  {
    slug: "report-budgets",
    title: "Budget versus actual",
    summary: "How department, cost center and initiative budgets are compared with their actual.",
    group: "Reports",
    paths: [],
    body: (
      <>
        <p>
          Each budget whose period overlaps the months chosen is compared with the labor cost
          report&apos;s hours, actual and provisional amounts over the budget&apos;s whole period.
          Remaining is the budget less what was spent, actual and provisional together. Below
          finance, the actual is withheld exactly where the cost report, grouped the same way,
          withholds it. A budget period is named as a fiscal quarter or year when it is one.
        </p>
        <ReportDefinition reportKey="cost" />
      </>
    ),
  },
  {
    slug: "dashboard-delivery",
    title: "Delivery dashboard",
    summary: "The four DORA metrics, review coverage and pipeline pass rate, as calculated.",
    group: "Reports",
    paths: [],
    body: (
      <>
        <p>
          Each figure of the delivery dashboard on <Link to="/metrics">Metrics</Link>, as Baluarte
          calculates it. A metric whose source data does not exist is shown as unavailable, with the
          reason.
        </p>
        <DashboardDefinition name="delivery" />
      </>
    ),
  },
  {
    slug: "dashboard-security",
    title: "Security dashboard",
    summary: "Findings, exceptions and rule results over time, as calculated.",
    group: "Reports",
    paths: [],
    body: (
      <>
        <p>
          Each figure of the security and compliance dashboard, as Baluarte calculates it. Snapshot
          figures are taken at the end of each week.
        </p>
        <DashboardDefinition name="security" />
      </>
    ),
  },
  {
    slug: "portfolio-costs",
    title: "Portfolio costs",
    summary: "Approved time and cost per initiative, beside budgets and estimates.",
    group: "Portfolios",
    paths: ["/portfolio-costs"],
    body: (
      <>
        <p>
          <Link to="/portfolio-costs">Portfolio costs</Link> places each approved timesheet line on
          the initiative its work is linked to that day, the most specific link winning, so a line
          counts once. Lines on unlinked work are unassigned.
        </p>
        <ul>
          <li>
            Cost is read as the reconciliation reads it: a closed month&apos;s frozen lines, an open
            month&apos;s calculated ones. Initiatives and unassigned add up to the total.
          </li>
          <li>
            Estimates price the hours planned by allocations at the rates in force. They are plans
            and never added to actuals.
          </li>
          <li>
            Finance sets budgets per initiative and period. A change is a new version with a reason.
          </li>
          <li>
            Finance sees every figure. Managers see totals only: an amount drawn from fewer than
            three people is withheld, as is any total it could be worked out from. Hours are always
            shown. Every view is audited.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "capacity",
    title: "Capacity",
    summary: "Teams, what people can give in a month, and allocations to initiatives.",
    group: "Portfolios",
    paths: ["/capacity"],
    body: (
      <>
        <p>
          <Link to="/capacity">Capacity</Link> is for administrators and managers.
        </p>
        <ul>
          <li>
            <strong>Teams</strong> are named sets of people with dated membership and a lead.
          </li>
          <li>
            <strong>Capacity</strong> is a person&apos;s work schedule less holidays and approved
            leave. A team&apos;s capacity counts its members only on the days they are members.
          </li>
          <li>
            <strong>Allocations</strong> give a person or a team a share of an initiative for a
            month. Over 100 % is shown as over-allocated, not refused. Changing an allocation keeps
            the earlier one.
          </li>
          <li>
            Planned hours are estimates. Approved time is the only actual and is shown beside them.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "reconciliation",
    title: "Reconciliation and finance exports",
    summary:
      "A month's labor cost by person and by project and epic, which agree, and a download for accounting.",
    group: "Finance and closing",
    paths: ["/reconciliation"],
    body: (
      <>
        <p>
          <Link to="/reconciliation">Reconciliation</Link> sums a month's cost lines twice: by
          person, and by project and epic (time with no project is grouped by its category). Both
          views sum the same lines, so they agree; the page says so, or asks you to report it.
        </p>
        <ul>
          <li>
            A closed month shows the figures it closed with and counts the adjustments later closes
            posted to it. An open month is worked out from today's records.
          </li>
          <li>
            Choose a row to see its lines and the records each came from: timesheet and version,
            rate, classification and policy version.
          </li>
          <li>
            The page also counts timesheets waiting for approval, periods left out because they are
            not approved, and periods with time missing.
          </li>
          <li>
            <strong>Download</strong> (finance) gives a zip of CSV and JSON Lines with the lines,
            both views, the adjustments, the timesheet decisions behind the lines, a manifest and
            SHA-256 digests. Each download is recorded in the audit log. It contains pay, so keep it
            with finance records; it is never part of audit evidence packages.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "closing",
    title: "Closing months",
    summary:
      "Finance closes each month's labor cost in order; a closed month never changes, and later changes are posted as adjustments.",
    group: "Finance and closing",
    paths: ["/closing"],
    body: (
      <>
        <p>
          <Link to="/closing">Closing</Link> freezes a calendar month's cost lines with the
          timesheet versions, rates, exchange rates and classifications they used.
        </p>
        <ul>
          <li>
            Months close in order, once they have ended. Only approved time is included; periods not
            yet approved are listed in the close.
          </li>
          <li>
            Nothing new can take effect inside a closed month: rates, exchange rates, phases and new
            classification proposals take effect from the first open day. The reporting currency
            cannot change once a month is closed.
          </li>
          <li>
            Time approved late, corrections, ended rates and classifications approved after the
            close are shown as <strong>waiting to be posted</strong>, and posted as adjustments to
            the month they belong to when the next month closes.
          </li>
          <li>
            Only the latest closed month can be reopened, with a reason. The earlier close stays
            readable; closing again records a new close.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "labor-cost",
    title: "Labor cost",
    summary:
      "Approved time priced at each person's rate, converted to the reporting currency and split into CapEx and OpEx.",
    group: "Finance and closing",
    paths: ["/costs"],
    body: (
      <>
        <p>
          <Link to="/costs">Labor cost</Link> prices approved time only, line by line, for a month.
          Only finance sees it, because costs per person reveal pay; every view is recorded in the
          audit log with its filters.
        </p>
        <ul>
          <li>
            <strong>How a line is priced:</strong> its hours (rounded minutes ÷ 60) × the person's
            hourly rate that day × the loaded factor, converted with the exchange rate in force that
            day. Amounts are decimal and rounded half-even to the currency's smallest unit, once per
            line; CapEx is rounded the same way and OpEx is the rest, so every total is the sum of
            its lines.
          </li>
          <li>
            <strong>Actual</strong> lines are priced and classified. <strong>Provisional</strong>{" "}
            lines are priced but have no approved classification yet, so they are neither CapEx nor
            OpEx. <strong>Unpriced</strong> lines have no rate that day, or no exchange rate; their
            hours are still shown.
          </li>
          <li>
            Leave is shown as hours and never priced, since a loaded rate already covers paid leave.
            Submitted and unsubmitted time is not priced.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "classifications",
    title: "CapEx/OpEx",
    summary:
      "Whether approved time is capital (CapEx) or operating (OpEx) expense, proposed by engineering and approved by finance.",
    group: "Finance and closing",
    paths: ["/capex-opex"],
    body: (
      <>
        <p>
          <Link to="/capex-opex">CapEx/OpEx</Link> classifications say how approved time is treated
          in the accounts. Administrators, managers and finance propose; only finance approves,
          citing the capitalization policy version it decided under, and nobody decides their own
          proposal. No work is assumed to qualify: time with no approved classification is pending,
          never CapEx.
        </p>
        <ul>
          <li>
            <strong>What can be classified:</strong> a project, an epic, an issue or a work
            category, from a date, as CapEx, OpEx or mixed with a CapEx percentage, with a
            rationale. Finance may approve with a different treatment, giving a note; the proposal
            is kept beside the decision.
          </li>
          <li>
            <strong>Which one applies:</strong> a work category marked always OpEx (such as meetings
            or training) wins everywhere. A project in its preliminary or post-implementation phase
            is OpEx. Otherwise the most specific approved classification applies: the issue, then
            its epic, then the project, then the work category. Use <em>What applies</em> to check a
            work item on a day.
          </li>
          <li>
            <strong>To review:</strong> approved time nobody has classified, proposals waiting for
            finance, and approvals made under a policy version that has since been replaced.
          </li>
          <li>
            <strong>Policies and phases:</strong> finance keeps capitalization policies, each with
            dated versions of its text, and each project's phase. Neither is ever edited: a new
            version or a new phase takes over from its date.
          </li>
        </ul>
      </>
    ),
  },
  {
    slug: "label-map",
    title: "Label map",
    summary:
      "Which of your labels mean CapEx, OpEx or a mixed share, so labelled work is classified without a proposal per item.",
    group: "Finance and closing",
    paths: ["/label-map"],
    body: (
      <>
        <p>
          Engineering often records whether work is capital or operating expense as labels on epics,
          issues, tasks and stories. The label map says what each of your labels means: CapEx, OpEx,
          or a mixed share with its CapEx percentage. Use whatever label names your teams use; case
          is ignored, and labels the map does not name are ignored.
        </p>
        <ul>
          <li>
            <strong>An item's own label wins.</strong> A story, issue or task with no mapped label
            takes its epic's. Its own mapped label, when it has one, overrides the epic's.
          </li>
          <li>
            <strong>Every epic needs a classification.</strong> An epic with no mapped label, and
            its unlabelled items, are flagged. So is an unlabelled item with no epic, and an item
            whose labels disagree (for example both a CapEx and an OpEx label). Flagged time is
            never counted as OpEx by default.
          </li>
          <li>
            <strong>Finance approves the map, not each item.</strong> Finance proposes a version
            from a date, citing a capitalization policy version; another finance user approves or
            rejects it. Before proposing, <em>Preview coverage</em> shows what the draft would
            classify of approved time in the open months, and what it leaves flagged.
          </li>
        </ul>
        <p>
          Labels are read with time collection: each issue's labels, and the labels of the epic at
          the top of its hierarchy, refreshed once a day. Epics in groups Baluarte does not know are
          shown as not read. Time on a merge request with no mapped label follows the issue it
          closes.
        </p>
        <p>
          <strong>How the map in force is used.</strong> For each day of approved time, the approved
          version in force that day classifies its item. A classification finance made for the issue
          still comes first, and one for the epic comes before the epic's label. Work with no mapped
          label anywhere is classified as before, by the project and its phase. Time on an item
          whose labels disagree stays pending until finance classifies the item. Labor cost lines
          show which labels classified the time, and a closed month records the map version it used:
          a label changed after the close is posted as an adjustment in the next one.
        </p>
      </>
    ),
  },
  {
    slug: "rates",
    title: "Rates",
    summary:
      "Hourly rates per person, the reporting currency and exchange rates that labor cost is priced with.",
    group: "Finance and closing",
    paths: ["/rates"],
    body: (
      <>
        <p>
          <Link to="/rates">Rates</Link> holds what approved time is priced with. Only people in a
          finance group see it: administrators do not see pay unless they are in a finance group
          too. Every change is recorded in the audit log, without the amounts.
        </p>
        <ul>
          <li>
            <strong>Reporting currency:</strong> the one currency costs are reported in. Set it
            first. It can change only while no exchange rate to it is in use.
          </li>
          <li>
            <strong>Rates:</strong> each person's hourly amount from a date, as an employee or a
            contractor, in any currency, with a loaded factor for benefits, taxes and overhead. A
            later rate takes over from its date. Rates are never edited: add a new one, or end one
            entered in error with a reason. A person with no rate on a day has that day's time left
            unpriced and flagged.
          </li>
          <li>
            <strong>Exchange rates:</strong> one unit of a currency in the reporting currency, from
            a date, with where it came from. A cost uses the latest rate on or before its work date;
            with none, the cost is unpriced, never converted at a guess.
          </li>
          <li>
            <strong>Fiscal year:</strong> the month it starts in, January by default, with
            three-month quarters, named by the calendar year it ends in. A change takes effect from
            the first month of a fiscal year under the new start, never inside a closed month; the
            year before it is cut short. Fiscal periods group whole months, so regrouping never
            changes a month&apos;s figures.
          </li>
        </ul>
        <p>
          Classifying work as CapEx or OpEx, calculating costs and closing periods follow in later
          steps of roadmap M17.
        </p>
      </>
    ),
  },
  {
    slug: "connections",
    title: "Connections",
    summary:
      "Collect from GitLab deployments, GitHub organizations and Bitbucket Cloud workspaces, each with its own credential, schedule and health.",
    group: "Connections and inventory",
    paths: ["/connections"],
    body: (
      <>
        <p>
          <Link to="/connections">Connections</Link> lists every GitLab deployment Baluarte collects
          from, with the health of its latest capability, group and project collections.
        </p>
        <ul>
          <li>
            <strong>The primary connection</strong> is the GitLab set in the deployment or on the{" "}
            <Link to="/settings">Settings</Link> page. Its URL, token and schedule stay there; here
            you can test it, collect it now or pause it.
          </li>
          <li>
            <strong>Added connections</strong> each have their own read-only token (
            <code>read_api</code>), stored encrypted and never shown again, their own schedule and
            their own timeout.
          </li>
          <li>
            A connection&apos;s host must resolve to public addresses. For a self-managed GitLab on
            your own network, tick <strong>private network</strong>. Loopback, link-local and cloud
            metadata addresses are always refused, and the check runs again before every collection.
          </li>
          <li>
            <strong>GitHub organizations</strong> on github.com are best added with{" "}
            <strong>Create the App on GitHub</strong>. GitHub opens with a private, read-only App
            already filled in; an owner of the organization creates it there, then installs it.
            GitHub hands the App&apos;s private key straight to Baluarte, which seals it, so nobody
            copies or sees it. An App created but not installed yet waits on this page with an{" "}
            <strong>Install on GitHub</strong> button. A fine-grained personal access token works
            too. Baluarte collects the organization, its repositories, teams and members, branch
            settings, security features, labels and changes, and evaluates them like GitLab&apos;s
            on its schedule.
          </li>
          <li>
            A <strong>webhook</strong> on a GitHub connection is optional. It makes Baluarte read a
            repository again within seconds of a change. The App is created without one. Choose how
            GitHub reaches Baluarte in the connection&apos;s Webhook panel:
            <ul>
              <li>
                <strong>Directly</strong>, when Baluarte has an address GitHub can reach from the
                internet: set up the webhook and copy its URL and secret, shown once, to GitHub.
              </li>
              <li>
                <strong>Through a relay</strong>, when Baluarte is on a private network (the usual
                case). GitHub sends each delivery to a small relay on the internet, and Baluarte
                collects it from inside the network every few seconds; nothing inbound is opened,
                and Baluarte still checks GitHub&apos;s signature. A ready-made relay runs on a free
                Supabase project and is set up entirely in web pages, in about 20 minutes:
                <ol>
                  <li>
                    In Supabase, create a project, run the relay&apos;s SQL in the SQL Editor, and
                    deploy its function as <code>baluarte-relay</code>, then turn off Verify JWT
                    (the function&apos;s Details, Function configuration).
                  </li>
                  <li>
                    Here, choose <strong>Through a relay</strong>, paste the function&apos;s address
                    and copy the pull token, shown once, to the function&apos;s secret{" "}
                    <code>PULL_TOKEN</code>. <strong>Test relay</strong> confirms it.
                  </li>
                  <li>
                    Click <strong>Set up webhook</strong> and, in the GitHub App&apos;s settings,
                    turn its webhook on with the relay&apos;s address, the secret and the events
                    listed.
                  </li>
                </ol>
                The SQL, the function and the full guide are in the deployment&apos;s{" "}
                <code>deploy/webhook-relay</code> folder and <code>docs/WEBHOOK_RELAY.md</code>.
              </li>
            </ul>
          </li>
          <li>
            <strong>Bitbucket Cloud workspaces</strong> are added with the workspace&apos;s ID (as
            in <code>bitbucket.org/&lt;workspace&gt;</code>), an Atlassian account&apos;s e-mail
            address and an API token created with Bitbucket read scopes at id.atlassian.com. Both
            are sealed. Baluarte only reads Bitbucket, with GET requests: change sets, label plans,
            fixes and issues are not offered for it. It collects the workspace, its projects,
            repositories and members, branch restrictions, repository permissions and changes
            (merged pull requests, direct pushes, Pipelines runs and deployments).
            <ul>
              <li>
                <strong>Plan.</strong> Bitbucket does not tell Baluarte the workspace&apos;s plan,
                so it is assumed to be Free, where required approvals only warn, and approval counts
                show as unsupported. If the workspace pays for Standard or Premium, click{" "}
                <strong>Acknowledge a paid plan</strong> on its card; approvals then count only when{" "}
                <em>Prevent a merge with unresolved merge checks</em> is on. The acknowledgement is
                audited and can be withdrawn.
              </li>
              <li>
                Members&apos; two-step verification is not reported by Bitbucket, so that rule shows
                as unsupported.
              </li>
              <li>
                A <strong>webhook</strong> works as on GitHub, directly or through a relay. On the
                Free plan a webhook belongs to one repository: add it in the repository&apos;s
                settings, then Webhooks, with the address, secret and events the Webhook panel
                shows. Branch restrictions and permissions have no events; scheduled collection
                reads them.
              </li>
            </ul>
          </li>
          <li>
            <strong>Fixes for findings</strong> on a GitHub connection shows whether approved
            remediation plans may change its repositories. Baluarte writes only through a GitHub
            App, only after the App&apos;s Administration permission is raised to Read and write on
            GitHub and accepted by an organization owner, and only while the deployment sets{" "}
            <code>BALUARTE_GITHUB_WRITES=true</code>. Collection still asks GitHub for read-only
            tokens. <strong>Change sets</strong> shows the same for template change sets, which need{" "}
            <code>BALUARTE_GITHUB_TEMPLATE_WRITES=true</code> instead.
          </li>
          <li>
            <strong>Pause</strong> stops scheduled collection; <strong>Remove</strong> also forgets
            the token. Either way, the inventory, findings and evidence stay. Adding a removed URL
            again restores it.
          </li>
        </ul>
        <p>
          Every change, test and collection request is in the <Link to="/audit-log">audit log</Link>
          .
        </p>
      </>
    ),
  },
  {
    slug: "settings",
    title: "Settings",
    summary:
      "Identity provider, GitLab connection, review, write tokens, notifications and the check-in.",
    group: "Administration",
    paths: ["/settings"],
    body: (
      <>
        <p>
          <Link to="/settings">Settings</Link> is for administrators, on a larger screen. It is
          grouped by task;{" "}
          <ShowMe to="/settings" target="settings-groups">
            jump to a group
          </ShowMe>{" "}
          from the top.
        </p>
        <Table
          head={["Section", "What it holds"]}
          rows={[
            [
              "Identity provider",
              "The OIDC provider people sign in with, and which provider groups map to each role.",
            ],
            [
              "GitLab connection",
              <>
                The GitLab URL and the read-only token (<code>read_api</code>).{" "}
                <strong>Test connection</strong> checks it and detects what this GitLab supports.
              </>,
            ],
            [
              "Baseline change review",
              "Require a second person to approve baseline, mapping, exclusion and taxonomy changes. Your operating profile may require it.",
            ],
            [
              "Write tokens",
              "Separate tokens for label and issue plans and for remediation plans. Each is stored encrypted, never shown again, and used only when the deployment also switches the writes on.",
            ],
            [
              "Notifications",
              "Email and chat webhook channels for new findings, collection problems, items waiting for review and a weekly digest. Off until you turn a channel on.",
            ],
            [
              "Change evidence and time tracking",
              "Production environments, and how closed-issue rules label and round.",
            ],
            ["Manager scopes", "Which groups each manager may see time per person for."],
            [
              "Compliance",
              "The operating profile, retention, session limits, audit log shipping and backups.",
            ],
            [
              "Check-in",
              "How much the daily check-in with the project's registry says: Limited or Extended.",
            ],
          ]}
        />
        <h2 className="h3">The daily check-in</h2>
        <p>
          Once a day the worker tells the project&apos;s instance registry that this deployment is
          running. The registry answers with a <strong>system license token</strong> that identifies
          the deployment and limits nothing. If the registry cannot be reached, nothing changes and
          the next day&apos;s check-in tries again.{" "}
          <ShowMe to="/settings" target="settings-check-in">
            Check-in
          </ShowMe>{" "}
          shows the exact body the next check-in sends, an example of each level, the token and the
          last attempt.
        </p>
        <ul>
          <li>
            <strong>Limited</strong>, the default, sends the token, the level, Baluarte&apos;s
            version and the host name of Baluarte&apos;s address. The registry also sees the public
            IP address the request comes from.
          </li>
          <li>
            <strong>Extended</strong> also sends how many repositories are monitored, which git
            systems are connected and which compliance frameworks are chosen: counts and names only,
            never repository, project or people&apos;s names, findings, evidence or costs.
          </li>
          <li>
            The community edition has no Off. The sandbox and development mode never check in.
          </li>
        </ul>
        <h2 className="h3">Write tokens, safely</h2>
        <ul>
          <li>
            Baluarte reads GitLab with the read-only token only. A write token is used only to apply
            a plan someone else approved.
          </li>
          <li>
            Use a token that reaches only the groups it must change, on a bot user, with an expiry.
            Remediation needs the Owner role to restrict visibility; label plans do not.
          </li>
          <li>
            The deployment switches (<code>BALUARTE_LABEL_WRITES</code>,{" "}
            <code>BALUARTE_ISSUE_WRITES</code>, <code>BALUARTE_REMEDIATION_WRITES</code>) are off by
            default. While a switch is off, no plan of that kind can be applied, whatever token is
            stored.
          </li>
        </ul>
      </>
    ),
  },
];

/** The topic with this slug, if any. */
export function helpTopic(slug: string): HelpTopic | undefined {
  return helpTopics.find((topic) => topic.slug === slug);
}

/** The topic that explains the page at this path, matched by the longest path prefix. */
export function helpTopicFor(pathname: string): HelpTopic | undefined {
  let best: { topic: HelpTopic; length: number } | undefined;
  for (const topic of helpTopics) {
    for (const path of topic.paths) {
      const matches =
        path === "/" ? pathname === "/" : pathname === path || pathname.startsWith(`${path}/`);
      if (matches && (!best || path.length > best.length)) {
        best = { topic, length: path.length };
      }
    }
  }
  return best?.topic;
}
