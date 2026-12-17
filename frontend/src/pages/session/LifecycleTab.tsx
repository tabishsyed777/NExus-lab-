/** Interactive 17-stage research lifecycle visualization. */

import type { SessionDetail } from "../../api/types";
import { Pill } from "../../components/Pill";
import { IconCheck, IconX } from "../../components/icons";
import { STAGES } from "../../constants/lifecycle";
import { formatDateTime, titleCase } from "../../utils/format";

type StageStatus = "done" | "active" | "paused" | "failed" | "pending";

function stageStatus(session: SessionDetail, index: number, currentIndex: number): StageStatus {
  if (session.status === "completed") return "done";
  if (index < currentIndex) return "done";
  if (index > currentIndex) return "pending";
  if (session.status === "failed") return "failed";
  if (["paused", "awaiting_approval", "budget_exceeded"].includes(session.status)) return "paused";
  return "active";
}

const STATUS_TONE: Record<StageStatus, string> = {
  done: "green",
  active: "violet",
  paused: "amber",
  failed: "red",
  pending: "gray",
};

export function LifecycleTab({ session }: { session: SessionDetail }) {
  const currentIndex = Math.max(
    0,
    STAGES.findIndex((stage) => stage.state === session.current_state),
  );
  const doneCount =
    session.status === "completed"
      ? STAGES.length
      : STAGES.filter((_, index) => index < currentIndex).length;

  return (
    <div className="split">
      <div className="card">
        <div className="card-header">
          <span className="card-title">Research lifecycle</span>
          <span className="card-subtitle">
            {doneCount} / {STAGES.length} stages
          </span>
          <div className="card-actions">
            <Pill tone={STATUS_TONE[stageStatus(session, currentIndex, currentIndex)]} dot>
              {titleCase(session.status)}
            </Pill>
          </div>
        </div>
        <div className="card-body">
          <div className="stepper">
            {STAGES.map((stage, index) => {
              const status = stageStatus(session, index, currentIndex);
              return (
                <div key={stage.state} className={`step ${status}`}>
                  <div className="step-node">
                    {status === "done" ? (
                      <IconCheck size={14} />
                    ) : status === "failed" ? (
                      <IconX size={13} />
                    ) : (
                      index + 1
                    )}
                  </div>
                  <div className="step-body">
                    <div className="step-title">
                      {stage.label}
                      {status === "active" && (
                        <Pill tone="violet" dot>
                          in progress
                        </Pill>
                      )}
                      {status === "paused" && (
                        <Pill tone="amber" dot>
                          {session.status === "awaiting_approval" ? "awaiting approval" : session.status}
                        </Pill>
                      )}
                      {status === "failed" && (
                        <Pill tone="red" dot>
                          failed
                        </Pill>
                      )}
                    </div>
                    <div className="step-desc">{stage.description}</div>
                    <div className="step-meta">
                      <span className="cap-chip mono">{stage.state}</span>
                      {stage.agent !== "-" && (
                        <span className="cap-chip">agent · {stage.agent}</span>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <div className="stack">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Checkpoint</span>
          </div>
          <div className="card-body">
            {session.checkpoint_keys.length === 0 ? (
              <div className="small muted">
                No checkpoint yet - the research state is persisted after every completed stage.
              </div>
            ) : (
              <div className="row wrap" style={{ gap: 6 }}>
                {session.checkpoint_keys.map((key) => (
                  <span key={key} className="cap-chip mono">
                    {key}
                  </span>
                ))}
              </div>
            )}
            <p className="tiny faint mt-3" style={{ marginBottom: 0 }}>
              A checkpoint is a JSON snapshot of the shared research state; a paused session
              resumes exactly from it.
            </p>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Session</span>
          </div>
          <div className="card-body">
            <dl className="detail-list">
              <dt>Session</dt>
              <dd className="mono">{session.id}</dd>
              <dt>Project</dt>
              <dd className="mono">{session.project_id}</dd>
              <dt>Status</dt>
              <dd>{session.status}</dd>
              <dt>Current state</dt>
              <dd>{session.current_state}</dd>
              <dt>Started</dt>
              <dd>{formatDateTime(session.started_at)}</dd>
              <dt>Finished</dt>
              <dd>{formatDateTime(session.finished_at)}</dd>
              <dt>Budget</dt>
              <dd className="mono">
                ${session.budget_used_usd.toFixed(2)} / ${session.budget_limit_usd.toFixed(2)}
              </dd>
              <dt>Model mode</dt>
              <dd>{session.model_mode}</dd>
            </dl>
          </div>
        </div>
      </div>
    </div>
  );
}
