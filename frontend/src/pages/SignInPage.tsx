import { FormEvent, useState } from "react";
import { ArrowRight, Eye, EyeOff, KeyRound, ShieldCheck, UserRound } from "lucide-react";
import { login } from "../api/auth";
import { ApiError } from "../api/client";
import { ErrorState } from "../components/ErrorState";
import { About } from "../components/Profile";
import { Brand } from "../components/ShieldLogo";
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
      <section className="signin-view">
        <Brand />
        <div className="signin-intro">
          <h1>When connectivity disappears,<br /><em>trust shouldn’t.</em></h1>
          <p>Winter preparedness guidance from signed TrustPacks, right on this device.</p>
        </div>
      </section>
      <div className="signin-wrap">
        <div className="signin-form">
          <div className="eyebrow"><ShieldCheck size={17} /> Local account</div>
          <h2>Sign in to KAVACH</h2>
          <p>Use the account set up on this device.</p>
          {startupError && <ErrorState code={startupError.code} message={startupError.message} />}
          {error && <ErrorState code={error.code} message={error.message} requestId={error.requestId} />}

          <form onSubmit={handleSubmit}>
            <div className="field">
              <label htmlFor="kavach-username">Username</label>
              <div className="input-wrap">
                <UserRound size={18} aria-hidden="true" />
                <input
                  id="kavach-username"
                  placeholder="Enter your username"
                  className="input"
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  required
                  disabled={pending}
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="kavach-password">Password</label>
              <div className="input-wrap">
                <KeyRound size={18} aria-hidden="true" />
                <input
                  id="kavach-password"
                  placeholder="Enter your password"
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

            <button type="submit" className="btn btn-primary" disabled={pending}>
              {pending ? "Signing in…" : "Sign in"} <ArrowRight size={18} aria-hidden="true" />
            </button>
          </form>
          <About />
        </div>
      </div>
    </div>
  );
}
