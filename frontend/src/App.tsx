import { useCallback, useEffect, useState } from "react";
import { fetchMe, logout } from "./api/auth";
import { ApiError, bumpAuthEpoch, getAuthEpoch, getCsrfToken, requestJson, setUnauthorizedHandler, StaleSessionError } from "./api/client";
import { isAuthData } from "./api/validators";
import { SourceActions } from "./components/SourceAction";
import { PocketNotes } from "./components/PocketNotes";
import { TrustLens } from "./pages/TrustLens";
import type { PackRef } from "./components/currentSource";
import { AppShell } from "./components/AppShell";
import { LoadingState } from "./components/LoadingState";
import { titles, type WorkspaceTab } from "./components/Sidebar";
import { AskPage } from "./pages/AskPage";
import { AuditPage } from "./pages/AuditPage";
import { ImportPage } from "./pages/ImportPage";
import { KitPage, type KitProgress } from "./pages/KitPage";
import { LibraryPage } from "./pages/LibraryPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SignInPage } from "./pages/SignInPage";
import type { AuthData, HealthData, UserInfo } from "./types/api";

export function App() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [health, setHealth] = useState<HealthData | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [startupError, setStartupError] = useState<{ code: string; message: string } | null>(null);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const [tab, setTab] = useState<WorkspaceTab>("overview");
  const [reviewed, setReviewed] = useState<PackRef[]>([]);
  const [kit, setKit] = useState<KitProgress | null>(null);

  const clearProtectedState = useCallback(() => {
    setUser(null);
    setKit(null);
    setReviewed([]);
    setHealth(null);
    setLogoutError(null);
    setTab("overview");
  }, []);

  // The HttpOnly cookie can change in another tab. Check the session-bound CSRF
  // value as well as identity, without replacing the active client's CSRF token.
  const checkSession = useCallback(async () => {
    const epoch = getAuthEpoch();
    if (!user) return false;
    try {
      const data = await requestJson<AuthData>("/auth/me", { validateData: isAuthData });
      if (epoch !== getAuthEpoch()) return false;
      if (data.user.id === user.id && data.user.role === user.role && data.csrf_token === getCsrfToken()) return true;
    } catch {
      if (epoch !== getAuthEpoch()) return false;
    }
    bumpAuthEpoch();
    clearProtectedState();
    return false;
  }, [user, clearProtectedState]);

  useEffect(() => {
    if (!user) return;
    const check = () => { if (!document.hidden) void checkSession(); };
    const interval = window.setInterval(check, 15000);
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [user, checkSession]);

  useEffect(() => {
    setUnauthorizedHandler(clearProtectedState);
    return () => setUnauthorizedHandler(null);
  }, [clearProtectedState]);

  useEffect(() => {
    function handlePageShow(event: PageTransitionEvent) {
      if (!event.persisted) {
        return;
      }
      clearProtectedState();
      setCheckingSession(true);
      fetchMe()
        .then((res) => setUser(res.user))
        .catch(() => clearProtectedState())
        .finally(() => setCheckingSession(false));
    }
    window.addEventListener("pageshow", handlePageShow);
    return () => window.removeEventListener("pageshow", handlePageShow);
  }, [clearProtectedState]);

  useEffect(() => {
    document.documentElement.scrollTop = 0;
  }, [tab, user]);

  useEffect(() => {
    const controller = new AbortController();
    fetchMe(controller.signal)
      .then((res) => {
        setUser(res.user);
        setStartupError(null);
      })
      .catch((err) => {
        if (controller.signal.aborted || err instanceof StaleSessionError) {
          return;
        }
        setUser(null);
        if (err instanceof ApiError && err.status !== 401) {
          setStartupError({ code: err.code, message: err.message });
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setCheckingSession(false);
        }
      });
    return () => controller.abort();
  }, []);

  async function handleLogout() {
    setLoggingOut(true);
    setLogoutError(null);
    try {
      await logout();
      clearProtectedState();
    } catch (err) {
      setLogoutError(
        err instanceof ApiError
          ? `${err.code}: ${err.message} (Server-side session revocation could not be confirmed.)`
          : "Sign out failed; server-side session revocation could not be confirmed.",
      );
    } finally {
      setLoggingOut(false);
    }
  }

  if (checkingSession) {
    return (
      <div className="signin-page">
        <div className="signin-wrap">
          <div className="card">
            <LoadingState message="Checking local session..." />
          </div>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <SignInPage
        startupError={startupError}
        onSuccess={(auth) => {
          setStartupError(null);
          setLogoutError(null);
          setUser(auth.user);
          setTab("overview");
        }}
      />
    );
  }

  const effectiveTab: WorkspaceTab =
    user.role !== "reviewer" && (tab === "import" || tab === "audit") ? "overview" : tab;

  return (
    <PocketNotes key={JSON.stringify([user.id, user.role])} checkSession={checkSession}>
      <AppShell
        user={user}
        activeTab={effectiveTab}
        pageTitle={titles[effectiveTab]}
        health={health}
        logoutError={logoutError}
        loggingOut={loggingOut}
        onSelectTab={(next) => {
          setLogoutError(null);
          setTab(next);
        }}
        onLogout={() => void handleLogout()}
      >
        {/* Discard the mounted view when account or role changes. */}
        <SourceActions>
          {effectiveTab === "overview" && (
            <OverviewPage user={user} onHealthUpdate={setHealth} onNavigate={setTab}
              reviewed={reviewed} onReviewed={(ref, visible) => setReviewed(prev => [
                ref, ...prev.filter(item => item.packId !== ref.packId &&
                  visible.some(pack => pack.id === item.packId && pack.version === item.version)),
              ].slice(0, 32))} />
          )}
          {effectiveTab === "kit" && (
            <KitPage progress={kit} onProgress={setKit} onGuide={() => setTab("library")} />
          )}
          {effectiveTab === "trust" && <TrustLens user={user} onNavigate={setTab} onHealthUpdate={setHealth} />}
          {effectiveTab === "library" && <LibraryPage />}
          {effectiveTab === "ask" && <AskPage health={health} />}
          {effectiveTab === "import" && user.role === "reviewer" && <ImportPage />}
          {effectiveTab === "audit" && user.role === "reviewer" && <AuditPage />}
        </SourceActions>
      </AppShell>
    </PocketNotes>
  );
}
