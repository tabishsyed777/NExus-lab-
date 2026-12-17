/** Agent roster with live task status from the most recent active session. */

import { Link } from "react-router-dom";
import { useState } from "react";

import { api } from "../api/client";
import { useResource } from "../hooks/useResource";
import { AgentCard, indexTasks } from "../components/AgentCard";
import { JsonView } from "../components/JsonView";
import { Modal } from "../components/Modal";
import { Pill } from "../components/Pill";
import { ErrorState, LoadingState } from "../components/States";
import { IconActivity } from "../components/icons";
import { shortId, titleCase } from "../utils/format";

const ACTIVE_STATUSES = ["running", "paused", "awaiting_approval"];

export function AgentsPage() {
  const sessions = useResource((signal) => api.sessions(undefined, signal), "agents-sessions", {
    intervalMs: 6000,
  });
  const agents = useResource((signal) => api.agents(signal), "agents-roster", {
    intervalMs: 60000,
  });

  const focusSession =
    sessions.data?.find((session) => ACTIVE_STATUSES.includes(session.status)) ??
    sessions.data?.[0] ??
    null;

  const tasks = useResource(
    (signal) => (focusSession ? api.tasks(focusSession.id, signal) : Promise.resolve([])),
    `agents-tasks-${focusSession?.id ?? "none"}`,
    { intervalMs: 4000, enabled: Boolean(focusSession) },
  );
  const { latestByAgent, countsByAgent } = indexTasks(tasks.data);
  const [detailId, setDetailId] = useState<string | null>(null);
  const detail = useResource(
    (signal) => (detailId ? api.agent(detailId, signal) : Promise.resolve(null)),
    `agent-detail-${detailId ?? "none"}`,
    { enabled: Boolean(detailId) },
  );

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Specialized agents</h1>
          <p className="page-subtitle">
            Fifteen agents share one validated wire protocol. Live status is derived from the
            persisted task log - never simulated.
          </p>
        </div>
        <div className="page-actions">
          {focusSession ? (
            <Pill tone="violet" dot>
              live · session {shortId(focusSession.id, 8)}
            </Pill>
          ) : (
            <Pill tone="gray">no sessions yet</Pill>
          )}
        </div>
      </div>

      {focusSession && (
        <div className="banner banner-info">
          <IconActivity size={15} />
          <span>
            Monitoring <Link to={`/sessions/${focusSession.id}`}>{shortId(focusSession.id, 12)}</Link>{" "}
            · status <strong>{titleCase(focusSession.status)}</strong> · state{" "}
            <strong>{titleCase(focusSession.current_state)}</strong>
          </span>
          {tasks.error && <span className="tiny">(task log unavailable)</span>}
        </div>
      )}

      {agents.error && !agents.data && <ErrorState error={agents.error} onRetry={agents.refresh} />}
      {!agents.data && agents.loading && <LoadingState label="Loading agent roster" />}

      <div className="grid grid-3">
        {agents.data?.map((agent) => (
          <AgentCard
            key={agent.agent_id}
            agent={agent}
            latestTask={latestByAgent.get(agent.agent_id)}
            counts={countsByAgent.get(agent.agent_id)}
            onSelect={() => setDetailId(agent.agent_id)}
          />
        ))}
      </div>

      {detailId && (
        <Modal
          title={detail.data?.name ?? detailId}
          onClose={() => setDetailId(null)}
          footer={
            <button type="button" className="btn btn-ghost" onClick={() => setDetailId(null)}>
              Close
            </button>
          }
        >
          {detail.error && <ErrorState error={detail.error} onRetry={detail.refresh} />}
          {!detail.data && detail.loading && <LoadingState label="Loading agent" />}
          {detail.data && (
            <div className="stack">
              <div className="row" style={{ gap: 8 }}>
                <Pill tone="violet">{detail.data.agent_id}</Pill>
                <span className="small muted">{detail.data.role}</span>
              </div>
              <div className="row wrap" style={{ gap: 6 }}>
                {detail.data.capabilities.map((capability) => (
                  <span key={capability} className="cap-chip">
                    {capability}
                  </span>
                ))}
              </div>
              <JsonView value={detail.data} />
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}
