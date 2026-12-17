/** Emergency stop and global safety controls. */

import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { ConfirmDialog } from "../components/Modal";
import { Meter } from "../components/Charts";
import { Pill } from "../components/Pill";
import { ErrorState, LoadingState } from "../components/States";
import {
  IconAlert,
  IconCheckCircle,
  IconShield,
  IconStop,
} from "../components/icons";
import { sessionStatusTone } from "../constants/lifecycle";
import { shortId, titleCase } from "../utils/format";

const POLICIES = [
  "Objectives are screened before any agent runs; high-risk intents are blocked or escalated to a human.",
  "Generated code is statically validated and executed only inside the sandbox.",
  "Experiments require human approval when the approval gate is enabled.",
  "Per-session budgets and wall-clock limits are enforced by the orchestrator.",
  "Unverified statements can never be promoted to confirmed knowledge.",
  "Claims stay INFERRED / UNVERIFIED until an independent replication succeeds.",
];

export function SafetyPage() {
  const { controls, emergencyStop, health, connected, refreshControls } = useApp();
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const sessions = useResource((signal) => api.sessions(undefined, signal), "safety-sessions", {
    intervalMs: 6000,
  });
  const approvals = useResource(
    (signal) => api.approvals("pending", undefined, signal),
    "safety-approvals",
    { intervalMs: 6000 },
  );
  const engaged = controls?.emergency_stop ?? false;

  const toggle = async () => {
    setBusy(true);
    await emergencyStop(!engaged, engaged ? "cleared from workspace" : "engaged from workspace");
    setBusy(false);
    setConfirming(false);
    refreshControls();
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Safety &amp; controls</h1>
          <p className="page-subtitle">
            Global kill switch, live budgets and the enforced safety posture of the laboratory.
          </p>
        </div>
        <div className="page-actions">
          <Pill tone={connected ? "green" : "red"} dot>
            {connected ? "API connected" : "API offline"}
          </Pill>
        </div>
      </div>

      <div className={`banner ${engaged ? "banner-danger" : "banner-info"}`} role="status">
        {engaged ? <IconAlert size={15} /> : <IconShield size={15} />}
        <span>
          {engaged
            ? "Emergency stop is engaged. The orchestrator halts before every step until it is cleared."
            : "Emergency stop is clear. Press the switch to halt all research execution immediately."}
        </span>
      </div>

      <div className="split">
        <div className="stack">
          <div className="card">
            <div className="card-header">
              <span className="card-title">Emergency stop</span>
              <div className="card-actions">
                <Pill tone={engaged ? "red" : "green"} dot>
                  {engaged ? "engaged" : "clear"}
                </Pill>
              </div>
            </div>
            <div className="card-body stack">
              <div className="row between wrap" style={{ gap: 16 }}>
                <div>
                  <div className="strong">
                    {engaged ? "Research execution is halted" : "Research execution is allowed"}
                  </div>
                  <div className="small muted mt-1">
                    The flag is stored in the database and checked by the orchestrator before
                    every lifecycle step - it also stops queued API runs.
                  </div>
                </div>
                <button
                  type="button"
                  className={engaged ? "btn" : "btn btn-danger"}
                  onClick={() => setConfirming(true)}
                  disabled={busy}
                >
                  {engaged ? <IconCheckCircle size={14} /> : <IconStop size={14} />}
                  {engaged ? "Clear emergency stop" : "Engage emergency stop"}
                </button>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Session budgets</span>
              <div className="card-actions">
                <Pill tone="gray">{sessions.data?.length ?? 0} sessions</Pill>
              </div>
            </div>
            <div className="card-body stack">
              {sessions.error && !sessions.data && (
                <ErrorState error={sessions.error} onRetry={sessions.refresh} />
              )}
              {!sessions.data && sessions.loading && <LoadingState label="Loading sessions" />}
              {sessions.data && sessions.data.length === 0 && (
                <div className="small muted">No sessions yet.</div>
              )}
              {sessions.data?.slice(0, 8).map((session) => (
                <div key={session.id} className="stack" style={{ gap: 6 }}>
                  <div className="row between">
                    <Link to={`/sessions/${session.id}`} className="mono small">
                      {shortId(session.id, 12)}
                    </Link>
                    <Pill tone={sessionStatusTone(session.status)}>{titleCase(session.status)}</Pill>
                  </div>
                  <Meter
                    label="Budget"
                    value={session.budget_used_usd}
                    max={session.budget_limit_usd}
                    valueLabel={`$${session.budget_used_usd.toFixed(2)} / $${session.budget_limit_usd.toFixed(2)}`}
                  />
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <div className="card-header">
              <span className="card-title">System posture</span>
            </div>
            <div className="card-body">
              <dl className="detail-list">
                <dt>API health</dt>
                <dd>{health?.status ?? "unknown"}</dd>
                <dt>Environment</dt>
                <dd>{health?.environment ?? "unknown"}</dd>
                <dt>Pending approvals</dt>
                <dd>{approvals.data?.length ?? "…"}</dd>
                <dt>Emergency stop</dt>
                <dd>{engaged ? "engaged" : "clear"}</dd>
              </dl>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Enforced policies</span>
            </div>
            <div className="card-body">
              <ul className="stack small muted" style={{ margin: 0, paddingLeft: 18 }}>
                {POLICIES.map((policy) => (
                  <li key={policy}>{policy}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      </div>

      {confirming && (
        <ConfirmDialog
          title={engaged ? "Clear the emergency stop?" : "Engage the emergency stop?"}
          message={
            engaged
              ? "Research execution will be allowed again. Queued sessions resume only when an operator resumes them."
              : "All research execution halts immediately. This is recorded in the database flag and shown across the workspace."
          }
          confirmLabel={engaged ? "Clear stop" : "Engage stop"}
          danger={!engaged}
          busy={busy}
          onConfirm={toggle}
          onCancel={() => setConfirming(false)}
        />
      )}
    </div>
  );
}
