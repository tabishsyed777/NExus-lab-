/** Human approval center. */

import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { Approval } from "../api/types";
import { useApp } from "../context/AppContext";
import { useResource } from "../hooks/useResource";
import { JsonView } from "../components/JsonView";
import { Modal } from "../components/Modal";
import { Pill } from "../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../components/States";
import { IconCheck, IconInbox, IconX } from "../components/icons";
import { approvalStatusTone } from "../constants/lifecycle";
import { formatDateTime, relativeTime, shortId } from "../utils/format";

const FILTERS = [
  { key: "pending", label: "Pending" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
  { key: "", label: "All" },
];

export function ApprovalsPage() {
  const { toast } = useApp();
  const [filter, setFilter] = useState("pending");
  const approvals = useResource(
    (signal) => api.approvals(filter || undefined, undefined, signal),
    `approvals-${filter}`,
    { intervalMs: 5000 },
  );
  const [decision, setDecision] = useState<{ approval: Approval; approve: boolean } | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const decide = async () => {
    if (!decision) return;
    setBusy(true);
    try {
      await api.decideApproval(decision.approval.id, {
        approve: decision.approve,
        decided_by: "human:workspace",
        note,
      });
      toast(`Approval ${decision.approve ? "granted" : "rejected"}`, decision.approve ? "success" : "info");
      setDecision(null);
      setNote("");
      approvals.refresh();
    } catch (error) {
      toast(error instanceof Error ? error.message : "Failed to decide approval", "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Approval center</h1>
          <p className="page-subtitle">
            Human gates for experiments, publications, integrations, policies and budgets.
          </p>
        </div>
        <div className="page-actions">
          <div className="tabs">
            {FILTERS.map((item) => (
              <button
                key={item.key || "all"}
                type="button"
                className={`tab${filter === item.key ? " active" : ""}`}
                onClick={() => setFilter(item.key)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {approvals.error && !approvals.data && (
        <ErrorState error={approvals.error} onRetry={approvals.refresh} />
      )}
      {!approvals.data && approvals.loading && <LoadingState label="Loading approval queue" />}
      {approvals.data && approvals.data.length === 0 && (
        <EmptyState
          icon={<IconInbox size={20} />}
          title={filter === "pending" ? "No pending approvals" : "No approval requests"}
          hint="Requests are created by the orchestrator when a session reaches a human gate."
        />
      )}

      <div className="stack">
        {approvals.data?.map((approval) => (
          <div key={approval.id} className="card">
            <div className="card-header">
              <Pill tone={approvalStatusTone(approval.status)} dot>
                {approval.status}
              </Pill>
              <span className="card-title">{approval.title}</span>
              <div className="card-actions">
                {approval.session_id && (
                  <Link to={`/sessions/${approval.session_id}`} className="btn btn-ghost btn-sm">
                    Session {shortId(approval.session_id, 8)}
                  </Link>
                )}
              </div>
            </div>
            <div className="card-body stack">
              <div className="row wrap tiny muted" style={{ gap: 14 }}>
                <span>kind: <strong>{approval.kind}</strong></span>
                <span>requested by: {approval.requested_by}</span>
                <span>created: {relativeTime(approval.created_at)}</span>
                {approval.decided_by && <span>decided by: {approval.decided_by}</span>}
                {approval.decided_at && <span>decided: {formatDateTime(approval.decided_at)}</span>}
              </div>
              {approval.decision_note && (
                <div className="small muted">note: {approval.decision_note}</div>
              )}
              {Object.keys(approval.payload).length > 0 && (
                <details>
                  <summary className="small muted" style={{ cursor: "pointer" }}>
                    Request payload
                  </summary>
                  <div className="mt-2">
                    <JsonView value={approval.payload} />
                  </div>
                </details>
              )}
              {approval.status === "pending" && (
                <div className="row">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => setDecision({ approval, approve: true })}
                  >
                    <IconCheck size={12} /> Approve
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => setDecision({ approval, approve: false })}
                  >
                    <IconX size={12} /> Reject
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {decision && (
        <Modal
          title={decision.approve ? "Approve request" : "Reject request"}
          onClose={() => setDecision(null)}
          footer={
            <>
              <button type="button" className="btn btn-ghost" onClick={() => setDecision(null)}>
                Cancel
              </button>
              <button
                type="button"
                className={decision.approve ? "btn btn-primary" : "btn btn-danger"}
                onClick={decide}
                disabled={busy}
              >
                {busy && <span className="spinner" />}
                {decision.approve ? "Approve" : "Reject"}
              </button>
            </>
          }
        >
          <div className="stack">
            <div className="small">{decision.approval.title}</div>
            <div className="tiny faint mono">{decision.approval.id}</div>
            <label className="field">
              <span className="label">Decision note</span>
              <textarea
                className="textarea"
                placeholder="Optional rationale recorded in the audit trail"
                value={note}
                onChange={(event) => setNote(event.target.value)}
              />
            </label>
          </div>
        </Modal>
      )}
    </div>
  );
}
