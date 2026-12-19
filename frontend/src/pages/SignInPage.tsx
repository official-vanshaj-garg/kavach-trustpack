import { FormEvent, useState } from "react";
import { AlertCircle, Lock, LogIn } from "lucide-react";
import { ApiError, api } from "../api/client";
import { ShieldLogo } from "../components/ShieldLogo";
import type { AuthData } from "../types/api";

interface SignInPageProps {
  onSuccess: (auth: AuthData) => void;
}

export function SignInPage({ onSuccess }: SignInPageProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setPending(true);
    try {
      const data = await api.login(username.trim(), password);
      onSuccess(data);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(`${err.code}: ${err.message}`);
      } else {
        setError("Unable to sign in.");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="signin-wrap">
      <div className="card">
        <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 16 }}>
          <ShieldLogo />
          <div>
            <h1 style={{ margin: 0, fontSize: 24 }}>KAVACH TrustPack</h1>
            <p style={{ margin: 0, fontSize: 13, color: "var(--muted)" }}>
              When connectivity disappears, trust shouldn&apos;t.
            </p>
          </div>
        </div>

        <div className="alert alert-info" role="note">
          <Lock size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Local deployment only.</strong> Sign in with a locally provisioned demo account
            (<code>demo-reader</code> or <code>demo-reviewer</code>). Public registration is disabled.
          </div>
        </div>

        {error && (
          <div className="alert alert-error" role="alert">
            <AlertCircle size={18} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="kavach-username">Username</label>
            <input
              id="kavach-username"
              className="input"
              type="text"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              disabled={pending}
            />
          </div>

          <div className="field">
            <label htmlFor="kavach-password">Password</label>
            <input
              id="kavach-password"
              className="input"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              disabled={pending}
            />
          </div>

          <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={pending}>
            <LogIn size={18} aria-hidden="true" />
            {pending ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}
