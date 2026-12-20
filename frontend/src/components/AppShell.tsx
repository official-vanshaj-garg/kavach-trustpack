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
      <Sidebar user={user} activeTab={activeTab} onSelectTab={onSelectTab} loggingOut={loggingOut} onLogout={onLogout} />
      <div className="workspace-main">
        <Header
          title={pageTitle}
          onHome={() => onSelectTab("overview")}
          user={user}
          health={health}
        />
        <main className="main-content">
          {logoutError && <ErrorState code="LOGOUT_FAILED" message={logoutError} />}
          {children}
        </main>
      </div>
    </div>
  );
}
