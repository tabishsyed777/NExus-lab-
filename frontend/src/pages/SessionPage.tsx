/** Research session workspace: lifecycle, agents, evidence and controls. */

import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { Meter } from "../components/Charts";
import { ConfirmDialog } from "../components/Modal";
import { Pill } from "../components/Pill";
import { ErrorState, LoadingState } from "../components/States";
import {
  IconAlert,
  IconInbox,
  IconPause,
  IconPlay,
  IconRefresh,
  IconStop,
} from "../components/icons";
import { isTerminalStatus, sessionStatusTone } from "../constants/lifecycle";
import { formatDateTime, shortId, titleCase } from "../utils/format";
import { AgentsTab } from "./session/AgentsTab";
import { ApprovalsTab } from "./session/ApprovalsTab";
import { ArtifactsTab } from "./session/ArtifactsTab";
import { GraphTab } from "./session/GraphTab";
import { LifecycleTab } from "./session/LifecycleTab";
import { MemoryTab } from "./session/MemoryTab";
import { ResultsTab } from "./session/ResultsTab";
import { TimelineTab } from "./session/TimelineTab";

const TABS = [
  { key: "lifecycle", label: "Lifecycle" },
  { key: "agents", label: "Agents" },
  { key: "timeline", label: "Timeline" },
  { key: "results", label: "Results" },
  { key: "graph", label: "Knowledge graph" },
  { key: "memory", label: "Memory" },
  { key: "artifacts", label: "Artifacts" },
  { key: "approvals", label: "Approvals" },
];

export function SessionPage() {
  const { sessionId = "" } = useParams();
  const { toast } = useApp();
  const [searchParams, setSearchParams] = useSearchParams();
  const tab = searchParams.get("tab") ?? "lifecycle";
  const session = useResource((signal) => api.session(sessionId, signal), `session-${sessionId}`, {
    intervalMs: 3000,
  });
  const [busy, setBusy] = useState<null | "run" | "pause" | "cancel">(null);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [smoke, setSmoke] = useState(true);
  const [stepLimit, setStepLimit] = useState("");

  const data = session.data;
  const terminal = data ? isTerminalStatus(data.status) : false;

  const run = async () => {
    if (!data) return;
    setBusy("run");
    try {
      const body = { smoke, max_steps: stepLimit ? Number(stepLimit) : null };
      const report =
        data.status === "paused" || data.status === "awaiting_approval" || data.status === "budget_exceeded"
          ? await api.resumeSession(sessionId, body)
          : await api.runSession(sessionId, body);
      toast(
        report.error
          ? `Run stopped: ${report.error}`
          : `Run finished at ${titleCase(report.current_state)} (${report.status})`,
        report.error ? "error" : "success",
      );
      session.refresh();
    } catch (error) {
      toast(error instanceof Error ? error.message : "Run failed", "error");
    } finally {
      setBusy(null);
    }
  };

  const pause = async () => {
    setBusy("pause");
    try {
      await api.pauseSession(sessionId);
      toast("Session paused", "info");
      session.refresh();
    } catch (error) {
      toast(error instanceof Error ? error.message : "Pause failed", "error");
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    setBusy("cancel");
    try {
      await api.cancelSession(sessionId);
      toast("Session cancelled", "info");
      setConfirmCancel(false);
      session.refresh();
    } catch (error) {
      toast(error instanceof Error ? error.message : "Cancel failed", "error");
    } finally {
      setBusy(null);
    }
  };

  if (session.error && !data) {
    return (
      <div className="page">
        <ErrorState error={session.error} onRetry={session.refresh} />
        <Link to="/" className="btn btn-ghost">
          Back to overview
        </Link>
      </div>
    );
  }
  if (!data) return <LoadingState label="Loading research session" />;

  return (
    <div className="page">
      <div className="session-header">
        <div className="session-title">
          <Link to={`/projects/${data.project_id}`} className="small muted">
            project {shortId(data.project_id, 8)}
          </Link>
          <span className="faint">/</span>
          <span className="session-id">{data.id}</span>
          <Pill tone={sessionStatusTone(data.status)} dot>
            {titleCase(data.status)}
          </Pill>
          <Pill tone="violet">{titleCase(data.current_state)}</Pill>
          <button
            type="button"
            className="btn btn-ghost btn-icon btn-sm right"
            onClick={session.refresh}
            title="Refresh session"
            aria-label="Refresh session"
          >
            <IconRefresh size={14} />
          </button>
        </div>

        {data.error && (
          <div className="banner banner-danger">
            <IconAlert size={15} />
            <span>{String((data.error as { reason?: string }).reason ?? JSON.stringify(data.error))}</span>
          </div>
        )}
        {data.status === "awaiting_approval" && (
          <div className="banner banner-warn">
            <IconInbox size={15} />
            <span>The pipeline is waiting for a human approval decision.</span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setSearchParams({ tab: "approvals" })}
            >
              Review approval
            </button>
          </div>
        )}

        <div className="session-controls">
          {!terminal && (
            <button type="button" className="btn btn-primary" onClick={run} disabled={busy !== null}>
              {busy === "run" ? <span className="spinner" /> : <IconPlay size={13} />}
              {data.status === "paused"
                ? "Resume"
                : data.status === "awaiting_approval"
                  ? "Continue after approval"
                  : data.status === "budget_exceeded"
                    ? "Retry after budget change"
                    : "Run research"}
            </button>
          )}
          {!terminal && data.status === "running" && (
            <button type="button" className="btn" onClick={pause} disabled={busy !== null}>
              {busy === "pause" ? <span className="spinner" /> : <IconPause size={13} />} Pause
            </button>
          )}
          {!terminal && (
            <button
              type="button"
              className="btn btn-danger"
              onClick={() => setConfirmCancel(true)}
              disabled={busy !== null}
            >
              <IconStop size={13} /> Cancel session
            </button>
          )}
          {!terminal && (
            <span className="row small muted" style={{ gap: 12, marginLeft: "auto" }}>
              <label className="checkbox">
                <input type="checkbox" checked={smoke} onChange={(event) => setSmoke(event.target.checked)} />
                smoke
              </label>
              <label className="row" style={{ gap: 6 }}>
                max steps
                <input
                  className="input"
                  style={{ width: 76, height: 28, padding: "2px 8px" }}
                  type="number"
                  min="1"
                  placeholder="all"
                  value={stepLimit}
                  onChange={(event) => setStepLimit(event.target.value)}
                />
              </label>
            </span>
          )}
          {terminal && <span className="small muted">Session is {data.status}.</span>}
        </div>

        <div className="session-meters">
          <Meter
            label="Budget"
            value={data.budget_used_usd}
            max={data.budget_limit_usd}
            valueLabel={`$${data.budget_used_usd.toFixed(2)} / $${data.budget_limit_usd.toFixed(2)}`}
          />
          <div className="row tiny faint" style={{ gap: 16, flexWrap: "wrap" }}>
            <span>iteration {data.iteration} / {data.max_iterations}</span>
            <span>time limit {data.time_limit_seconds}s</span>
            <span>model mode: {data.model_mode}</span>
            <span>created {formatDateTime(data.created_at)}</span>
            {data.finished_at && <span>finished {formatDateTime(data.finished_at)}</span>}
          </div>
        </div>
      </div>

      <div className="tabs" role="tablist">
        {TABS.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            className={`tab${tab === item.key ? " active" : ""}`}
            onClick={() => setSearchParams({ tab: item.key })}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="tab-panel" role="tabpanel">
        {tab === "lifecycle" && <LifecycleTab session={data} />}
        {tab === "agents" && <AgentsTab sessionId={data.id} />}
        {tab === "timeline" && <TimelineTab sessionId={data.id} />}
        {tab === "results" && <ResultsTab sessionId={data.id} />}
        {tab === "graph" && <GraphTab sessionId={data.id} />}
        {tab === "memory" && <MemoryTab sessionId={data.id} />}
        {tab === "artifacts" && <ArtifactsTab sessionId={data.id} />}
        {tab === "approvals" && <ApprovalsTab sessionId={data.id} session={data} />}
      </div>

      {confirmCancel && (
        <ConfirmDialog
          title="Cancel this research session?"
          message="The session becomes terminal and cannot be resumed. Artifacts and memory records produced so far are preserved."
          confirmLabel="Cancel session"
          busy={busy === "cancel"}
          onConfirm={cancel}
          onCancel={() => setConfirmCancel(false)}
        />
      )}
    </div>
  );
}
