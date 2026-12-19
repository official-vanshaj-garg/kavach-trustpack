import { useEffect, useState } from "react";
import { BookOpen, ClipboardList, FileUp, Home, LogOut, MessageSquare } from "lucide-react";
import { api } from "./api/client";
import { ShieldLogo } from "./components/ShieldLogo";
import { AskPage } from "./pages/AskPage";
import { AuditPage } from "./pages/AuditPage";
import { ImportPage } from "./pages/ImportPage";
import { LibraryPage } from "./pages/LibraryPage";
import { OverviewPage } from "./pages/OverviewPage";
import { SignInPage } from "./pages/SignInPage";
import type { UserInfo } from "./types/api";

type Tab = "overview" | "library" | "ask" | "import" | "audit";

export function App() {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [checkingSession, setCheckingSession] = useState(true);
  const [tab, setTab] = useState<Tab>("overview");

  useEffect(() => {
    let active = true;
    api.me()
      .then((res) => {
        if (active) {
          setUser(res.user);
        }
      })
      .catch(() => {
        if (active) {
          setUser(null);
        }
      })
      .finally(() => {
        if (active) {
          setCheckingSession(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleLogout() {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setTab("overview");
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <ShieldLogo />
          <div>
            <p className="brand-title">KAVACH TrustPack</p>
            <p className="brand-tagline">When connectivity disappears, trust shouldn&apos;t.</p>
          </div>
        </div>

        {user && (
          <>
            <nav className="nav-tabs" aria-label="Primary workspace navigation">
              <button
                type="button"
                className={`nav-tab ${tab === "overview" ? "active" : ""}`}
                onClick={() => setTab("overview")}
              >
                <Home size={16} aria-hidden="true" />
                Overview
              </button>
              <button
                type="button"
                className={`nav-tab ${tab === "library" ? "active" : ""}`}
                onClick={() => setTab("library")}
              >
                <BookOpen size={16} aria-hidden="true" />
                Library
              </button>
              <button
                type="button"
                className={`nav-tab ${tab === "ask" ? "active" : ""}`}
                onClick={() => setTab("ask")}
              >
                <MessageSquare size={16} aria-hidden="true" />
                Ask
              </button>
              {user.role === "reviewer" && (
                <>
                  <button
                    type="button"
                    className={`nav-tab ${tab === "import" ? "active" : ""}`}
                    onClick={() => setTab("import")}
                  >
                    <FileUp size={16} aria-hidden="true" />
                    Import
                  </button>
                  <button
                    type="button"
                    className={`nav-tab ${tab === "audit" ? "active" : ""}`}
                    onClick={() => setTab("audit")}
                  >
                    <ClipboardList size={16} aria-hidden="true" />
                    Audit
                  </button>
                </>
              )}
            </nav>

            <div className="user-bar">
              <span className="badge badge-neutral">
                {user.id} · {user.role}
              </span>
              <button type="button" className="btn btn-secondary" onClick={() => void handleLogout()}>
                <LogOut size={16} aria-hidden="true" />
                Sign out
              </button>
            </div>
          </>
        )}
      </header>

      <main className="main-content">
        {checkingSession ? (
          <div className="card">Checking local session...</div>
        ) : !user ? (
          <SignInPage
            onSuccess={(auth) => {
              setUser(auth.user);
              setTab("overview");
            }}
          />
        ) : (
          <>
            {tab === "overview" && <OverviewPage user={user} onNavigate={setTab} />}
            {tab === "library" && <LibraryPage />}
            {tab === "ask" && <AskPage />}
            {tab === "import" && user.role === "reviewer" && <ImportPage />}
            {tab === "audit" && user.role === "reviewer" && <AuditPage />}
          </>
        )}
      </main>

      <footer className="footer-note">
        KAVACH TrustPack · Independent AWS Winter Hacks 2026 prototype · Public and fictional demonstration data only
      </footer>
    </div>
  );
}
