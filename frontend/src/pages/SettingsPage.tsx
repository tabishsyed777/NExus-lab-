/** System settings, authentication, model providers and configuration dump. */

import { Link } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { JsonView } from "../components/JsonView";
import { Pill } from "../components/Pill";
import { ErrorState, LoadingState } from "../components/States";
import {
  IconCpu,
  IconExternal,
  IconLock,
  IconUnlock,
} from "../components/icons";
import { formatDateTime } from "../utils/format";

export function SettingsPage() {
  const { health, connected, token, setAuthOpen } = useApp();
  const settings = useResource((signal) => api.settings(signal), "settings-dump", {
    intervalMs: 30000,
  });
  const models = useResource((signal) => api.models(signal), "settings-models", {
    intervalMs: 15000,
  });

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Settings</h1>
          <p className="page-subtitle">
            Connection, authentication, model providers and the effective configuration.
          </p>
        </div>
        <div className="page-actions">
          <Pill tone={connected ? "green" : "red"} dot>
            {connected ? "connected" : "offline"}
          </Pill>
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-header">
            <span className="card-title">API authentication</span>
            <div className="card-actions">
              <Pill tone={token ? "green" : "gray"}>
                {token ? "token configured" : "no token"}
              </Pill>
            </div>
          </div>
          <div className="card-body stack">
            <p className="small muted" style={{ margin: 0 }}>
              When the backend runs with <code>NEXUS_API_KEY</code>, every request must carry
              a Bearer token. The token is stored in this browser only.
            </p>
            <div className="row">
              <button type="button" className="btn" onClick={() => setAuthOpen(true)}>
                {token ? <IconLock size={13} /> : <IconUnlock size={13} />}
                {token ? "Manage token" : "Add token"}
              </button>
              <span className="tiny faint">
                {token ? "Requests are authenticated." : "Requests are sent without a token."}
              </span>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Connection</span>
          </div>
          <div className="card-body">
            <dl className="detail-list">
              <dt>API base</dt>
              <dd className="mono">{window.location.origin}/api</dd>
              <dt>Status</dt>
              <dd>{connected ? "connected" : "unreachable"}</dd>
              <dt>App</dt>
              <dd>{health?.app ?? "NEXUS LAB"}</dd>
              <dt>Version</dt>
              <dd>{health?.version ?? "0.1.0"}</dd>
              <dt>Environment</dt>
              <dd>{health?.environment ?? "unknown"}</dd>
              <dt>Checked</dt>
              <dd>{formatDateTime(new Date().toISOString())}</dd>
            </dl>
            <div className="row mt-3" style={{ gap: 8 }}>
              <a className="btn btn-sm" href="/docs" target="_blank" rel="noreferrer">
                <IconExternal size={12} /> OpenAPI docs
              </a>
              <a className="btn btn-sm" href="/redoc" target="_blank" rel="noreferrer">
                ReDoc
              </a>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Model providers</span>
            <div className="card-actions">
              <Pill tone="violet">{models.data?.mode ?? "..."} mode</Pill>
            </div>
          </div>
          <div className="card-body">
            {models.error && !models.data && (
              <ErrorState error={models.error} onRetry={models.refresh} />
            )}
            {!models.data && models.loading && <LoadingState label="Loading model stats" />}
            {models.data && (
              <dl className="detail-list">
                <dt>Mode</dt>
                <dd>{models.data.mode}</dd>
                <dt>Providers</dt>
                <dd className="mono">{models.data.providers.join(", ")}</dd>
                <dt>Tokens used</dt>
                <dd className="mono">{models.data.tokens_used.toLocaleString()}</dd>
                <dt>Cost</dt>
                <dd className="mono">${models.data.cost_used_usd.toFixed(4)}</dd>
                <dt>Cache entries</dt>
                <dd className="mono">{models.data.cache_entries}</dd>
              </dl>
            )}
            <p className="tiny faint mt-3">
              Providers are configured on the backend through environment variables
              (e.g. <code>OPENAI_API_KEY</code>); secrets are never exposed to this client.
            </p>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Workspace</span>
          </div>
          <div className="card-body stack small">
            <Link to="/agents" className="row" style={{ gap: 8 }}>
              <IconCpu size={13} /> 15 specialized agents
            </Link>
            <Link to="/approvals" className="row" style={{ gap: 8 }}>
              <IconCpu size={13} /> Human approval center
            </Link>
            <Link to="/safety" className="row" style={{ gap: 8 }}>
              <IconCpu size={13} /> Safety controls
            </Link>
            <hr className="divider" />
            <p className="tiny faint" style={{ margin: 0 }}>
              NEXUS LAB · Autonomous Agentic AI Research Laboratory · v0.1.0
            </p>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <span className="card-title">Effective configuration</span>
          <span className="card-subtitle">secrets are stripped by the backend</span>
          <div className="card-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={settings.refresh}>
              Refresh
            </button>
          </div>
        </div>
        <div className="card-body">
          {settings.error && !settings.data && (
            <ErrorState error={settings.error} onRetry={settings.refresh} />
          )}
          {!settings.data && settings.loading && <LoadingState label="Loading configuration" />}
          {settings.data && <JsonView value={settings.data} />}
        </div>
      </div>
    </div>
  );
}
