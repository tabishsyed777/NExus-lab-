/** Project detail: sessions belonging to one research program. */

import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { Pill } from "../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { IconArrowRight, IconFlask, IconZap } from "../components/icons";
import { sessionStatusTone } from "../constants/lifecycle";
import { formatDateTime, relativeTime, shortId, titleCase } from "../utils/format";

export function ProjectDetailPage() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const { toast } = useApp();
  const project = useResource(
    (signal) => api.project(projectId, signal),
    `project-${projectId}`,
    { intervalMs: 10000 },
  );
  const sessions = useResource(
    (signal) => api.sessions(projectId, signal),
    `project-sessions-${projectId}`,
    { intervalMs: 5000 },
  );
  const [budget, setBudget] = useState("5");
  const [timeLimit, setTimeLimit] = useState("3600");
  const [iterations, setIterations] = useState("6");
  const [busy, setBusy] = useState(false);

  const createSession = async () => {
    setBusy(true);
    try {
      const session = await api.createSession(projectId, {
        budget_limit_usd: Number(budget) || undefined,
        time_limit_seconds: Number(timeLimit) || undefined,
        max_iterations: Number(iterations) || undefined,
      });
      toast("Research session created", "success");
      navigate(`/sessions/${session.id}`);
    } catch (error) {
      toast(error instanceof Error ? error.message : "Failed to create session", "error");
    } finally {
      setBusy(false);
    }
  };

  if (project.error && !project.data) {
    return (
      <div className="page">
        <ErrorState error={project.error} onRetry={project.refresh} />
        <Link to="/projects" className="btn btn-ghost">
          Back to projects
        </Link>
      </div>
    );
  }
  if (!project.data) return <LoadingState label="Loading project" />;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <div className="row" style={{ gap: 8 }}>
            <Link to="/projects" className="small muted">
              Projects
            </Link>
            <span className="faint">/</span>
            <span className="small muted mono">{shortId(project.data.id, 10)}</span>
          </div>
          <h1 className="page-title">{project.data.name}</h1>
          <p className="page-subtitle">{project.data.objective}</p>
        </div>
        <div className="page-actions">
          <Pill tone="violet">{project.data.domain}</Pill>
          <Pill tone="gray">{project.data.status}</Pill>
        </div>
      </div>

      <div className="split">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Sessions</span>
            <div className="card-actions">
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => sessions.refresh()}
              >
                Refresh
              </button>
            </div>
          </div>
          <div className="card-body tight">
            {sessions.error && !sessions.data && (
              <ErrorState error={sessions.error} onRetry={sessions.refresh} />
            )}
            {sessions.data && sessions.data.length === 0 && (
              <EmptyState
                icon={<IconFlask size={20} />}
                title="No sessions in this project"
                hint="Create one on the right and the lifecycle will start at the objective stage."
              />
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
                    {sessions.data.map((session) => (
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
              <span className="card-title">New session</span>
            </div>
            <div className="card-body stack">
              <div className="form-grid" style={{ gridTemplateColumns: "1fr" }}>
                <label className="field">
                  <span className="label">
                    Budget <span className="hint">USD</span>
                  </span>
                  <input
                    className="input"
                    type="number"
                    min="0.1"
                    step="0.5"
                    value={budget}
                    onChange={(event) => setBudget(event.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="label">
                    Time limit <span className="hint">seconds</span>
                  </span>
                  <input
                    className="input"
                    type="number"
                    min="30"
                    value={timeLimit}
                    onChange={(event) => setTimeLimit(event.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="label">
                    Max iterations
                  </span>
                  <input
                    className="input"
                    type="number"
                    min="1"
                    value={iterations}
                    onChange={(event) => setIterations(event.target.value)}
                  />
                </label>
              </div>
              <button type="button" className="btn btn-primary" onClick={createSession} disabled={busy}>
                {busy && <span className="spinner" />} Create session
              </button>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Project metadata</span>
            </div>
            <div className="card-body">
              <dl className="detail-list">
                <dt>Project id</dt>
                <dd className="mono">{project.data.id}</dd>
                <dt>Domain</dt>
                <dd>{project.data.domain}</dd>
                <dt>Status</dt>
                <dd>{project.data.status}</dd>
                <dt>Created</dt>
                <dd>{formatDateTime(project.data.created_at)}</dd>
                <dt>Sessions</dt>
                <dd>{sessions.data?.length ?? "…"}</dd>
              </dl>
              <div className="mt-3">
                <Link to={`/new?project=${project.data.id}`} className="btn btn-sm">
                  <IconZap size={12} /> Compose objective
                </Link>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
