/** Interactive knowledge graph for one session. */

import { api } from "../../api/client";
import { ForceGraph } from "../../components/ForceGraph";
import { ErrorState, LoadingState } from "../../components/States";
import { IconRefresh } from "../../components/icons";
import { useResource } from "../../hooks/useResource";

export function GraphTab({ sessionId }: { sessionId: string }) {
  const graph = useResource((signal) => api.graph(sessionId, signal), `session-graph-${sessionId}`, {
    intervalMs: 5000,
  });

  return (
    <div className="stack">
      <div className="row between">
        <span className="small muted">
          {graph.data
            ? `${graph.data.nodes.length} nodes · ${graph.data.edges.length} edges`
            : "loading graph"}
          {" · "}drag nodes, scroll to zoom, click a node for details
        </span>
        <button type="button" className="btn btn-ghost btn-sm" onClick={graph.refresh}>
          <IconRefresh size={12} /> Refresh
        </button>
      </div>
      {graph.error && <ErrorState error={graph.error} onRetry={graph.refresh} />}
      {!graph.data && graph.loading && <LoadingState label="Loading knowledge graph" />}
      {graph.data && <ForceGraph data={graph.data} />}
    </div>
  );
}
