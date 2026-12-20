import { useCallback, useEffect, useState } from "react";
import { fetchMe, logout } from "./api/auth";
import { ApiError, setUnauthorizedHandler, StaleSessionError } from "./api/client";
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
import type { HealthData, UserInfo } from "./types/api";

export function App() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [health, setHealth] = useState<HealthData | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [startupError, setStartupError] = useState<{ code: string; message: string } | null>(null);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const [tab, setTab] = useState<WorkspaceTab>("overview");
  const [kit, setKit] = useState<KitProgress | null>(null);

  const clearProtectedState = useCallback(() => {
    setUser(null);
    setKit(null);
    setHealth(null);
    setLogoutError(null);
    setTab("overview");
  }, []);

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
      <div key={`${user.id}:${user.role}`}>
        {effectiveTab === "overview" && (
          <OverviewPage user={user} onHealthUpdate={setHealth} onNavigate={setTab} />
        )}
        {effectiveTab === "kit" && (
          <KitPage progress={kit} onProgress={setKit} onGuide={() => setTab("library")} />
        )}
        {effectiveTab === "library" && <LibraryPage />}
        {effectiveTab === "ask" && <AskPage health={health} />}
        {effectiveTab === "import" && user.role === "reviewer" && <ImportPage />}
        {effectiveTab === "audit" && user.role === "reviewer" && <AuditPage />}
      </div>
    </AppShell>
  );
}
