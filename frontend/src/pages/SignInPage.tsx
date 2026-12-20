import { FormEvent, useState } from "react";
import { Eye, EyeOff, Lock, LogIn } from "lucide-react";
import { login } from "../api/auth";
import { ApiError } from "../api/client";
import { ErrorState } from "../components/ErrorState";
import { ShieldLogo } from "../components/ShieldLogo";
import type { AuthData } from "../types/api";

interface SignInPageProps {
  startupError?: { code: string; message: string } | null;
  onSuccess: (auth: AuthData) => void;
}

export function SignInPage({ startupError, onSuccess }: SignInPageProps) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<{ code: string; message: string; requestId?: string | null } | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const submittedUser = username.trim();
    const submittedPass = password;
    setPassword("");
    setError(null);
    setPending(true);
    try {
      const data = await login(submittedUser, submittedPass);
      onSuccess(data);
    } catch (err) {
      if (err instanceof ApiError) {
        setError({ code: err.code, message: err.message, requestId: err.requestId });
      } else {
        setError({ code: "SIGN_IN_FAILED", message: "Unable to sign in." });
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="signin-page">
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
              <strong>Local deployment only.</strong> Sign in with a locally initialized account. Public registration is disabled; access is enforced by AWS Cedar on the backend.
            </div>
          </div>

          {startupError && <ErrorState code={startupError.code} message={startupError.message} />}
          {error && <ErrorState code={error.code} message={error.message} requestId={error.requestId} />}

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
              <div className="password-wrap">
                <input
                  id="kavach-password"
                  className="input"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  disabled={pending}
                />
                <button
                  type="button"
                  className="btn-icon"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
                </button>
              </div>
            </div>

            <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={pending}>
              <LogIn size={18} aria-hidden="true" />
              {pending ? "Signing in..." : "Sign in"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
