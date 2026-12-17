/** Agent communication timeline for a session (real message log only). */

import { useMemo, useState } from "react";

import { api } from "../../api/client";
import type { AgentMessage } from "../../api/types";
import { JsonView } from "../../components/JsonView";
import { Pill } from "../../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import {
  IconAlert,
  IconBot,
  IconCheckCircle,
  IconInbox,
  IconShield,
} from "../../components/icons";
import { messageTypeTone } from "../../constants/lifecycle";
import { useResource } from "../../hooks/useResource";
import { formatDateTime } from "../../utils/format";

function typeIcon(type: string) {
  switch (type) {
    case "RESULT":
      return <IconCheckCircle size={15} />;
    case "ERROR":
      return <IconAlert size={15} />;
    case "APPROVAL_REQUEST":
      return <IconShield size={15} />;
    case "REVIEW":
      return <IconBot size={15} />;
    default:
      return <IconInbox size={15} />;
  }
}

function uncertaintyTone(level: string): string {
  return level === "low" ? "green" : level === "high" ? "red" : "amber";
}

export function TimelineTab({ sessionId }: { sessionId: string }) {
  const messages = useResource(
    (signal) => api.messages(sessionId, signal),
    `session-messages-${sessionId}`,
    { intervalMs: 3000 },
  );
  const [sender, setSender] = useState("");
  const [type, setType] = useState("");

  const senders = useMemo(
    () => Array.from(new Set((messages.data ?? []).map((message) => message.sender))).sort(),
    [messages.data],
  );
  const types = useMemo(
    () => Array.from(new Set((messages.data ?? []).map((message) => message.message_type))).sort(),
    [messages.data],
  );
  const filtered = useMemo(() => {
    const list = (messages.data ?? []).filter(
      (message: AgentMessage) =>
        (!sender || message.sender === sender) && (!type || message.message_type === type),
    );
    return [...list].reverse();
  }, [messages.data, sender, type]);

  return (
    <div className="stack">
      <div className="row wrap">
        <select className="select" style={{ width: 170 }} value={sender} onChange={(event) => setSender(event.target.value)}>
          <option value="">All senders</option>
          {senders.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
        <select className="select" style={{ width: 190 }} value={type} onChange={(event) => setType(event.target.value)}>
          <option value="">All message types</option>
          {types.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
        <Pill tone="gray">{filtered.length} messages</Pill>
      </div>

      {messages.error && <ErrorState error={messages.error} onRetry={messages.refresh} />}
      {!messages.data && messages.loading && <LoadingState label="Loading message log" />}
      {messages.data && filtered.length === 0 && (
        <EmptyState
          title="No messages match"
          hint="Agent messages appear here as soon as the orchestrator dispatches lifecycle steps."
        />
      )}

      <div className="timeline">
        {filtered.map((message) => (
          <div key={message.id} className="timeline-item">
            <div className="timeline-icon">{typeIcon(message.message_type)}</div>
            <div className="timeline-content">
              <div className="timeline-head">
                <span className="timeline-route">
                  {message.sender} → {message.recipient}
                </span>
                <Pill tone={messageTypeTone(message.message_type)}>{message.message_type}</Pill>
                <Pill tone={message.status === "COMPLETED" ? "green" : message.status === "FAILED" ? "red" : "gray"}>
                  {message.status}
                </Pill>
                {message.uncertainty && (
                  <Pill tone={uncertaintyTone(message.uncertainty.level)}>
                    {message.uncertainty.level} uncertainty
                  </Pill>
                )}
                <span className="timeline-time">{formatDateTime(message.created_at)}</span>
              </div>
              <div className="timeline-objective">{message.objective}</div>
              {message.uncertainty?.rationale && (
                <div className="tiny faint mt-1">{message.uncertainty.rationale}</div>
              )}
              {message.error && (
                <div className="tiny mt-1" style={{ color: "var(--red)" }}>
                  {String((message.error as { message?: string }).message ?? JSON.stringify(message.error))}
                </div>
              )}
              {message.output_refs.length > 0 && (
                <div className="row wrap mt-2" style={{ gap: 5 }}>
                  {message.output_refs.map((ref) => (
                    <span key={`${ref.kind}-${ref.ref}`} className="cap-chip mono">
                      {ref.kind}:{ref.ref.slice(0, 8)}
                    </span>
                  ))}
                </div>
              )}
              {Object.keys(message.payload).length > 0 && (
                <details className="timeline-payload">
                  <summary className="tiny muted" style={{ cursor: "pointer" }}>
                    Payload · {Object.keys(message.payload).length} keys
                  </summary>
                  <div className="mt-2">
                    <JsonView value={message.payload} />
                  </div>
                </details>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
