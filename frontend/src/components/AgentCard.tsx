/** Agent card with live task status (shared by the roster and session views). */

import type { AgentInfo, AgentTask } from "../api/types";
import { taskStatusTone } from "../constants/lifecycle";
import { formatDuration, relativeTime } from "../utils/format";
import { Pill } from "./Pill";
import { IconBot, IconClock } from "./icons";

export function AgentCard({
  agent,
  latestTask,
  counts,
  onSelect,
}: {
  agent: AgentInfo;
  latestTask?: AgentTask;
  counts?: { total: number; failed: number };
  onSelect?: () => void;
}) {
  const status = latestTask?.status ?? "idle";
  return (
    <div
      className={`agent-card${status === "running" ? " active" : ""}`}
      onClick={onSelect}
      onKeyDown={
        onSelect
          ? (event) => {
              if (event.key === "Enter" || event.key === " ") onSelect();
            }
          : undefined
      }
      role={onSelect ? "button" : undefined}
      tabIndex={onSelect ? 0 : undefined}
      style={onSelect ? { cursor: "pointer" } : undefined}
    >
      <div className="agent-head">
        <span className="agent-avatar">{agent.agent_id.slice(0, 3)}</span>
        <span style={{ minWidth: 0 }}>
          <div className="agent-name">{agent.name}</div>
          <div className="agent-role">
            {agent.agent_id} · {agent.capabilities.length} capabilities
          </div>
        </span>
        <span className="right">
          <Pill tone={taskStatusTone(status)} dot>
            {status}
          </Pill>
        </span>
      </div>
      <p className="tiny muted" style={{ margin: 0 }}>
        {agent.role}
      </p>
      <div className="agent-caps">
        {agent.capabilities.map((capability) => (
          <span key={capability} className="cap-chip">
            {capability}
          </span>
        ))}
      </div>
      <div className="row between tiny faint">
        <span className="row" style={{ gap: 5 }}>
          <IconBot size={11} />
          {counts
            ? `${counts.total} task(s)${counts.failed ? ` · ${counts.failed} failed` : ""}`
            : "no tasks yet"}
        </span>
        <span className="row" style={{ gap: 5 }}>
          <IconClock size={11} />
          {latestTask
            ? `${relativeTime(latestTask.finished_at ?? latestTask.started_at)} · ${formatDuration(latestTask.duration_s)}`
            : "idle"}
        </span>
      </div>
    </div>
  );
}

export function indexTasks(tasks: AgentTask[] | null | undefined) {
  const latestByAgent = new Map<string, AgentTask>();
  const countsByAgent = new Map<string, { total: number; failed: number }>();
  for (const task of tasks ?? []) {
    const existing = latestByAgent.get(task.agent_id);
    if (!existing || (task.started_at ?? "") > (existing.started_at ?? "")) {
      latestByAgent.set(task.agent_id, task);
    }
    const entry = countsByAgent.get(task.agent_id) ?? { total: 0, failed: 0 };
    entry.total += 1;
    if (task.status === "failed") entry.failed += 1;
    countsByAgent.set(task.agent_id, entry);
  }
  return { latestByAgent, countsByAgent };
}
