/** New research objective composer: project + session + optional immediate run. */

import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { Pill } from "../components/Pill";
import { IconArrowRight, IconFlask, IconZap } from "../components/icons";
import { shortId } from "../utils/format";

const EXAMPLES = [
  "Study the robustness and sample efficiency of reinforcement learning agents under increasing observation noise.",
  "Compare PPO and DQN sample efficiency on grid-navigation tasks as environment complexity grows.",
  "Investigate how reward sparsity interacts with observation noise across algorithm families.",
];

const DOMAINS = ["reinforcement_learning", "machine_learning", "statistics", "optimization"];

export function ComposerPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { toast } = useApp();
  const projects = useResource((signal) => api.projects(signal), "composer-projects", {
    intervalMs: 15000,
  });

  const prefillProject = searchParams.get("project") ?? "";
  const [objective, setObjective] = useState("");
  const [projectMode, setProjectMode] = useState<"existing" | "new">(
    prefillProject ? "existing" : "new",
  );
  const [projectId, setProjectId] = useState(prefillProject);
  const [projectName, setProjectName] = useState("CLI research session");
  const [domain, setDomain] = useState(DOMAINS[0]);
  const [budget, setBudget] = useState("5");
  const [timeLimit, setTimeLimit] = useState("3600");
  const [iterations, setIterations] = useState("6");
  const [smoke, setSmoke] = useState(true);
  const [startNow, setStartNow] = useState(true);
  const [busy, setBusy] = useState<null | "create" | "run">(null);
  const [error, setError] = useState<string | null>(null);

  const selectedProject = useMemo(
    () => projects.data?.find((project) => project.id === projectId),
    [projects.data, projectId],
  );

  const submit = async () => {
    if (!objective.trim()) {
      setError("Describe the research objective first.");
      return;
    }
    if (projectMode === "existing" && !projectId) {
      setError("Select a project or create a new one.");
      return;
    }
    setError(null);
    setBusy("create");
    try {
      let targetProject = projectId;
      if (projectMode === "new") {
        const project = await api.createProject({
          name: projectName.trim() || objective.trim().slice(0, 60),
          objective: objective.trim(),
          domain,
        });
        targetProject = project.id;
      }
      const session = await api.createSession(targetProject, {
        budget_limit_usd: Number(budget) || undefined,
        time_limit_seconds: Number(timeLimit) || undefined,
        max_iterations: Number(iterations) || undefined,
      });
      if (startNow) {
        setBusy("run");
        try {
          await api.runSession(session.id, { smoke });
          toast("Research run started and driven to its current checkpoint", "success");
        } catch (runError) {
          toast(
            runError instanceof Error
              ? `Session created, but the run failed: ${runError.message}`
              : "Session created, but the run failed",
            "error",
          );
        }
      } else {
        toast("Research session created", "success");
      }
      navigate(`/sessions/${session.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create the research session");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">New research</h1>
          <p className="page-subtitle">
            Compose a scientific objective. The laboratory will plan, experiment, analyze,
            replicate and report - pausing at human approval gates.
          </p>
        </div>
      </div>

      <div className="split">
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <span className="card-title">Objective</span>
              <div className="card-actions">
                <Pill tone="violet">step 1</Pill>
              </div>
            </div>
            <div className="card-body stack">
              <label className="field">
                <span className="label">
                  Research objective <span className="hint">free text · required</span>
                </span>
                <textarea
                  className="textarea"
                  style={{ minHeight: 130 }}
                  placeholder="e.g. Study how observation noise affects learned policies compared to baselines at an equal interaction budget."
                  value={objective}
                  onChange={(event) => setObjective(event.target.value)}
                />
              </label>
              <div className="row wrap" style={{ gap: 6 }}>
                <span className="tiny faint">Examples:</span>
                {EXAMPLES.map((example) => (
                  <button
                    key={example}
                    type="button"
                    className="cap-chip"
                    style={{ cursor: "pointer" }}
                    onClick={() => setObjective(example)}
                  >
                    {example.slice(0, 58)}…
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Project</span>
              <div className="card-actions">
                <Pill tone="violet">step 2</Pill>
              </div>
            </div>
            <div className="card-body stack">
              <div className="tabs" style={{ width: "fit-content" }}>
                <button
                  type="button"
                  className={`tab${projectMode === "new" ? " active" : ""}`}
                  onClick={() => setProjectMode("new")}
                >
                  New project
                </button>
                <button
                  type="button"
                  className={`tab${projectMode === "existing" ? " active" : ""}`}
                  onClick={() => setProjectMode("existing")}
                >
                  Existing project
                </button>
              </div>
              {projectMode === "new" ? (
                <div className="form-grid">
                  <label className="field">
                    <span className="label">Project name</span>
                    <input
                      className="input"
                      value={projectName}
                      onChange={(event) => setProjectName(event.target.value)}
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
                </div>
              ) : (
                <label className="field">
                  <span className="label">Select project</span>
                  <select
                    className="select"
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                  >
                    <option value="">Choose a project…</option>
                    {projects.data?.map((project) => (
                      <option key={project.id} value={project.id}>
                        {project.name} · {shortId(project.id, 8)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Run configuration</span>
              <div className="card-actions">
                <Pill tone="violet">step 3</Pill>
              </div>
            </div>
            <div className="card-body stack">
              <div className="form-grid">
                <label className="field">
                  <span className="label">Budget · USD</span>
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
                  <span className="label">Time limit · seconds</span>
                  <input
                    className="input"
                    type="number"
                    min="30"
                    value={timeLimit}
                    onChange={(event) => setTimeLimit(event.target.value)}
                  />
                </label>
                <label className="field">
                  <span className="label">Max iterations</span>
                  <input
                    className="input"
                    type="number"
                    min="1"
                    value={iterations}
                    onChange={(event) => setIterations(event.target.value)}
                  />
                </label>
              </div>
              <label className="checkbox">
                <input type="checkbox" checked={smoke} onChange={(event) => setSmoke(event.target.checked)} />
                Smoke configuration (small grid, 2 seeds, 2 episodes) - fast end-to-end validation
              </label>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={startNow}
                  onChange={(event) => setStartNow(event.target.checked)}
                />
                Start the research run immediately after creating the session
              </label>
            </div>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-header">
              <span className="card-title">Summary</span>
            </div>
            <div className="card-body stack small">
              <div className="row between">
                <span className="muted">Objective</span>
                <span>{objective.trim() ? `${objective.trim().length} chars` : "not set"}</span>
              </div>
              <div className="row between">
                <span className="muted">Project</span>
                <span>
                  {projectMode === "new"
                    ? projectName || "new project"
                    : selectedProject?.name ?? (projectId ? shortId(projectId, 8) : "not selected")}
                </span>
              </div>
              <div className="row between">
                <span className="muted">Budget</span>
                <span className="mono">${budget || "0"}</span>
              </div>
              <div className="row between">
                <span className="muted">Time limit</span>
                <span className="mono">{timeLimit || "0"}s</span>
              </div>
              <div className="row between">
                <span className="muted">Mode</span>
                <span>{smoke ? "smoke" : "full"} · {startNow ? "auto-start" : "manual"}</span>
              </div>
              <hr className="divider" />
              {error && <div className="field-error">{error}</div>}
              <button
                type="button"
                className="btn btn-primary btn-block"
                onClick={submit}
                disabled={busy !== null}
              >
                {busy ? <span className="spinner" /> : <IconZap size={13} />}
                {busy === "run"
                  ? "Running research pipeline…"
                  : busy === "create"
                    ? "Creating session…"
                    : startNow
                      ? "Create & start research"
                      : "Create research session"}
              </button>
              {busy === "run" && (
                <p className="tiny faint">
                  The pipeline executes a real sandboxed experiment synchronously. This can take a
                  while; keep this tab open.
                </p>
              )}
              <p className="tiny faint">
                Runs pause at the human approval gate unless auto-approved from the session view.
              </p>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">What happens next</span>
            </div>
            <div className="card-body stack small muted">
              <span className="row" style={{ gap: 8 }}>
                <IconFlask size={13} /> 17-stage lifecycle from objective to report
              </span>
              <span className="row" style={{ gap: 8 }}>
                <IconArrowRight size={13} /> 15 specialized agents collaborate on the session
              </span>
              <span className="row" style={{ gap: 8 }}>
                <IconZap size={13} /> Experiments run in an isolated sandbox, never on the host
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
