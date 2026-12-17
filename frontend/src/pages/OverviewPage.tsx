/** Research overview dashboard. */

import { Link } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { Pill } from "../components/Pill";
import { ErrorState, LoadingState } from "../components/States";
import {
  IconActivity,
  IconArrowRight,
  IconBot,
  IconDatabase,
  IconFile,
  IconFlask,
  IconInbox,
  IconLayers,
  IconPlus,
  IconShield,
  IconZap,
} from "../components/icons";
import { sessionStatusTone } from "../constants/lifecycle";
import { relativeTime, shortId, titleCase } from "../utils/format";

function StatCard({
  label,
  value,
  foot,
  icon,
}: {
  label: string;
  value: number | string;
  foot: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="stat-card">
      <div className="stat-label">
        {icon} {label}
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-foot">{foot}</div>
    </div>
  );
}

export function OverviewPage() {
  const { health, connected, controls } = useApp();
  const stats = useResource((signal) => api.stats(signal), "overview-stats", { intervalMs: 5000 });
  const sessions = useResource((signal) => api.sessions(undefined, signal), "overview-sessions", {
    intervalMs: 5000,
  });
  const approvals = useResource((signal) => api.approvals("pending", undefined, signal), "overview-approvals", {
    intervalMs: 5000,
  });
  const models = useResource((signal) => api.models(signal), "overview-models", { intervalMs: 15000 });

  const counters = stats.data;

  return (
    <div className="page">
      <div className="hero">
        <div className="row between wrap">
          <div>
            <h1 className="hero-title">Research overview</h1>
            <p className="hero-sub">
              An autonomous multi-agent laboratory: objectives become pre-registered experiments,
              executed in a sandbox, analyzed statistically, replicated and reported with
              evidence-linked claims.
            </p>
          </div>
          <Link to="/new" className="btn btn-primary">
            <IconPlus size={14} /> New research
          </Link>
        </div>
        <div className="hero-meta">
          <Pill tone={connected ? "green" : "red"} dot>
            {connected ? "API connected" : "API offline"}
          </Pill>
          <Pill tone={controls?.emergency_stop ? "red" : "gray"} dot={!!controls?.emergency_stop}>
            {controls?.emergency_stop ? "Emergency stop engaged" : "Safety controls nominal"}
          </Pill>
          <Pill tone="cyan">{health?.environment ?? "environment unknown"}</Pill>
          <Pill tone="violet">{models.data?.mode ?? "..."} model mode</Pill>
          <Pill tone="gray">v{health?.version ?? "0.1.0"}</Pill>
        </div>
      </div>

      {stats.error && !counters && <ErrorState error={stats.error} onRetry={stats.refresh} />}
      {!counters && stats.loading && <LoadingState label="Loading laboratory metrics" />}

      {counters && (
        <div className="grid grid-4">
          <StatCard
            label="Research sessions"
            value={counters.sessions}
            foot="lifecycle-managed runs"
            icon={<IconFlask size={12} />}
          />
          <StatCard
            label="Projects"
            value={counters.projects}
            foot="research programs"
            icon={<IconLayers size={12} />}
          />
          <StatCard
            label="Experiment runs"
            value={counters.experiment_runs}
            foot={`${counters.experiment_specs} registered specs`}
            icon={<IconActivity size={12} />}
          />
          <StatCard
            label="Findings"
            value={counters.findings}
            foot="claims with evidence links"
            icon={<IconBot size={12} />}
          />
          <StatCard
            label="Artifacts"
            value={counters.artifacts}
            foot="content-addressed evidence"
            icon={<IconFile size={12} />}
          />
          <StatCard
            label="Pending approvals"
            value={counters.pending_approvals}
            foot="human gates awaiting review"
            icon={<IconInbox size={12} />}
          />
        </div>
      )}

      <div className="split">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Recent sessions</span>
            <div className="card-actions">
              <Link to="/projects" className="btn btn-ghost btn-sm">
                All projects <IconArrowRight size={12} />
              </Link>
            </div>
          </div>
          <div className="card-body tight">
            {sessions.error && !sessions.data && (
              <ErrorState error={sessions.error} onRetry={sessions.refresh} />
            )}
            {sessions.data && sessions.data.length === 0 && (
              <div className="empty-state">
                <span className="empty-title">No research sessions yet</span>
                <span className="empty-hint">
                  Compose an objective to start the first autonomous research loop.
                </span>
                <Link to="/new" className="btn btn-primary btn-sm mt-2">
                  <IconZap size={12} /> Start research
                </Link>
              </div>
            )}
            {sessions.data && sessions.data.length > 0 && (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Session</th>
                      <th>Status</th>
                      <th>State</th>
                      <th>Created</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {sessions.data.slice(0, 7).map((session) => (
                      <tr key={session.id}>
                        <td className="mono">{shortId(session.id, 10)}</td>
                        <td>
                          <Pill tone={sessionStatusTone(session.status)} dot>
                            {titleCase(session.status)}
                          </Pill>
                        </td>
                        <td className="muted">{titleCase(session.current_state)}</td>
                        <td className="muted nowrap">{relativeTime(session.created_at)}</td>
                        <td className="num">
                          <Link to={`/sessions/${session.id}`} className="btn btn-ghost btn-sm">
                            Open <IconArrowRight size={12} />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-header">
              <span className="card-title">Approval queue</span>
              <div className="card-actions">
                <Link to="/approvals" className="btn btn-ghost btn-sm">
                  Open
                </Link>
              </div>
            </div>
            <div className="card-body">
              {approvals.error && !approvals.data && (
                <ErrorState error={approvals.error} onRetry={approvals.refresh} />
              )}
              {approvals.data && approvals.data.length === 0 && (
                <div className="small muted">Nothing awaiting human review.</div>
              )}
              {approvals.data && approvals.data.length > 0 && (
                <div className="stack">
                  {approvals.data.slice(0, 4).map((approval) => (
                    <Link
                      key={approval.id}
                      to="/approvals"
                      className="row between"
                      style={{ color: "inherit" }}
                    >
                      <span className="stack" style={{ gap: 2 }}>
                        <span className="small strong">{approval.title}</span>
                        <span className="tiny faint">
                          {approval.kind} · {relativeTime(approval.created_at)}
                        </span>
                      </span>
                      <Pill tone="amber" dot>
                        pending
                      </Pill>
                    </Link>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">System</span>
            </div>
            <div className="card-body">
              <dl className="detail-list">
                <dt>API</dt>
                <dd>{connected ? "connected" : "offline"}</dd>
                <dt>Environment</dt>
                <dd>{health?.environment ?? "unknown"}</dd>
                <dt>Model mode</dt>
                <dd>{models.data?.mode ?? "unknown"}</dd>
                <dt>Providers</dt>
                <dd className="mono">{models.data?.providers.join(", ") ?? "..."}</dd>
                <dt>Tokens used</dt>
                <dd className="mono">{models.data?.tokens_used.toLocaleString() ?? "0"}</dd>
                <dt>Agents</dt>
                <dd>
                  <Link to="/agents">15 specialized agents</Link>
                </dd>
                <dt>Knowledge graph</dt>
                <dd>
                  <span className="row" style={{ gap: 6 }}>
                    <IconDatabase size={12} /> <span>SQLite / PostgreSQL</span>
                  </span>
                </dd>
                <dt>Safety</dt>
                <dd>
                  <span className="row" style={{ gap: 6 }}>
                    <IconShield size={12} />
                    {controls?.emergency_stop ? "emergency stop engaged" : "controls nominal"}
                  </span>
                </dd>
              </dl>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
