import { ChevronDown, ChevronRight, House, NotebookPen, Server, UserRound } from "lucide-react";
import type { HealthData, UserInfo } from "../types/api";
import { ReadinessBadge } from "./StatusBadge";
import { About, demoProfile } from "./Profile";
import { Popover } from "./Popover";
import { usePocket } from "./PocketNotes";
import { Brand } from "./ShieldLogo";

interface HeaderProps {
  title: string;
  onHome: () => void;
  user: UserInfo;
  health: HealthData | null;
}

export function Header({ title, onHome, user, health }: HeaderProps) {
  const openNotes = usePocket();
  const profile = demoProfile(user);
  const ready = health?.db && health.cedar_ready;
  return (
    <header className="topbar">
      <div className="location">
        {title === "Home" ? <><House size={18} aria-hidden="true" />Home</> : (
          <>
            <button className="link" type="button" onClick={onHome} aria-label="Back to Home">
              <House size={17} aria-hidden="true" />Home
            </button>
            <ChevronRight size={16} aria-hidden="true" />{title}
          </>
        )}
      </div>
      <Brand />
      <div className="topbar-right">
        {openNotes && <button type="button" className="notes-launch" onClick={() => openNotes()}
          aria-label="My Pocket Notes" aria-haspopup="dialog">
          <NotebookPen size={19} aria-hidden="true" /><span>Pocket Notes</span>
        </button>}
        <Popover name={ready ? "Local services ready" : health ? "Service issue" : "Local services"} className={ready ? "services ready" : "services"} label={
          <><Server size={16} aria-hidden="true" />
            <span>{ready ? "Local services ready" : health ? "Service issue" : "Local services"}</span>
            <ChevronDown size={14} aria-hidden="true" /></>
        }>
          <strong>Local services</strong>
          {health ? (
            <>
              <ReadinessBadge ready={health.db} label="Database" />
              <ReadinessBadge ready={health.cedar_ready} label="AWS Cedar" />
              <ReadinessBadge ready={health.ai_ready} label="Local AI" />
              <small>KAVACH {health.version} · Last service check</small>
            </>
          ) : <p>Refresh Home to check local services.</p>}
        </Popover>
        <Popover className="profile" name={`Account · ${profile?.name ?? user.id} · ${user.role}`} label={
          <>
            <span className="avatar" aria-hidden="true">{profile ? profile.name[0] : <UserRound size={18} />}</span>
            <span className="identity">{profile?.name ?? user.id}<small>{user.role}{profile && " · Demo"}</small></span>
            <ChevronDown size={16} aria-hidden="true" />
          </>
        }>
          <strong>{profile ? `${profile.name} · Fictional demo profile` : "Local account"}</strong>
          {profile && <dl className="service-card">
            <div><dt>Masked name</dt><dd>{profile.masked}</dd></div>
            <div><dt>Call sign</dt><dd>{profile.name}</dd></div>
            <div><dt>Fictional rank</dt><dd>{profile.rank}</dd></div>
            <div><dt>Demo ID</dt><dd><code>{profile.code}</code></dd></div>
          </dl>}
          <small>Access is based on your local account</small>
          <span>{user.id} · {user.role}</span>
          <About />
        </Popover>
      </div>
    </header>
  );
}
