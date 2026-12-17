/** Application shell: sidebar navigation, topbar, global banners. */

import { useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";

import { useApp } from "../context/AppContext";
import { classNames, shortId } from "../utils/format";
import { AuthDialog } from "./AuthDialog";
import {
  IconAlert,
  IconBot,
  IconExternal,
  IconFlask,
  IconHome,
  IconInbox,
  IconLock,
  IconMenu,
  IconPlus,
  IconSettings,
  IconShield,
  IconUnlock,
  IconZap,
} from "./icons";
import { Toasts } from "./Toasts";

const NAV = [
  {
    section: "Workspace",
    items: [
      { to: "/", label: "Overview", icon: IconHome, end: true },
      { to: "/projects", label: "Projects", icon: IconFlask },
      { to: "/new", label: "New research", icon: IconPlus },
    ],
  },
  {
    section: "Monitor",
    items: [
      { to: "/approvals", label: "Approvals", icon: IconInbox },
      { to: "/agents", label: "Agents", icon: IconBot },
    ],
  },
  {
    section: "System",
    items: [
      { to: "/safety", label: "Safety & controls", icon: IconShield },
      { to: "/settings", label: "Settings", icon: IconSettings },
    ],
  },
];

function crumbsFor(pathname: string): string[] {
  const parts = pathname.split("/").filter(Boolean);
  if (parts.length === 0) return ["Overview"];
  const root = parts[0];
  const map: Record<string, string> = {
    projects: "Projects",
    sessions: "Sessions",
    new: "New research",
    approvals: "Approvals",
    agents: "Agents",
    safety: "Safety & controls",
    settings: "Settings",
  };
  const crumbs = [map[root] ?? root];
  if (parts[1]) crumbs.push(shortId(parts[1], 10));
  if (parts[2]) crumbs.push(parts[2]);
  return crumbs;
}

export function Layout() {
  const location = useLocation();
  const [navOpen, setNavOpen] = useState(false);
  const { connected, healthError, controls, token, setAuthOpen } = useApp();
  const emergency = controls?.emergency_stop ?? false;

  const crumbs = crumbsFor(location.pathname);

  return (
    <div className="app-shell">
      {navOpen && <div className="sidebar-backdrop" onClick={() => setNavOpen(false)} />}
      <aside className={classNames("sidebar", navOpen && "open")}>
        <div className="sidebar-header">
          <Link to="/" className="brand">
            <span className="brand-mark">N</span>
            <span>
              <span className="brand-name">NEXUS LAB</span>
              <span className="brand-sub">Research workspace</span>
            </span>
          </Link>
        </div>
        <nav className="nav" aria-label="Primary">
          {NAV.map((group) => (
            <div key={group.section}>
              <div className="nav-section">{group.section}</div>
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setNavOpen(false)}
                  className={({ isActive }) => classNames("nav-link", isActive && "active")}
                >
                  <item.icon size={16} />
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="row between small">
            <span className="row" style={{ gap: 7 }}>
              <span className={classNames("pulse-dot", connected ? "" : "red")} />
              <span className="muted">{connected ? "API connected" : "API offline"}</span>
            </span>
            <span className="faint mono tiny">v0.1.0</span>
          </div>
          <a
            className="row small muted"
            href="/docs"
            target="_blank"
            rel="noreferrer"
            style={{ gap: 7 }}
          >
            <IconExternal size={13} /> OpenAPI documentation
          </a>
          <p className="sidebar-note">
            Autonomous multi-agent research laboratory. Every claim links back to an
            artifact produced by executed code.
          </p>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="btn btn-ghost btn-icon btn-sm menu-btn"
              onClick={() => setNavOpen((open) => !open)}
              aria-label="Toggle navigation"
            >
              <IconMenu size={16} />
            </button>
            <div className="crumbs">
              {crumbs.map((crumb, index) => (
                <span key={`${crumb}-${index}`} className="row" style={{ gap: 8 }}>
                  {index > 0 && <span className="sep">/</span>}
                  <span className={index === crumbs.length - 1 ? "current" : undefined}>
                    {crumb}
                  </span>
                </span>
              ))}
            </div>
          </div>
          <div className="topbar-right">
            {emergency && (
              <Link to="/safety" className="pill tone-red" title="Emergency stop engaged">
                <span className="dot" /> STOP ENGAGED
              </Link>
            )}
            {healthError && (
              <span className="pill tone-amber" title={healthError.message}>
                <span className="dot" /> reconnecting
              </span>
            )}
            <button
              type="button"
              className="btn btn-ghost btn-icon btn-sm"
              onClick={() => setAuthOpen(true)}
              title={token ? "API token configured" : "Configure API token"}
              aria-label="API authentication"
            >
              {token ? <IconLock size={15} /> : <IconUnlock size={15} />}
            </button>
            <Link to="/new" className="btn btn-primary btn-sm">
              <IconZap size={13} /> New research
            </Link>
          </div>
        </header>

        {(healthError || emergency) && (
          <div style={{ padding: "14px 24px 0" }}>
            {healthError && (
              <div className="banner banner-warn" role="status">
                <IconAlert size={15} />
                <span>
                  Backend unreachable ({healthError.message}). Retrying automatically…
                </span>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => window.location.reload()}
                >
                  Reload
                </button>
              </div>
            )}
            {emergency && (
              <div
                className="banner banner-danger"
                role="alert"
                style={{ marginTop: healthError ? 8 : 0 }}
              >
                <IconAlert size={15} />
                <span>
                  <strong>Emergency stop engaged.</strong> All research execution is halted
                  until it is cleared.
                </span>
                <Link to="/safety" className="btn btn-sm btn-danger">
                  Manage
                </Link>
              </div>
            )}
          </div>
        )}

        <main className="content">
          <Outlet />
        </main>
      </div>

      <AuthDialog />
      <Toasts />
    </div>
  );
}
