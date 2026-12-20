import type { ReactNode } from "react";
import type { HealthData, UserInfo } from "../types/api";
import { ErrorState } from "./ErrorState";
import { Header } from "./Header";
import { Sidebar, type WorkspaceTab } from "./Sidebar";

interface AppShellProps {
  user: UserInfo;
  activeTab: WorkspaceTab;
  pageTitle: string;
  health: HealthData | null;
  logoutError: string | null;
  loggingOut: boolean;
  onSelectTab: (tab: WorkspaceTab) => void;
  onLogout: () => void;
  children: ReactNode;
}

export function AppShell({
  user,
  activeTab,
  pageTitle,
  health,
  logoutError,
  loggingOut,
  onSelectTab,
  onLogout,
  children,
}: AppShellProps) {
  return (
    <div className="workspace-layout">
      <Sidebar user={user} activeTab={activeTab} onSelectTab={onSelectTab} />
      <div className="workspace-main">
        <Header
          title={pageTitle}
          user={user}
          health={health}
          loggingOut={loggingOut}
          onLogout={onLogout}
        />
        <main className="main-content">
          {logoutError && <ErrorState code="LOGOUT_FAILED" message={logoutError} />}
          {children}
        </main>
        <footer className="footer-note">
          KAVACH TrustPack · Independent AWS Winter Hacks 2026 prototype · Loopback local workspace
        </footer>
      </div>
    </div>
  );
}
