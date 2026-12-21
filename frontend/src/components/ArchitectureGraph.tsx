"use client";

import { useEffect, useMemo, useState } from "react";
import ELK from "elkjs/lib/elk.bundled.js";
import {
  Background,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  AppWindow,
  Blocks,
  Cloud,
  CreditCard,
  Database,
  Image,
  LockKeyhole,
  Puzzle,
  Smartphone,
  Search,
  Workflow,
} from "lucide-react";
import type { ProjectGraph } from "@/lib/api";

type ProjectNode = ProjectGraph["nodes"][number];
type CanvasNodeData = {
  label: string;
  kind: ProjectNode["type"];
  category?: string;
  status: string;
  description: string;
  provenance: string;
};
type CanvasNode = Node<CanvasNodeData, "architecture">;
type ViewMode = "architecture" | "dependencies" | "blockers" | "traceability";

const elk = new ELK();
const iconByCategory: Record<string, typeof Blocks> = {
  client_interface: AppWindow,
  application_service: Blocks,
  data: Database,
  integration: Workflow,
  processing: Image,
  infrastructure: Cloud,
  security: LockKeyhole,
  payments: CreditCard,
  mobile: Smartphone,
  storage: Database,
  other: Puzzle,
};

const stateColor: Record<string, string> = {
  confirmed: "#e7f2ea",
  unclear: "#fff3d9",
  missing: "#fbe7e4",
  conflicting: "#f7e5e4",
  blocked: "#f7e2df",
  proposed: "#efedfa",
  ready_to_develop: "#e7f2ea",
  awaiting_clarification: "#fff3d9",
  awaiting_developer_review: "#efedfa",
  unassessed: "#f1f3f4",
  rejected: "#ececee",
};

function ComponentNode({ data }: NodeProps<CanvasNode>) {
  const Icon = iconByCategory[data.category ?? "other"] ?? Puzzle;
  return (
    <div className={`architecture-node architecture-node-${data.kind} architecture-node-${data.status}`} title={data.description}>
      <Handle type="target" position={Position.Left} />
      <div className="architecture-node-icon"><Icon size={16} aria-hidden="true" /></div>
      <div className="architecture-node-copy">
        <span className="architecture-node-kind">{data.kind === "component" ? data.category?.replaceAll("_", " ") || "component" : data.kind}</span>
        <strong>{data.label}</strong>
        <span className="architecture-node-status">{data.status.replaceAll("_", " ")}</span>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { architecture: ComponentNode };

function modeGraph(graph: ProjectGraph, mode: ViewMode, searchText = "", category = "all", focusId: string | null = null) {
  const visibleIds = new Set<string>();
  if (mode === "architecture" || mode === "dependencies") {
    graph.nodes.filter((node) => node.type === "component").forEach((node) => visibleIds.add(node.id));
  } else if (mode === "blockers") {
    graph.blockers.forEach((blocker) => {
      visibleIds.add(blocker.component_id);
      if (blocker.requirement_id) visibleIds.add(blocker.requirement_id);
      if (blocker.root_component_id) visibleIds.add(blocker.root_component_id);
      blocker.dependency_path.forEach((id) => visibleIds.add(id));
    });
  } else {
    graph.nodes.forEach((node) => visibleIds.add(node.id));
  }

  let nodes = graph.nodes.filter((node) => visibleIds.has(node.id));
  const query = searchText.trim().toLocaleLowerCase();
  if (query && (mode === "architecture" || mode === "dependencies")) {
    nodes = nodes.filter((node) => node.label.toLocaleLowerCase().includes(query)
      || (node.category ?? "").replaceAll("_", " ").toLocaleLowerCase().includes(query));
  }
  if (category !== "all" && (mode === "architecture" || mode === "dependencies")) {
    nodes = nodes.filter((node) => node.category === category);
  }
  if (focusId) {
    const adjacent = new Set([focusId]);
    for (const edge of graph.edges) {
      if (edge.source === focusId) adjacent.add(edge.target);
      if (edge.target === focusId) adjacent.add(edge.source);
    }
    nodes = nodes.filter((node) => adjacent.has(node.id));
  }
  const nodeIds = new Set(nodes.map((node) => node.id));
  let edges = graph.edges.filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target));
  if (mode === "architecture") {
    edges = edges.filter((edge) => edge.source_type === "component" && edge.target_type === "component");
  } else if (mode === "dependencies") {
    edges = edges.filter((edge) => edge.source_type === "component" && edge.target_type === "component" && ["depends_on", "optional_depends_on", "conditional_on"].includes(edge.type));
  } else if (mode === "blockers") {
    const blockerEdges = graph.blockers.flatMap((blocker, index) => {
      const path = blocker.dependency_path;
      const result: ProjectGraph["edges"] = [];
      if (blocker.requirement_id) result.push({
        id: `blocker-${blocker.requirement_id}-${blocker.component_id}-${index}`,
        source: blocker.requirement_id,
        target: path[0] ?? blocker.component_id,
        source_type: "requirement",
        target_type: "component",
        type: "blocks",
        blocking: true,
        explanation: blocker.explanation,
      });
      for (let i = 0; i < path.length - 1; i += 1) {
        result.push({
          id: `impact-${blocker.requirement_id}-${i}-${index}`,
          source: path[i],
          target: path[i + 1],
          source_type: "component",
          target_type: "component",
          type: "blocks",
          blocking: true,
          explanation: blocker.explanation,
        });
      }
      return result;
    });
    edges = [...new Map(blockerEdges.map((edge) => [`${edge.source}|${edge.target}|${edge.explanation}`, edge])).values()];
  }
  return { nodes, edges };
}

async function layoutNodes(nodes: ProjectNode[], edges: ProjectGraph["edges"]): Promise<CanvasNode[]> {
  const nodeWidth = 228;
  const nodeHeight = 84;
  const graph = await elk.layout({
    id: "briefready-project",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.layered.spacing.nodeNodeBetweenLayers": "92",
      "elk.spacing.nodeNode": "28",
      "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
      "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
      "elk.padding": "[top=32,left=32,bottom=32,right=32]",
    },
    children: nodes.map((node) => ({ id: node.id, width: nodeWidth, height: nodeHeight })),
    edges: edges
      .filter((edge) => nodes.some((node) => node.id === edge.source) && nodes.some((node) => node.id === edge.target))
      .map((edge) => ({ id: edge.id, sources: [edge.source], targets: [edge.target] })),
  });
  const positions = new Map((graph.children ?? []).map((node) => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]));
  return nodes.map((node) => ({
    id: node.id,
    type: "architecture",
    position: positions.get(node.id) ?? { x: 32, y: 32 },
    data: {
      label: node.label,
      kind: node.type,
      category: node.category,
      status: node.readiness_status ?? node.status,
      description: node.description,
      provenance: node.provenance,
    },
    style: { width: nodeWidth, height: nodeHeight, background: stateColor[node.readiness_status ?? node.status] ?? stateColor.proposed },
  }));
}

export default function ArchitectureGraph({ graph, onReview, onReviewCapability }: {
  graph: ProjectGraph;
  onReview: (id: string, status?: "approved" | "rejected", acknowledgeIssueKeys?: string[]) => Promise<void>;
  onReviewCapability: (id: string, reviewState: "approved" | "rejected") => Promise<void>;
}) {
  const [mode, setMode] = useState<ViewMode>("architecture");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [searchText, setSearchText] = useState("");
  const [category, setCategory] = useState("all");
  const [focusId, setFocusId] = useState<string | null>(null);
  const [nodes, setNodes] = useState<CanvasNode[]>([]);
  const categories = useMemo(
    () => [...new Set(graph.nodes.filter((node) => node.type === "component").map((node) => node.category).filter((value): value is string => Boolean(value)))].sort(),
    [graph.nodes],
  );
  const visible = useMemo(() => modeGraph(graph, mode, searchText, category, focusId), [graph, mode, searchText, category, focusId]);
  const graphSignature = useMemo(
    () => `${mode}|${focusId ?? ""}|${category}|${visible.nodes.map((node) => `${node.id}:${node.readiness_status ?? node.status}`).join(",")}|${visible.edges.map((edge) => edge.id).join(",")}`,
    [mode, focusId, category, visible],
  );
  const edges = useMemo<Edge[]>(() => visible.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: mode === "traceability" ? edge.type.replaceAll("_", " ") : undefined,
    animated: edge.blocking,
    style: { stroke: edge.blocking ? "#c45d52" : "#929aa2", strokeWidth: edge.blocking ? 2.2 : 1.5 },
    labelStyle: { fill: "#5e6771", fontSize: 9, fontWeight: 600 },
    markerEnd: { type: "arrowclosed" as const, color: edge.blocking ? "#c45d52" : "#929aa2" },
  })), [mode, visible.edges]);

  useEffect(() => {
    let cancelled = false;
    void layoutNodes(visible.nodes, visible.edges).then((layout) => {
      if (!cancelled) setNodes(layout);
    }).catch(() => {
      if (!cancelled) setNodes(visible.nodes.map((node, index) => ({
        id: node.id,
        type: "architecture",
        position: { x: (index % 3) * 260, y: Math.floor(index / 3) * 108 },
        data: {
          label: node.label,
          kind: node.type,
          category: node.category,
          status: node.readiness_status ?? node.status,
          description: node.description,
          provenance: node.provenance,
        },
        style: { width: 228, height: 84, background: stateColor[node.readiness_status ?? node.status] ?? stateColor.proposed },
      })));
    });
    return () => { cancelled = true; };
  }, [graphSignature, visible.nodes, visible.edges]);

  const selected = graph.nodes.find((node) => node.id === selectedId);
  const blockers = graph.blockers.filter((blocker) => blocker.component_id === selectedId || blocker.requirement_id === selectedId || blocker.root_component_id === selectedId);
  const questions = new Map(blockers.flatMap((blocker) => blocker.questions ?? []).map((question) => [question.id, question.text]));

  if (!graph.nodes.length) return <div className="graph-empty">Architecture proposals will appear after project requirements are analyzed.</div>;

  return (
    <div className="architecture-workspace">
      <div className="architecture-toolbar" role="tablist" aria-label="Architecture graph view">
        {([
          ["architecture", "Architecture"],
          ["dependencies", "Dependencies"],
          ["blockers", "Blockers"],
          ["traceability", "Traceability"],
        ] as const).map(([value, label]) => (
          <button key={value} role="tab" aria-selected={mode === value} className={mode === value ? "is-active" : ""} onClick={() => setMode(value)}>{label}</button>
        ))}
        <label className="architecture-search"><Search size={14} aria-hidden="true" /><span className="sr-only">Search architecture components</span><input value={searchText} onChange={(event) => setSearchText(event.target.value)} placeholder="Find component" /></label>
        {(mode === "architecture" || mode === "dependencies") && <label className="architecture-group"><span className="sr-only">Filter component group</span><select value={category} onChange={(event) => setCategory(event.target.value)}><option value="all">All groups</option>{categories.map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label>}
        {focusId && <button className="architecture-clear-focus" onClick={() => setFocusId(null)}>Show all</button>}
        <span className="architecture-graph-count">{visible.nodes.length} nodes · {visible.edges.length} links</span>
      </div>
      <div className="architecture-layout">
        <div className="architecture-canvas" aria-label="Interactive project architecture graph">
          {visible.nodes.length ? <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              fitView
              fitViewOptions={{ padding: 0.16, minZoom: 0.35, maxZoom: 1.15 }}
              onNodeClick={(_, node) => setSelectedId(node.id)}
              nodesDraggable
              nodesConnectable={false}
              elementsSelectable
              minZoom={0.2}
              maxZoom={1.5}
            >
              <Background color="#e4e8eb" gap={22} />
              <Controls showInteractive={false} />
            </ReactFlow> : <div className="graph-empty">{mode === "blockers" ? "No active architecture blockers were identified." : "No logical components are currently in this view. Review traceability or analyze project requirements."}</div>}
        </div>
        <aside className="architecture-details">
          <div className="architecture-legend">
            <span><i className="legend-green" />Ready to develop</span>
            <span><i className="legend-amber" />Needs clarification</span>
            <span><i className="legend-violet" />Proposed / review</span>
            <span><i className="legend-red" />Blocked</span>
          </div>
          <h3>{selected?.label ?? "Project structure"}</h3>
          <p>{selected?.description ?? "Select a component to inspect its purpose, evidence and open decisions."}</p>
          {selected?.type === "component" && <div className="proposal-note">Logical component · {selected.readiness_status?.replaceAll("_", " ") ?? selected.status} · review: {selected.review_status ?? "pending"}</div>}
          {selected?.type === "capability" && <div className="proposal-note">Project capability · review: {selected.review_status ?? "pending"} · not a client-approved requirement</div>}
          {selected?.type === "capability" && selected.decision_proposals?.length ? <div className="architecture-blockers"><strong>Potential decisions after approval</strong>{selected.decision_proposals.map((decision) => <p key={decision}>{decision}</p>)}</div> : null}
          {selected?.type === "component" && !focusId && <button className="icon-button" onClick={() => setFocusId(selected.id)}>Focus this component</button>}
          {selected?.type === "component" && selected.review_status !== "approved" && selected.review_status !== "rejected" && <div className="architecture-review-actions"><button onClick={() => onReview(selected.id, "approved")}>Approve component</button><button onClick={() => onReview(selected.id, "rejected")}>Reject component</button></div>}
          {selected?.type === "capability" && selected.review_status !== "approved" && selected.review_status !== "rejected" && <div className="architecture-review-actions"><button onClick={() => onReviewCapability(selected.id, "approved")}>Approve capability</button><button onClick={() => onReviewCapability(selected.id, "rejected")}>Reject capability</button></div>}
          {selected?.type === "component" && selected.review_issues?.length ? <div className="architecture-blockers"><strong>Architecture review issues</strong>{selected.review_issues.filter((issue) => issue.status === "open").map((issue) => <div key={issue.key}><strong>{issue.title}</strong><p>{issue.reason}</p><button className="icon-button" onClick={() => onReview(selected.id, undefined, [issue.key])}>Mark reviewed as non-blocking</button></div>)}</div> : null}
          {(selected?.type === "component" || selected?.type === "capability") && selected.evidence?.length ? <div className="architecture-sources"><strong>Source evidence</strong>{selected.evidence.map((item, index) => <span key={`${item.source_id}-${index}`}>“{item.quote}”</span>)}</div> : null}
          {selected?.source_requirement_ids.length ? <div className="architecture-sources"><strong>Related requirements</strong>{selected.source_requirement_ids.map((id) => <span key={id}>{graph.nodes.find((item) => item.id === id)?.label ?? id}</span>)}</div> : null}
          {blockers.length > 0 && <div className="architecture-blockers"><strong>Blockers ({blockers.length})</strong>{blockers.map((blocker) => <div key={`${blocker.requirement_id ?? blocker.root_component_id}-${blocker.component_id}`}><p>{blocker.explanation}</p><span>{blocker.requirement_id ? `Decision: ${graph.nodes.find((item) => item.id === blocker.requirement_id)?.label ?? blocker.requirement_id}` : `Prerequisite: ${graph.nodes.find((item) => item.id === blocker.root_component_id)?.label ?? "component review"}`}</span></div>)}</div>}
          {questions.size > 0 && <div className="architecture-sources"><strong>Clarification questions</strong>{[...questions].map(([id, text]) => <span key={id}>{text}</span>)}</div>}
        </aside>
      </div>
    </div>
  );
}
