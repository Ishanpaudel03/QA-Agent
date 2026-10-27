import { useEffect, useRef, useState } from "react";
import { api, type Target } from "../api";

interface Props {
  target: Target | null; // null = create
  onClose: () => void;
  onSaved: (t: Target) => void;
}

const RULES_PLACEHOLDER = `Business rules and limits the agent must follow, e.g.
- Use only the test customer qa+1@example.com.
- Card payments: sandbox test cards only.
- Never touch order #12345. Don't refund, delete or email suppliers.`;

/** Create or edit a site to test, and save its login (a person solves the CAPTCHA). */
export function TargetDialog({ target, onClose, onSaved }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState(target?.name ?? "");
  const [baseUrl, setBaseUrl] = useState(target?.base_url ?? "");
  const [rules, setRules] = useState(target?.rules ?? "");
  const [loginUrl, setLoginUrl] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "login">("");
  const [error, setError] = useState("");
  const [loggedIn, setLoggedIn] = useState(target?.logged_in ?? false);

  useEffect(() => {
    dialog.current?.showModal(); // native modal: focus trap and Escape to close for free
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy("save");
    setError("");
    try {
      const body = { name, base_url: baseUrl, rules };
      onSaved(target ? await api.updateTarget(target.id, body) : await api.createTarget(body));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function login() {
    if (!target) return;
    setBusy("login");
    setError("");
    try {
      const t = await api.login(target.id, loginUrl.trim() || undefined);
      setLoggedIn(t.logged_in);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  return (
    <dialog ref={dialog} className="dialog" onClose={onClose} aria-labelledby="target-dialog-title">
      <form onSubmit={save}>
        <h2 id="target-dialog-title">{target ? `Edit ${target.name}` : "Add a site to test"}</h2>
        <label htmlFor="t-name">Name</label>
        <input id="t-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={100}
          placeholder="B5 staging" />
        <label htmlFor="t-url">Start URL</label>
        <input id="t-url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} required
          placeholder="https://shop-a5it.sta5sync.com/reseller" />
        <label htmlFor="t-rules">Rules for the agent</label>
        <textarea id="t-rules" value={rules} onChange={(e) => setRules(e.target.value)} rows={6}
          placeholder={RULES_PLACEHOLDER} />

        {target && (
          <fieldset className="login-box">
            <legend>Login</legend>
            <p>
              {loggedIn ? "A login session is saved for this site." : "No saved login."} For sites with a CAPTCHA,
              a browser window opens on this computer: log in yourself, and the session is saved when you leave the
              login page. The agent never sees your password.
            </p>
            <label htmlFor="t-login">Login page URL (optional)</label>
            <input id="t-login" value={loginUrl} onChange={(e) => setLoginUrl(e.target.value)}
              placeholder={`${target.base_url.replace(/\/$/, "")}/auth/login`} />
            <button type="button" className="btn" onClick={login} disabled={busy !== ""}>
              {busy === "login" ? "Waiting for you to log in in the browser window…" : loggedIn ? "Log in again" : "Open browser to log in"}
            </button>
          </fieldset>
        )}

        {error && <p className="warn" role="alert">{error}</p>}
        <div className="dialog-actions">
          <button type="button" className="btn ghost" onClick={() => dialog.current?.close()}>Close</button>
          <button type="submit" className="btn primary" disabled={busy !== ""}>
            {busy === "save" ? "Saving…" : target ? "Save" : "Add site"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
