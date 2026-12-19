import { LogOut, Shield, UserCheck } from "lucide-react";
import type { HealthData, UserInfo } from "../types/api";

interface HeaderProps {
  title: string;
  user: UserInfo;
  health: HealthData | null;
  loggingOut: boolean;
  onLogout: () => void;
}

export function Header({ title, user, health, loggingOut, onLogout }: HeaderProps) {
  return (
    <header className="topbar">
      <h2 className="topbar-title">{title}</h2>
      <div className="topbar-right">
        {health && (
          <span
            className={`badge ${health.db && health.cedar_ready ? "badge-accepted" : "badge-review"}`}
          >
            <Shield size={14} aria-hidden="true" />
            {health.db && health.cedar_ready ? "Runtime Ready" : "Degraded"}
          </span>
        )}
        <span className="badge badge-neutral">
          <UserCheck size={14} aria-hidden="true" />
          {user.id} · {user.role}
        </span>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={onLogout}
          disabled={loggingOut}
        >
          <LogOut size={15} aria-hidden="true" />
          {loggingOut ? "Signing out..." : "Sign out"}
        </button>
      </div>
    </header>
  );
}
