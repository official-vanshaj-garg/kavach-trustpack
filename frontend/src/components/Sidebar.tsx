import { Backpack, BookOpen, Ellipsis, History, House, LogOut, Search, ShieldCheck, UploadCloud } from "lucide-react";
import type { UserInfo } from "../types/api";
import { Brand } from "./ShieldLogo";
import { Popover } from "./Popover";

export const titles = {
  overview: "Home",
  kit: "My Readiness",
  trust: "TrustLens",
  library: "Field Guide",
  ask: "Find Guidance",
  import: "Manage Updates",
  audit: "Activity History",
};
export type WorkspaceTab = keyof typeof titles;

interface SidebarProps {
  user: UserInfo;
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
  onLogout: () => void;
  loggingOut: boolean;
}

export function Sidebar({ user, activeTab, onSelectTab, onLogout, loggingOut }: SidebarProps) {
  function link(tab: WorkspaceTab, Icon: typeof House, compact?: string) {
    return (
      <button type="button" className="nav-item" aria-label={titles[tab]}
        aria-current={activeTab === tab ? "page" : undefined} onClick={() => onSelectTab(tab)}>
        <Icon size={20} aria-hidden="true" />
        <span className={compact ? "wide-label" : undefined}>{titles[tab]}</span>
        {compact && <span className="compact-label">{compact}</span>}
      </button>
    );
  }

  const reviewer = user.role === "reviewer" && (
    <>
      <div className="nav-group">Reviewer tools</div>
      {link("import", UploadCloud)}
      {link("audit", History)}
    </>
  );
  const signOut = (
    <button type="button" className="nav-item" onClick={onLogout} disabled={loggingOut}>
      <LogOut size={19} aria-hidden="true" />{loggingOut ? "Signing out…" : "Sign out"}
    </button>
  );

  return (
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Primary sections">
        <div className="nav-group">Workspace</div>
        {link("overview", House)}
        {link("kit", Backpack, "Readiness")}
        {link("library", BookOpen, "Guide")}
        {link("ask", Search, "Find")}
        <div className="desktop-tools">{link("trust", ShieldCheck)}{reviewer}</div>
        <Popover label={<><Ellipsis size={20} aria-hidden="true" />More</>} className="more" key={activeTab}>
          {link("trust", ShieldCheck)}
          {reviewer}
          {signOut}
        </Popover>
      </nav>
      <div className="sidebar-base">{signOut}</div>
    </aside>
  );
}
