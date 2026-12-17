/** Interactive knowledge graph: deterministic force layout, pan/zoom, drag, filters. */

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from "react";

import type { GraphData, GraphNode } from "../api/types";
import { nodeColor } from "../constants/lifecycle";
import { JsonView } from "./JsonView";
import { EmptyState } from "./States";
import { IconNetwork } from "./icons";

const VB_W = 800;
const VB_H = 560;

interface PositionedNode extends GraphNode {
  x: number;
  y: number;
}

interface Point {
  x: number;
  y: number;
}

type DragState =
  | { type: "pan"; startX: number; startY: number; origin: { x: number; y: number; k: number }; moved: boolean }
  | { type: "node"; id: string; startX: number; startY: number; moved: boolean };

/** Small deterministic force relaxation (repulsion + springs + centering). */
export function layoutGraph(nodes: GraphNode[], edges: Array<{ source: string; target: string }>): PositionedNode[] {
  const positioned: PositionedNode[] = nodes.map((node, index) => {
    const angle = (index / Math.max(1, nodes.length)) * Math.PI * 2;
    const radius = 120 + (index % 4) * 46;
    return {
      ...node,
      x: VB_W / 2 + Math.cos(angle) * radius,
      y: VB_H / 2 + Math.sin(angle) * radius,
    };
  });
  const byId = new Map(positioned.map((node) => [node.id, node]));
  const pairs = edges
    .map((edge) => [byId.get(edge.source), byId.get(edge.target)] as const)
    .filter((pair): pair is readonly [PositionedNode, PositionedNode] => Boolean(pair[0] && pair[1]));

  for (let iteration = 0; iteration < 260; iteration += 1) {
    for (let i = 0; i < positioned.length; i += 1) {
      for (let j = i + 1; j < positioned.length; j += 1) {
        const a = positioned[i];
        const b = positioned[j];
        let dx = a.x - b.x;
        let dy = a.y - b.y;
        const distance = Math.hypot(dx, dy) || 0.01;
        const force = 2600 / (distance * distance);
        dx /= distance;
        dy /= distance;
        a.x += dx * force;
        a.y += dy * force;
        b.x -= dx * force;
        b.y -= dy * force;
      }
    }
    for (const [a, b] of pairs) {
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const distance = Math.hypot(dx, dy) || 0.01;
      const force = (distance - 120) * 0.02;
      const ux = dx / distance;
      const uy = dy / distance;
      a.x += ux * force;
      a.y += uy * force;
      b.x -= ux * force;
      b.y -= uy * force;
    }
    for (const node of positioned) {
      node.x += (VB_W / 2 - node.x) * 0.006;
      node.y += (VB_H / 2 - node.y) * 0.006;
      node.x = Math.max(28, Math.min(VB_W - 28, node.x));
      node.y = Math.max(28, Math.min(VB_H - 28, node.y));
    }
  }
  return positioned;
}

export function ForceGraph({ data }: { data: GraphData }) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const dragRef = useRef<DragState | null>(null);
  const [hiddenTypes, setHiddenTypes] = useState<Set<string>>(new Set());
  const [transform, setTransform] = useState({ x: 0, y: 0, k: 1 });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [overrides, setOverrides] = useState<Map<string, Point>>(new Map());
  const [showEdgeLabels, setShowEdgeLabels] = useState(true);

  const types = useMemo(
    () => Array.from(new Set(data.nodes.map((node) => node.node_type))).sort(),
    [data.nodes],
  );

  const visibleNodes = useMemo(
    () => data.nodes.filter((node) => !hiddenTypes.has(node.node_type)),
    [data.nodes, hiddenTypes],
  );
  const visibleIds = useMemo(() => new Set(visibleNodes.map((node) => node.id)), [visibleNodes]);
  const visibleEdges = useMemo(
    () => data.edges.filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target)),
    [data.edges, visibleIds],
  );

  const layout = useMemo(() => layoutGraph(visibleNodes, visibleEdges), [visibleNodes, visibleEdges]);
  const positions = useMemo(() => {
    const map = new Map<string, Point>();
    for (const node of layout) map.set(node.id, overrides.get(node.id) ?? { x: node.x, y: node.y });
    return map;
  }, [layout, overrides]);

  const selected = data.nodes.find((node) => node.id === selectedId) ?? null;
  const selectedEdges = selected
    ? data.edges.filter((edge) => edge.source === selected.id || edge.target === selected.id)
    : [];
  const neighborIds = new Set(
    selectedEdges.flatMap((edge) => [edge.source, edge.target]).filter((id) => id !== selected?.id),
  );
  const nodeById = useMemo(() => new Map(data.nodes.map((node) => [node.id, node])), [data.nodes]);

  function toSvgPoint(clientX: number, clientY: number): Point {
    const svg = svgRef.current;
    if (!svg) return { x: 0, y: 0 };
    const rect = svg.getBoundingClientRect();
    return {
      x: ((clientX - rect.left) / rect.width) * VB_W,
      y: ((clientY - rect.top) / rect.height) * VB_H,
    };
  }

  function toWorld(point: Point): Point {
    return { x: (point.x - transform.x) / transform.k, y: (point.y - transform.y) / transform.k };
  }

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const point = toSvgPoint(event.clientX, event.clientY);
      setTransform((current) => {
        const factor = event.deltaY < 0 ? 1.12 : 1 / 1.12;
        const k = Math.min(3.2, Math.max(0.35, current.k * factor));
        return {
          k,
          x: point.x - ((point.x - current.x) / current.k) * k,
          y: point.y - ((point.y - current.y) / current.k) * k,
        };
      });
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, []);

  function onBackgroundPointerDown(event: ReactPointerEvent<SVGSVGElement>) {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      type: "pan",
      startX: event.clientX,
      startY: event.clientY,
      origin: transform,
      moved: false,
    };
  }

  function onNodePointerDown(event: ReactPointerEvent<SVGGElement>, nodeId: string) {
    if (event.button !== 0) return;
    event.stopPropagation();
    svgRef.current?.setPointerCapture(event.pointerId);
    dragRef.current = { type: "node", id: nodeId, startX: event.clientX, startY: event.clientY, moved: false };
  }

  function onPointerMove(event: ReactPointerEvent<SVGSVGElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    if (drag.type === "pan") {
      const rect = svgRef.current?.getBoundingClientRect();
      if (!rect) return;
      const dx = ((event.clientX - drag.startX) / rect.width) * VB_W;
      const dy = ((event.clientY - drag.startY) / rect.height) * VB_H;
      if (Math.abs(dx) + Math.abs(dy) > 2) drag.moved = true;
      setTransform({ ...drag.origin, x: drag.origin.x + dx, y: drag.origin.y + dy });
    } else {
      drag.moved = true;
      const world = toWorld(toSvgPoint(event.clientX, event.clientY));
      setOverrides((current) => new Map(current).set(drag.id, world));
    }
  }

  function onPointerUp() {
    const drag = dragRef.current;
    dragRef.current = null;
    if (drag && drag.type === "node" && !drag.moved) setSelectedId(drag.id);
    if (drag && drag.type === "pan" && !drag.moved) setSelectedId(null);
  }

  function toggleType(type: string) {
    setHiddenTypes((current) => {
      const next = new Set(current);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  }

  if (data.nodes.length === 0) {
    return (
      <EmptyState
        icon={<IconNetwork size={20} />}
        title="The knowledge graph is empty"
        hint="Nodes appear as hypotheses, experiments, findings, observations and conclusions are recorded during a research session."
      />
    );
  }

  return (
    <div className="graph-shell">
      <svg
        ref={svgRef}
        className="graph-svg"
        viewBox={`0 0 ${VB_W} ${VB_H}`}
        role="img"
        aria-label="knowledge graph"
        onPointerDown={onBackgroundPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <g transform={`translate(${transform.x} ${transform.y}) scale(${transform.k})`}>
          {visibleEdges.map((edge) => {
            const source = positions.get(edge.source);
            const target = positions.get(edge.target);
            if (!source || !target) return null;
            const highlighted =
              selectedId !== null && (edge.source === selectedId || edge.target === selectedId);
            const midpoint = { x: (source.x + target.x) / 2, y: (source.y + target.y) / 2 };
            return (
              <g key={edge.id}>
                <line
                  className={`graph-edge${highlighted ? " highlighted" : ""}`}
                  x1={source.x}
                  y1={source.y}
                  x2={target.x}
                  y2={target.y}
                />
                {showEdgeLabels && (highlighted || transform.k > 1.4) && (
                  <text className="graph-edge-label" x={midpoint.x} y={midpoint.y - 3} textAnchor="middle">
                    {edge.relation}
                  </text>
                )}
              </g>
            );
          })}
          {visibleNodes.map((node) => {
            const position = positions.get(node.id);
            if (!position) return null;
            const color = nodeColor(node.node_type);
            const isSelected = node.id === selectedId;
            const isNeighbor = neighborIds.has(node.id);
            const radius = isSelected ? 10 : isNeighbor ? 8 : 6.5;
            return (
              <g
                key={node.id}
                className={`graph-node${isSelected ? " selected" : ""}`}
                transform={`translate(${position.x} ${position.y})`}
                onPointerDown={(event) => onNodePointerDown(event, node.id)}
              >
                <circle r={radius} fill={color} opacity={isNeighbor || isSelected ? 1 : 0.82} />
                <text y={radius + 11} textAnchor="middle">
                  {node.label.length > 26 ? `${node.label.slice(0, 25)}…` : node.label}
                </text>
              </g>
            );
          })}
        </g>
      </svg>

      <div className="graph-toolbar">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setTransform({ x: 0, y: 0, k: 1 })}
          title="Reset view"
        >
          Fit
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setShowEdgeLabels((value) => !value)}
          title="Toggle edge labels"
        >
          Labels {showEdgeLabels ? "on" : "off"}
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setTransform((t) => ({ ...t, k: Math.min(3.2, t.k * 1.2) }))}
          title="Zoom in"
        >
          +
        </button>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setTransform((t) => ({ ...t, k: Math.max(0.35, t.k / 1.2) }))}
          title="Zoom out"
        >
          −
        </button>
      </div>

      <div className="graph-legend">
        {types.map((type) => (
          <button
            key={type}
            type="button"
            className="item"
            onClick={() => toggleType(type)}
            style={{
              background: "none",
              border: 0,
              cursor: "pointer",
              color: hiddenTypes.has(type) ? "var(--faint)" : "var(--muted)",
              textDecoration: hiddenTypes.has(type) ? "line-through" : "none",
              padding: 0,
              font: "inherit",
            }}
            title="Toggle node type"
          >
            <span className="swatch" style={{ background: nodeColor(type) }} />
            {type}
          </button>
        ))}
      </div>

      {selected && (
        <div className="graph-panel">
          <div className="row between">
            <span className="strong small" style={{ color: nodeColor(selected.node_type) }}>
              {selected.node_type}
            </span>
            <button
              type="button"
              className="btn btn-ghost btn-sm btn-icon"
              onClick={() => setSelectedId(null)}
              aria-label="Close node panel"
            >
              ×
            </button>
          </div>
          <div className="small mt-2" style={{ color: "var(--text)" }}>
            {selected.label}
          </div>
          <div className="tiny faint mono mt-1">ref: {selected.ref_id || "n/a"}</div>
          <div className="tiny faint mono">id: {selected.id.slice(0, 12)}</div>
          {selectedEdges.length > 0 && (
            <div className="mt-3">
              <div className="nav-section" style={{ margin: "0 0 6px" }}>
                Connections
              </div>
              <div className="stack" style={{ gap: 4 }}>
                {selectedEdges.slice(0, 12).map((edge) => {
                  const otherId = edge.source === selected.id ? edge.target : edge.source;
                  const other = nodeById.get(otherId);
                  return (
                    <div key={edge.id} className="tiny row" style={{ gap: 6 }}>
                      <span className="mono" style={{ color: "var(--cyan-bright)" }}>
                        {edge.relation}
                      </span>
                      <span className="muted truncate">{other?.label ?? otherId.slice(0, 10)}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
          {Object.keys(selected.metadata).length > 0 && (
            <div className="mt-3">
              <div className="nav-section" style={{ margin: "0 0 6px" }}>
                Metadata
              </div>
              <JsonView value={selected.metadata} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
