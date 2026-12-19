import { BookOpen, ClipboardList, FileUp, Home, MessageSquare } from "lucide-react";
import type { UserInfo } from "../types/api";
import { ShieldLogo } from "./ShieldLogo";

export type WorkspaceTab = "overview" | "library" | "ask" | "import" | "audit";

interface SidebarProps {
  user: UserInfo;
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
}

export function Sidebar({ user, activeTab, onSelectTab }: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="Workspace navigation">
      <div>
        <div className="sidebar-brand">
          <ShieldLogo />
          <div>
            <p className="brand-title">KAVACH TrustPack</p>
            <p className="brand-tagline">When connectivity disappears, trust shouldn&apos;t.</p>
          </div>
        </div>

        <nav className="sidebar-nav" aria-label="Primary sections">
          <button
            type="button"
            className={`nav-item ${activeTab === "overview" ? "active" : ""}`}
            onClick={() => onSelectTab("overview")}
          >
            <Home size={17} aria-hidden="true" />
            Overview
          </button>
          <button
            type="button"
            className={`nav-item ${activeTab === "library" ? "active" : ""}`}
            onClick={() => onSelectTab("library")}
          >
            <BookOpen size={17} aria-hidden="true" />
            Library
          </button>
          <button
            type="button"
            className={`nav-item ${activeTab === "ask" ? "active" : ""}`}
            onClick={() => onSelectTab("ask")}
          >
            <MessageSquare size={17} aria-hidden="true" />
            Ask KAVACH
          </button>

          {user.role === "reviewer" && (
            <>
              <div className="sidebar-section-label">Reviewer Tools</div>
              <button
                type="button"
                className={`nav-item ${activeTab === "import" ? "active" : ""}`}
                onClick={() => onSelectTab("import")}
              >
                <FileUp size={17} aria-hidden="true" />
                Import TrustPack
              </button>
              <button
                type="button"
                className={`nav-item ${activeTab === "audit" ? "active" : ""}`}
                onClick={() => onSelectTab("audit")}
              >
                <ClipboardList size={17} aria-hidden="true" />
                Audit Log
              </button>
            </>
          )}
        </nav>
      </div>

      <div className="sidebar-footer">
        Offline-first prototype · AWS Cedar enforced on backend · Public &amp; fictional data only
      </div>
    </aside>
  );
}
