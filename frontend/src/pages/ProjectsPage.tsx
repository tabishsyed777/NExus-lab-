/** Projects: list and create research programs. */

import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { Pill } from "../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { IconArrowRight, IconFlask, IconPlus } from "../components/icons";
import { relativeTime, shortId } from "../utils/format";

const DOMAINS = ["reinforcement_learning", "machine_learning", "statistics", "optimization"];

export function ProjectsPage() {
  const { toast } = useApp();
  const projects = useResource((signal) => api.projects(signal), "projects", { intervalMs: 8000 });
  const [name, setName] = useState("");
  const [objective, setObjective] = useState("");
  const [domain, setDomain] = useState(DOMAINS[0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (!name.trim() || !objective.trim()) {
      setError("Name and objective are required.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.createProject({ name: name.trim(), objective: objective.trim(), domain });
      setName("");
      setObjective("");
      projects.refresh();
      toast("Project created", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Projects</h1>
          <p className="page-subtitle">
            Research programs group sessions around a scientific objective.
          </p>
        </div>
        <div className="page-actions">
          <Link to="/new" className="btn btn-primary">
            <IconPlus size={14} /> New research
          </Link>
        </div>
      </div>

      <div className="split">
        <div className="stack">
          {projects.error && !projects.data && (
            <ErrorState error={projects.error} onRetry={projects.refresh} />
          )}
          {!projects.data && projects.loading && <LoadingState label="Loading projects" />}
          {projects.data && projects.data.length === 0 && (
            <EmptyState
              icon={<IconFlask size={20} />}
              title="No projects yet"
              hint="Create a project to group sessions, or start a session directly from the composer."
              action={
                <Link to="/new" className="btn btn-sm mt-2">
                  Open composer
                </Link>
              }
            />
          )}
          <div className="grid grid-2">
            {projects.data?.map((project) => (
              <Link
                key={project.id}
                to={`/projects/${project.id}`}
                className="card"
                style={{ color: "inherit" }}
              >
                <div className="card-body">
                  <div className="row between">
                    <span className="strong">{project.name}</span>
                    <Pill tone="violet">{project.domain}</Pill>
                  </div>
                  <p
                    className="small muted mt-2"
                    style={{
                      display: "-webkit-box",
                      WebkitLineClamp: 2,
                      WebkitBoxOrient: "vertical",
                      overflow: "hidden",
                    }}
                  >
                    {project.objective}
                  </p>
                  <div className="row between mt-3 tiny faint">
                    <span className="mono">{shortId(project.id, 10)}</span>
                    <span className="row" style={{ gap: 4 }}>
                      {relativeTime(project.created_at)}
                      <IconArrowRight size={11} />
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">New project</span>
          </div>
          <div className="card-body stack">
            <label className="field">
              <span className="label">Name</span>
              <input
                className="input"
                placeholder="e.g. RL robustness study"
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </label>
            <label className="field">
              <span className="label">Objective</span>
              <textarea
                className="textarea"
                placeholder="What should the laboratory investigate?"
                value={objective}
                onChange={(event) => setObjective(event.target.value)}
              />
            </label>
            <label className="field">
              <span className="label">Domain</span>
              <select
                className="select"
                value={domain}
                onChange={(event) => setDomain(event.target.value)}
              >
                {DOMAINS.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>
            {error && <div className="field-error">{error}</div>}
            <button type="button" className="btn btn-primary" onClick={submit} disabled={busy}>
              {busy && <span className="spinner" />} Create project
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
