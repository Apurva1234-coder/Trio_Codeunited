"use client";

import { useMemo, useState } from "react";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import type { ProjectGraph } from "@/lib/api";

const statusColor: Record<string, string> = {
  confirmed: "#e6f2e9",
  unclear: "#fff3d8",
  missing: "#fbe7e5",
  blocked: "#f7dfdd",
  proposed: "#e9e8f5",
  ready_to_develop: "#e6f2e9",
  awaiting_clarification: "#fff3d8",
  awaiting_developer_review: "#e9e8f5",
  unassessed: "#f1f2f3",
  rejected: "#ececee",
};

export default function ArchitectureGraph({ graph, onReview }: { graph: ProjectGraph; onReview: (id: string, status: "approved" | "rejected") => Promise<void> }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const nodes = useMemo<Node[]>(() => {
    const lanes = ["requirement", "capability", "component"];
    const byLane = lanes.map((lane) => graph.nodes.filter((node) => node.type === lane));
    return byLane.flatMap((lane, laneIndex) => lane.map((node, index) => ({
      id: node.id,
      position: { x: laneIndex * 340, y: index * 112 },
      data: { label: `${node.type === "component" ? "PROPOSED COMPONENT" : node.type.toUpperCase()}\n${node.label}` },
      title: node.description,
      style: {
        width: 245,
        minHeight: 76,
        whiteSpace: "pre-line" as const,
        border: node.status === "blocked" ? "1px solid #d8796e" : "1px solid #d9dce1",
        borderRadius: 10,
        background: statusColor[node.status] ?? "#f2f3f4",
        color: "#303641",
        fontSize: 12,
        fontWeight: 650,
        padding: 14,
        boxShadow: "0 3px 12px #18212a0b",
      },
    })));
  }, [graph.nodes]);
  const edges = useMemo<Edge[]>(() => graph.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: edge.blocking ? "blocks" : edge.type.replaceAll("_", " "),
    animated: edge.blocking,
    style: { stroke: edge.blocking ? "#c45d52" : "#87909b", strokeWidth: edge.blocking ? 2 : 1.5 },
    labelStyle: { fill: "#606873", fontSize: 10, fontWeight: 600 },
    markerEnd: { type: "arrowclosed" as const, color: edge.blocking ? "#c45d52" : "#87909b" },
  })), [graph.edges]);
  const selected = graph.nodes.find((node) => node.id === selectedId);

  if (!graph.nodes.length) return <div className="graph-empty">Architecture proposals will appear after project requirements are analyzed.</div>;

  return <div className="architecture-layout">
    <div className="architecture-canvas" aria-label="Interactive project architecture graph">
      <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: 0.18 }} onNodeClick={(_, node) => setSelectedId(node.id)} nodesDraggable nodesConnectable={false} elementsSelectable>
        <Background color="#dfe2e5" gap={20} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
    <aside className="architecture-details">
      <div className="architecture-legend"><span><i className="legend-green" />Confirmed</span><span><i className="legend-amber" />Unresolved</span><span><i className="legend-violet" />Proposed</span></div>
      <h3>{selected?.label ?? "Project structure"}</h3>
      <p>{selected?.description ?? "Select a node to inspect its purpose and evidence links."}</p>
      {selected?.type === "component" && <div className="proposal-note">Logical architecture proposal · {selected.readiness_status?.replaceAll("_", " ") ?? selected.status} · no framework or provider selected</div>}
      {selected?.type === "component" && !selected.manually_reviewed && <div className="architecture-review-actions"><button onClick={() => onReview(selected.id, "approved")}>Approve proposal</button><button onClick={() => onReview(selected.id, "rejected")}>Reject proposal</button></div>}
      {selected?.type === "component" && selected.manually_reviewed && <div className="proposal-note">Developer review: {selected.review_status ?? "pending"} · readiness: {selected.readiness_status?.replaceAll("_", " ") ?? selected.status}</div>}
      {selected?.source_requirement_ids.length ? <div className="architecture-sources"><strong>Related requirements</strong>{selected.source_requirement_ids.map((id) => <span key={id}>{graph.nodes.find((item) => item.id === id)?.label ?? id}</span>)}</div> : null}
      {graph.blockers.length > 0 && <div className="architecture-blockers"><strong>Open blockers ({graph.blockers.length})</strong>{graph.blockers.map((blocker) => <p key={`${blocker.requirement_id}-${blocker.component_id}`}>{blocker.explanation}</p>)}</div>}
    </aside>
  </div>;
}
