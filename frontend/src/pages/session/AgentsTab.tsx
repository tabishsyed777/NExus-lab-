/** Live status of all 15 agents for one research session. */

import { api } from "../../api/client";
import { AgentCard, indexTasks } from "../../components/AgentCard";
import { ErrorState, LoadingState } from "../../components/States";
import { useResource } from "../../hooks/useResource";

export function AgentsTab({ sessionId }: { sessionId: string }) {
  const agents = useResource((signal) => api.agents(signal), "session-agent-roster", {
    intervalMs: 60000,
  });
  const tasks = useResource((signal) => api.tasks(sessionId, signal), `session-tasks-${sessionId}`, {
    intervalMs: 3000,
  });
  const { latestByAgent, countsByAgent } = indexTasks(tasks.data);

  return (
    <div className="stack">
      {tasks.error && <ErrorState error={tasks.error} title="Task log unavailable" onRetry={tasks.refresh} />}
      {agents.error && !agents.data && <ErrorState error={agents.error} onRetry={agents.refresh} />}
      {!agents.data && agents.loading && <LoadingState label="Loading agent roster" />}
      <div className="grid grid-3">
        {agents.data?.map((agent) => (
          <AgentCard
            key={agent.agent_id}
            agent={agent}
            latestTask={latestByAgent.get(agent.agent_id)}
            counts={countsByAgent.get(agent.agent_id)}
          />
        ))}
      </div>
    </div>
  );
}
