import { useEffect, useId, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import {
  changeOwnPassword,
  chooseNewPassword,
  getPasswordStatus,
  type PasswordStatus,
} from "../api/localAuth";
import { useAuth } from "../auth/context";

const MIN_LENGTH = 12;

/** Leave for the next page, reloading so the session is read afresh. */
function go(path: string) {
  window.location.assign(path);
}

function Shell({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby="page-title" className="container container-tight py-4">
      <div className="card card-md">
        <div className="card-body stack-3">
          <h1 id="page-title" className="h2 text-center mb-0">
            {title}
          </h1>
          {children}
        </div>
      </div>
    </section>
  );
}

function problem(password: string, confirmation: string): string | null {
  if (password.length < MIN_LENGTH) {
    return `Use at least ${String(MIN_LENGTH)} characters. A few unrelated words make a good password.`;
  }
  if (password !== confirmation) return "The two new passwords are not the same.";
  return null;
}

function PasswordForm({
  current,
  submitLabel,
  onSubmit,
}: {
  /** Ask for the current password too: changing it while signed in. */
  current: boolean;
  submitLabel: string;
  onSubmit: (password: string, currentPassword: string) => Promise<void>;
}) {
  const id = useId();
  const [currentPassword, setCurrentPassword] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = problem(password, confirmation);
    setFailure(found);
    if (found) return;
    setBusy(true);
    try {
      await onSubmit(password, currentPassword);
    } catch (error) {
      setFailure(error instanceof ApiError ? error.message : "The password was not changed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack-3" onSubmit={(event) => void submit(event)} noValidate>
      {failure && (
        <p role="alert" className="alert alert-danger text-body mb-0">
          {failure}
        </p>
      )}
      {current && (
        <div>
          <label htmlFor={`${id}-current`} className="form-label">
            Current password
          </label>
          <input
            id={`${id}-current`}
            type="password"
            className="form-control"
            autoComplete="current-password"
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            required
          />
        </div>
      )}
      <div>
        <label htmlFor={`${id}-new`} className="form-label">
          New password
        </label>
        <input
          id={`${id}-new`}
          type="password"
          className="form-control"
          autoComplete="new-password"
          aria-describedby={`${id}-hint`}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />
        <p id={`${id}-hint`} className="form-hint">
          At least {MIN_LENGTH} characters, not a common password, and not containing your username.
        </p>
      </div>
      <div>
        <label htmlFor={`${id}-confirm`} className="form-label">
          New password again
        </label>
        <input
          id={`${id}-confirm`}
          type="password"
          className="form-control"
          autoComplete="new-password"
          value={confirmation}
          onChange={(event) => setConfirmation(event.target.value)}
          required
        />
      </div>
      <button type="submit" className="btn btn-primary w-100" disabled={busy}>
        {busy ? "Saving…" : submitLabel}
      </button>
    </form>
  );
}

type Pending = { status: PasswordStatus } | "none" | null;

/**
 * A new password for a local account: chosen at sign-in when the account must change it (the
 * built-in administrator's default password always must), or changed later while signed in.
 */
export function ChangePasswordPage() {
  const [params] = useSearchParams();
  const returnTo = params.get("return_to") ?? "/";
  const { session } = useAuth();
  const [pending, setPending] = useState<Pending>(null);
  const [changed, setChanged] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getPasswordStatus(controller.signal).then(
      (status) => setPending({ status }),
      () => {
        if (!controller.signal.aborted) setPending("none");
      },
    );
    return () => controller.abort();
  }, []);

  if (pending === null || session.status === "loading") {
    return (
      <Shell title="Choose a new password">
        <p className="text-secondary text-center">Loading…</p>
      </Shell>
    );
  }

  if (pending !== "none") {
    const { username, csrf_token: csrf } = pending.status;
    return (
      <Shell title="Choose a new password">
        <p className="mb-0">
          You signed in as <strong>{username}</strong>. Choose a new password to continue; the one
          you used no longer works afterwards.
        </p>
        <PasswordForm
          current={false}
          submitLabel="Save and continue"
          onSubmit={async (password) => go(await chooseNewPassword(password, returnTo, csrf))}
        />
      </Shell>
    );
  }

  if (session.status === "signed_in" && session.user.local_account === true) {
    const csrf = session.user.csrf_token;
    return (
      <Shell title="Change your password">
        {changed ? (
          <>
            <p role="status" className="alert alert-success text-body mb-0">
              Your password is changed. Any other browser signed in as you has been signed out.
            </p>
            <Link to="/" className="btn btn-primary w-100">
              Continue
            </Link>
          </>
        ) : (
          <PasswordForm
            current
            submitLabel="Change password"
            onSubmit={async (password, currentPassword) => {
              await changeOwnPassword(currentPassword, password, csrf);
              setChanged(true);
            }}
          />
        )}
      </Shell>
    );
  }

  return (
    <Shell title="Choose a new password">
      <p role="alert" className="alert alert-warning text-body mb-0">
        No sign-in is waiting for a new password. It may have expired; sign in again.
      </p>
      <Link to="/sign-in" className="btn btn-primary w-100">
        Sign in
      </Link>
    </Shell>
  );
}
