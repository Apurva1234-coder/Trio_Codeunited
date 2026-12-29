"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import ELK from "elkjs/lib/elk.bundled.js";
import {
  Background,
  useNodesState,
  type Viewport,
  type XYPosition,
  Handle,
  Position,
  ReactFlow,
  ViewportPortal,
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
  List,
  Maximize2,
  Minimize2,
  LayoutGrid,
  ChevronDown,
  RefreshCw,
  Puzzle,
  Smartphone,
  Users,
  Search,
  Workflow,
} from "lucide-react";
import { defaultTraceFocus, traceNeighborhood, initialFilters, projectView, type DisplayItem, indexGraph, pathOf, rootOf, trace, type Scope, type Highlight } from "./architecture/graph";
import { Inspector, type TraceProps } from "./architecture/Inspector";
import { Navigation } from "./architecture/Navigation";
import "./architecture/explorer.css";
import { connections, edgeTypes, relation, RelationshipInfo } from "./architecture/Relationship";
import { arrangeArchitecture, CARD_WIDTH, CARD_HEIGHT, visualLayer } from "./architecture/visualLayout";
import type { ProjectGraph } from "@/lib/api";

type ProjectNode = ProjectGraph["nodes"][number];
type CanvasNodeData = {
  members?: ProjectNode[];
  label: string;
  kind: ProjectNode["type"];
  category?: string;
  status: string;
  description: string;
  provenance: string;
  vertical?: boolean;
  reviewStatus?: string;
  connectionPending?: boolean;
};
type CanvasNode = Node<CanvasNodeData, "architecture">;
type ViewMode = "architecture" | "dependencies" | "blockers" | "traceability";
type LayoutChoice = "automatic" | "manual";
type PositionMap = Map<string, XYPosition>;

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
  people: Users,
  other: Puzzle,
};

function ComponentNode({ data }: NodeProps<CanvasNode>) {
  const Icon = visualLayer({category: data.category, label: data.label, type: data.kind}) === "people"
    ? Users : iconByCategory[data.category ?? "other"] ?? Puzzle;
  const statusLabel = ["blocked", "awaiting_clarification", "awaiting_developer_review"].includes(data.status)
    ? data.status : data.reviewStatus || data.status || "unassessed";
  return (
    <div className={`architecture-node architecture-node-${data.kind} architecture-node-${data.status} architecture-display-status-${statusLabel}`} title={data.description}>
      <Handle type="target" position={data.vertical ? Position.Top : Position.Left} />
      {data.vertical && <>
        <Handle id="left-target" type="target" position={Position.Left} />
        <Handle id="right-target" type="target" position={Position.Right} />
        <Handle id="left-source" type="source" position={Position.Left} />
        <Handle id="right-source" type="source" position={Position.Right} />
      </>}
      <div className="architecture-node-icon"><Icon size={16} aria-hidden="true" /></div>
      <div className="architecture-node-copy">
        <strong>{data.label}</strong>
        <span className="architecture-node-kind">{data.members ? "Component group" : (data.category || data.kind).replaceAll("_", " ")}</span>
        {data.description && <span className="architecture-node-description">{data.description}</span>}
        <span className="architecture-node-status">{data.members ? "Select to expand" :
          statusLabel === "pending" ? "Review pending" : statusLabel.replaceAll("_", " ")}</span>
        {data.connectionPending && !data.members && <span className="architecture-node-pending">Connection not mapped</span>}
      </div>
      <Handle type="source" position={data.vertical ? Position.Bottom : Position.Right} />
    </div>
  );
}

const nodeTypes = { architecture: ComponentNode };

function modeGraph(graph: ProjectGraph, mode: ViewMode, searchText = "", category = "all", focused?: Set<string>) {
  const visibleIds = new Set<string>();
  if (mode === "architecture" || mode === "dependencies") {
    graph.nodes.filter((node) => node.type === "component").forEach((node) => visibleIds.add(node.id));
  } else if (mode === "blockers") {
    graph.blockers.forEach((blocker) => {
      visibleIds.add(blocker.component_id);
      if (blocker.root_id && graph.nodes.some(node => node.id === blocker.root_id)) visibleIds.add(blocker.root_id);
      if (blocker.requirement_id) visibleIds.add(blocker.requirement_id);
      if (blocker.root_component_id) visibleIds.add(blocker.root_component_id);
      blocker.dependency_path.forEach((id) => visibleIds.add(id));
    });
  } else {
    graph.nodes.forEach((node) => visibleIds.add(node.id));
  }

  let nodes = graph.nodes.filter((node) => visibleIds.has(node.id));
  const query = searchText.trim().toLocaleLowerCase();
  if (query) {
    nodes = nodes.filter((node) => node.label.toLocaleLowerCase().includes(query) || node.description.toLocaleLowerCase().includes(query)
      || (node.category ?? "").replaceAll("_", " ").toLocaleLowerCase().includes(query));
  }
  if (category !== "all") {
    nodes = nodes.filter((node) => node.category === category);
  }
  if (focused) nodes = nodes.filter(node => focused.has(node.id));
  const nodeIds = new Set(nodes.map((node) => node.id));
  let edges = graph.edges.filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target));
  if (mode === "architecture") {
    edges = edges.filter((edge) => edge.source_type === "component" && edge.target_type === "component"
      && !["blocks", "affects", "originates"].includes(edge.type));
  } else if (mode === "dependencies") {
    edges = edges.filter((edge) => edge.source_type === "component" && edge.target_type === "component" && ["depends_on", "requires", "optional_depends_on", "conditional_on", "communicates_with", "reads_from", "writes_to", "integrates_with"].includes(edge.type));
  } else if (mode === "blockers") {
    edges = edges.filter(edge => ["blocks", "originates", "affects"].includes(edge.type));
  }
  return { nodes, edges };
}

type Topology = { ids: string[]; links: [string, string, string][]; layers?: Parameters<typeof arrangeArchitecture>[0]; columns?: number };
class Arrangement {
  moved = new Map<string, XYPosition>();
  viewport?: Viewport;
  topology?: string;
  layout?: Map<string, XYPosition>;
  remember(topology: string, positions: Map<string, XYPosition>) {
    this.topology = topology;
    this.layout = positions;
  }
  pan(viewport: Viewport) { this.viewport = viewport; }
  reset() {
    this.moved.clear();
    this.viewport = undefined;
    this.layout = undefined;
  }
}
async function layoutNodes({ ids, links }: Topology) {
  const nodeWidth = CARD_WIDTH;
  const nodeHeight = CARD_HEIGHT;
  const graph = await elk.layout({
    id: "briefready-project",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "DOWN",
      "elk.edgeRouting": "ORTHOGONAL",
      "elk.layered.spacing.nodeNodeBetweenLayers": "96",
      "elk.spacing.nodeNode": "40",
      "elk.layered.nodePlacement.strategy": "NETWORK_SIMPLEX",
      "elk.layered.crossingMinimization.strategy": "LAYER_SWEEP",
      "elk.padding": "[top=32,left=32,bottom=32,right=32]",
    },
    children: ids.map(id => ({ id, width: nodeWidth, height: nodeHeight })),
    edges: links.map(([id, source, target]) => ({ id, sources: [source], targets: [target] })),
  });
  return new Map((graph.children ?? []).map(node => [node.id, { x: node.x ?? 0, y: node.y ?? 0 }]));
}

function Diagram({ topology, items, edges, arrangement, select, inspect, highlights, selected, clear, connectedIds,
  layoutChoice, manualPositions, onManualMove }: {
  selected?: string;
  topology: string;
  items: DisplayItem[];
  edges: Edge[];
  arrangement: Arrangement;
  highlights: Map<string, Highlight>;
  inspect: (id: string) => void;
  select: (id: string) => void;
  clear: () => void;
  connectedIds: Set<string>;
  layoutChoice: LayoutChoice;
  manualPositions: PositionMap;
  onManualMove: (nodes: CanvasNode[]) => void;
}) {
  const [nodes, setNodes, onNodesChange] = useNodesState<CanvasNode>([]);
  const [fallback, setFallback] = useState(false);
  const shape = useMemo<Topology>(() => JSON.parse(topology), [topology]);
  // Architecture always starts from its current layout, never a viewport
  // inherited from an earlier arrangement or another layout mode.
  const [initial] = useState(() => !shape.layers && topology === arrangement.topology ? arrangement.viewport : undefined);
  const visualLayout = useMemo(() => shape.layers ? arrangeArchitecture(shape.layers, shape.links, shape.columns) : null, [shape]);
  const lookup = useMemo(() => new Map(items.map(item => [item.id, item])), [items]);
  const displayed = useMemo(() => nodes.map(node => {
    const item = lookup.get(node.id)!;
    const status = item.readiness_status ?? item.status;
    const role = highlights.get(node.id) ?? (highlights.size ? "muted" : "");
    return {...node, ariaLabel: item.label + " · " + (status || "Expand group").replaceAll("_"," ") + (role ? " · " + role : ""), className: role ? "path-" + role : "", data: {...node.data, ...item, kind: item.type, status, reviewStatus: item.review_status, vertical: true, connectionPending: Boolean(shape.layers) && !connectedIds.has(item.id)},
      style: {width: CARD_WIDTH, height: CARD_HEIGHT}};
  }), [nodes, lookup, highlights, shape, connectedIds]);

  useEffect(() => {
    let cancelled = false;
    const cached = arrangement.topology === topology && arrangement.layout;
    const started = performance.now();
    const pending = visualLayout
      ? Promise.resolve(visualLayout.positions)
      : cached ? Promise.resolve(cached) : layoutNodes(shape);
    pending.catch(() => {
      if (!cancelled) setFallback(true);
      return new Map(shape.ids.map((id, index) => [id, {
        x: (index % 3) * (CARD_WIDTH + 40), y: Math.floor(index / 3) * (CARD_HEIGHT + 64),
      }]));
    }).then(positions => {
      if (cancelled) return;
      arrangement.remember(topology, positions);
      if (!cached) performance.measure("BriefReady layout " + shape.ids.length, {start:started, end:performance.now()});
      setNodes(shape.ids.map(id => ({
        id, type: "architecture", position: visualLayout
          ? (layoutChoice === "manual" ? manualPositions.get(id) : undefined) ?? positions.get(id)!
          : arrangement.moved.get(id) ?? positions.get(id)!,
        data: {label: "", kind: "component", description: "", provenance: "", status: ""},
      })));
    });
    return () => { cancelled = true; };
  }, [topology, shape, visualLayout, arrangement, setNodes, layoutChoice, manualPositions]);

  if (!nodes.length) return <div role="status" className="graph-empty">Arranging modules…</div>;
  return <>
    {fallback && <div role="status">Automatic layout unavailable. Using a grid.</div>}
    <ReactFlow<CanvasNode, Edge>
      nodes={displayed} edges={edges} edgeTypes={edgeTypes} onEdgeClick={(_, edge) => inspect(edge.id)} nodeTypes={nodeTypes}
      onNodesChange={onNodesChange}
      onNodeDragStop={(_, node, moved) => {
        const changed = [node, ...moved];
        if (visualLayout) onManualMove(changed);
        else for (const item of changed) arrangement.moved.set(item.id, item.position);
      }}
      defaultViewport={initial}
      onMoveEnd={(_, viewport) => { arrangement.pan(viewport); }}
      onInit={flow => {
        if (initial) return;
        void (async () => {
          await flow.fitView({padding: 0.12, minZoom: shape.layers ? 0.9 : 0.01, maxZoom: 1.2});
          const viewport = flow.getViewport();
          if (shape.layers && layoutChoice === "automatic" && viewport.zoom <= 0.901) {
            const bounds = flow.getNodesBounds(flow.getNodes());
            await flow.setViewport({...viewport, y: 18 - (bounds.y - 48) * viewport.zoom});
          }
        })();
      }}
      onNodeClick={(_, node) => select(node.id)}
      onPaneClick={clear}
      nodesDraggable nodesConnectable={false} elementsSelectable deleteKeyCode={null}
      minZoom={0.01} maxZoom={2}>
      <Background color="#594942" gap={22} />
      {visualLayout && layoutChoice === "automatic" && <ViewportPortal>
        {visualLayout.bands.map(band => <div key={band.key} className="architecture-layer-band"
          style={{left: band.x, top: band.y, width: band.width, height: band.height}} aria-hidden="true">
          <span>{band.label}</span>
        </div>)}
      </ViewportPortal>}
      <Navigation selected={selected} count={items.length} />
    </ReactFlow>
  </>;
}

export default function ArchitectureGraph({ graph: canonicalGraph, onReview, onReviewCapability, onQuestion, onRefresh, ...traceProps }: TraceProps & {
  graph: ProjectGraph;
  onRefresh?: () => Promise<void>;
  onQuestion: (id: string) => void;
  onReview: (id: string, status?: "approved" | "rejected", acknowledgeIssueKeys?: string[], applicability?: "applicable" | "conditional" | "not_applicable" | "undecided") => Promise<void>;
  onReviewCapability: (id: string, reviewState: "approved" | "rejected") => Promise<void>;
}) {
  const [directory, setDirectory] = useState(false);
  const [fullscreen,setFullscreen] = useState(false);
  const [mode, setMode] = useState<ViewMode>("architecture");
  const graph = canonicalGraph;
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [edgeId, setEdgeId] = useState<string | null>(null);
  function chooseNode(id: string) { setEdgeId(null); setSelectedId(id); setScope("Direct"); setFocus(false); }
  function clear() { setSelectedId(null); setEdgeId(null); setScope("Direct"); setFocus(false); }
  function chooseEdge(id: string) { clear(); setEdgeId(id); }
  const [searchText, setSearchText] = useState("");
  const [category, setCategory] = useState("all");
  const [dependencyGroup, setDependencyGroup] = useState("all");
  const [traceFocus, setTraceFocus] = useState<string | null>(null);
  const [traceExpanded, setTraceExpanded] = useState(new Set<string>());
  const [traceLimit, setTraceLimit] = useState(16);
  const [fullTrace, setFullTrace] = useState(false);
  const [blockerState, setBlockerState] = useState("active");
  const [focus, setFocus] = useState(false);
  const [scope, setScope] = useState<Scope>("Direct");
  const index = useMemo(() => indexGraph(graph), [graph]);
  const highlights = useMemo(() => trace(index, selectedId, scope, graph.blockers), [index, selectedId, scope, graph.blockers]);
  const focused = useMemo(() => focus && highlights.nodes.size ? new Set(highlights.nodes.keys()) : undefined, [focus, highlights]);
  const [arrangements] = useState(() => new Map<string, Arrangement>());
  const [generation, setGeneration] = useState(0);
  const [layoutChoice, setLayoutChoice] = useState<LayoutChoice>("automatic");
  const [manualPositions, setManualPositions] = useState<PositionMap>(() => new Map());
  const canvasRef = useRef<HTMLDivElement>(null);
  const [canvasWidth, setCanvasWidth] = useState(640);
  const hasGraph = graph.nodes.length > 0;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !hasGraph) return;
    const observer = new ResizeObserver(([entry]) => {
      const width = Math.floor(entry.contentRect.width / 40) * 40;
      if (width > 0) setCanvasWidth(width);
    });
    observer.observe(canvas);
    return () => observer.disconnect();
  }, [hasGraph]);
  const columns = Math.max(1, Math.min(3, Math.floor((canvasWidth / 0.9 - 64 + 40) / (CARD_WIDTH + 40))));
  const categories = useMemo(
    () => [...new Set(graph.nodes.filter((node) => node.type === "component").map((node) => node.category).filter((value): value is string => Boolean(value)))].sort(),
    [graph.nodes],
  );
  const [filters, setFilters] = useState(initialFilters);
  const [collapsed,setCollapsed] = useState(new Set<string>());
  function toggleGroup(category: string) {
    const next = new Set(collapsed);
    if (next.has(category)) next.delete(category); else next.add(category);
    setCollapsed(next);
    clear();
  }
  function clearFilters() {
    setFilters(initialFilters);
    setSearchText("");
    setCategory("all");
    setDependencyGroup("all");
    setCollapsed(new Set());
    clear();
  }
  const dependencySelection = useMemo(() => {
    if (mode !== "dependencies" || dependencyGroup === "all" || !graph.dependency_view) return focused;
    const ids = dependencyGroup === "independent" ? graph.dependency_view.independent_component_ids :
      graph.dependency_view.connected_groups[Number(dependencyGroup)] ?? [];
    return new Set(ids.filter(id => !focused || focused.has(id)));
  }, [mode, dependencyGroup, graph.dependency_view, focused]);
  const currentTraceFocus = traceFocus && index.nodes.has(traceFocus) ? traceFocus : defaultTraceFocus(graph);
  const neighborhood = useMemo(() => traceNeighborhood(graph, currentTraceFocus, traceExpanded, traceLimit),
    [graph, currentTraceFocus, traceExpanded, traceLimit]);
  const viewFocus = useMemo(() => mode === "traceability" && !fullTrace && neighborhood.ids
    ? new Set([...neighborhood.ids].filter(id => !focused || focused.has(id))) : dependencySelection,
  [mode, fullTrace, neighborhood.ids, focused, dependencySelection]);
  const base = useMemo(() => modeGraph(graph, mode, searchText, category, viewFocus), [graph, mode, searchText, category, viewFocus]);
  const visible = useMemo(() => projectView(base,filters,graph.blockers,collapsed), [base,filters,graph.blockers,collapsed]);
  const filterOptions = {
    status: graph.nodes.map(node => node.readiness_status ?? node.status),
    review: graph.nodes.flatMap(node => node.review_status ? [node.review_status] : []),
    entity: graph.nodes.map(node => node.type),
    relationship: base.edges.map(edge => edge.type),
    blocking: ["affected","roots"],
  };
  const filtering = searchText || category !== "all" || Object.values(filters).some(Boolean);
  const topology = useMemo(() => JSON.stringify({
    layoutVersion: "vertical-v3",
    ids: visible.nodes.map(node => node.id).sort(),
    links: visible.edges.map(edge => [edge.id, edge.source, edge.target]).sort(),
    layers: mode === "architecture" ? visible.nodes.map(node => ({id: node.id, layer: visualLayer(node)}))
      .sort((a, b) => a.id.localeCompare(b.id)) : undefined,
    columns: mode === "architecture" ? columns : undefined,
  }), [visible, mode, columns]);
  const automaticPositions = useMemo(() => {
    const shape: Topology = JSON.parse(topology);
    return shape.layers ? arrangeArchitecture(shape.layers, shape.links, shape.columns).positions : undefined;
  }, [topology]);
  const architecturePositions = useMemo(() => {
    if (!automaticPositions || layoutChoice === "automatic") return automaticPositions;
    return new Map([...automaticPositions].map(([id, position]) => [id, manualPositions.get(id) ?? position]));
  }, [automaticPositions, layoutChoice, manualPositions]);
  function moveManually(nodes: CanvasNode[]) {
    setManualPositions(previous => {
      const next = new Map(layoutChoice === "manual" ? previous : automaticPositions);
      for (const node of nodes) next.set(node.id, node.position);
      return next;
    });
    setLayoutChoice("manual");
  }
  function selectManualLayout() {
    if (!manualPositions.size && automaticPositions) setManualPositions(new Map(automaticPositions));
    setLayoutChoice("manual");
  }
  const arrangement = useMemo<Arrangement>(() => arrangements.get(mode) ?? new Arrangement(), [arrangements, mode]);
  useEffect(() => { arrangements.set(mode, arrangement); }, [arrangements, mode, arrangement]);
  function autoLayout(reset: boolean) {
    arrangement.reset();
    if (mode === "architecture") {
      setLayoutChoice("automatic");
      if (reset) setManualPositions(new Map());
    }
    if (reset) {
      clearFilters();
    }
    setGeneration(value => value + 1);
  }
  const names = useMemo(() => new Map(graph.nodes.map(node => [node.id, node.label])), [graph.nodes]);
  const reviewedIds = useMemo(() => new Set(graph.nodes.filter(node =>
    node.review_status === "approved" || node.status === "confirmed").map(node => node.id)), [graph.nodes]);
  const connectedIds = useMemo(() => new Set(modeGraph(graph, "architecture").edges
    .flatMap(edge => [edge.source, edge.target])), [graph]);
  const edges = useMemo(() => connections(visible.edges, names, edgeId, highlights.links, visible.originals, architecturePositions, reviewedIds), [visible.edges, names, edgeId, highlights.links, visible.originals, architecturePositions, reviewedIds]);
  const link = edgeId ? visible.originals.get(edgeId) : undefined;
  const selected = selectedId && visible.nodes.some(item => item.id === selectedId) ? index.nodes.get(selectedId) : undefined;
  const blockers = !selected ? [] : graph.blockers.filter((blocker) => blocker.component_id === selectedId || blocker.root_id === selectedId || blocker.requirement_id === selectedId || blocker.root_component_id === selectedId || blocker.dependency_path.includes(selectedId ?? ""));
  const questions = new Map(selected ? [
    ...(selected.related_questions ?? []),
    ...blockers.flatMap(blocker => blocker.questions ?? []),
  ].map(question => [question.id, question.text]) : []);
  const roots = graph.blocker_roots ?? [];
  const activeRoots = roots.filter(root => root.state === "active");
  const affectedCount = new Set(graph.blockers.map(item => item.component_id)).size;
  const selectedRoot = roots.find(root => root.id === selectedId || (root.requirement_id ?? root.root_component_id) === selectedId);
  function navigate(id: string) {
    if (!visible.nodes.some(node => node.id === id)) { focusTrace(id); setMode("traceability"); }
    chooseNode(id);
  }
  function inspectOriginal(id: string) {
    if (!visible.edges.some(edge => edge.id === id)) {
      const edge = graph.edges.find(item => item.id === id);
      focusTrace(edge?.source ?? id); setMode("traceability");
    }
    chooseEdge(id);
  }
  function focusTrace(id: string) {
    clearFilters(); setTraceFocus(id); setTraceExpanded(new Set()); setTraceLimit(16); setFullTrace(false); chooseNode(id);
  }

  function selectVisible(id: string) {
    const group = visible.nodes.find(item => item.id === id && item.members);
    if (group?.category) toggleGroup(group.category); else chooseNode(id);
  }
  const legend = new Map([...graph.edges,...visible.edges].map(item => [item.type,relation(item)]));
  const statuses = [...new Set(filterOptions.status)];
  if (!graph.nodes.length) return <div className="graph-empty">Architecture proposals will appear after project requirements are analyzed.</div>;

  return (
    <div onKeyDown={event => {
      if (event.key === "Escape") {
        if (selected || link || focus) clear(); else if (directory) setDirectory(false); else setFullscreen(false);
      }
    }} className={"architecture-workspace" + (fullscreen ? " explorer-full" : "")}>
      <div className="architecture-toolbar">
        <div role="tablist" aria-label="Architecture graph view" onKeyDown={event => {
          const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'));
          const current = tabs.indexOf(event.target as HTMLButtonElement);
          const next = {ArrowRight: (current + 1) % tabs.length, ArrowLeft: (current + tabs.length - 1) % tabs.length, Home:0, End:tabs.length-1}[event.key];
          if (next !== undefined) { event.preventDefault(); tabs[next].focus(); tabs[next].click(); }
        }}>
        {([
          ["architecture", "Architecture"],
          ["dependencies", "Dependencies"],
          ["blockers", "Blockers"],
          ["traceability", "Traceability"],
        ] as const).map(([value, label]) => (
          <button key={value} role="tab" tabIndex={mode === value ? 0 : -1} aria-controls="diagram-panel" aria-selected={mode === value} className={mode === value ? "is-active" : ""} onClick={() => { clearFilters(); setMode(value); }}>{label}</button>
        ))}
        </div>
        <label className="architecture-search"><Search size={14} aria-hidden="true" /><span className="sr-only">Search architecture components</span><input value={searchText} onChange={(event) => { clear(); setSearchText(event.target.value); }} placeholder="Find modules or entities" /></label>
        <details className="module-groups graph-menu"><summary><ChevronDown size={14}/> Groups</summary>
          <div className="graph-menu-content">
            <label>Component group<select aria-label="Filter component group" value={category} onChange={(event) => { clear(); setCategory(event.target.value); }}><option value="all">All groups</option>{categories.map((item) => <option key={item} value={item}>{item.replaceAll("_", " ")}</option>)}</select></label>
            {visible.groups.size > 0 && <>
              <button onClick={() => {clear(); setCollapsed(new Set(visible.groups.keys()));}}>Collapse groups</button>
              <button onClick={() => setCollapsed(new Set())}>Expand all</button>
              {[...visible.groups].map(([group, members]) => <button key={group} aria-pressed={collapsed.has(group)}
                onClick={() => toggleGroup(group)}>{group.replaceAll("_"," ")} ({members.length})</button>)}
            </>}
          </div>
        </details>
        <label className="architecture-group"><span className="sr-only">Filter status</span>
          <select aria-label="Filter status" value={filters.status} onChange={event => {clear(); setFilters({...filters, status:event.target.value});}}>
            <option value="">All statuses</option>
            {[...new Set(filterOptions.status)].sort().map(value => <option key={value} value={value}>{value.replaceAll("_"," ")}</option>)}
          </select>
        </label>
        {focus && <button className="architecture-clear-focus" onClick={() => setFocus(false)}>Show all</button>}
        <span className="architecture-graph-count">{visible.nodes.length} nodes · {visible.edges.length} links</span>
      </div>
      {mode === "traceability" && <section className="view-summary" aria-label="Traceability controls">
        <label>Trace from <select aria-label="Trace from" value={currentTraceFocus ?? ""} onChange={event => focusTrace(event.target.value)}>
          {(["requirement", "component", "capability", "question", "evidence", "blocker"] as const).map(type => {
            const items = graph.nodes.filter(node => node.type === type).sort((a,b) => a.label.localeCompare(b.label));
            return items.length ? <optgroup key={type} label={type}>{items.map(node => <option key={node.id} value={node.id}>{node.label}</option>)}</optgroup> : null;
          })}
        </select></label>
        <button aria-pressed={fullTrace} onClick={() => {clear(); setFullTrace(value => !value);}}>{fullTrace ? "Show focused trace" : "Show full trace"}</button>
        {!fullTrace && neighborhood.truncated && <button onClick={() => setTraceLimit(value => value + 16)}>Show more connections</button>}
      </section>}
      {mode === "blockers" && graph.blocker_roots && <section className="architecture-blockers" aria-label="Blocker summary">
        <strong>{activeRoots.length} active root blockers · {affectedCount} affected components</strong>
        <label>Resolution status
          <select aria-label="Blocker resolution status" value={blockerState} onChange={event => setBlockerState(event.target.value)}>
            <option value="active">Active</option><option value="conditional">Conditional</option><option value="resolved">Resolved</option>
          </select>
        </label>
        {roots.filter(root => root.state === blockerState).map(root => <button className="explore-link" key={root.id}
            onClick={() => {const id = graph.nodes.some(node => node.id === root.id) ? root.id : root.requirement_id ?? root.root_component_id; if (id) {clearFilters(); if (root.state !== "active") {focusTrace(id); setMode("traceability");} else chooseNode(id);}}}>
          {root.title} · {root.severity} · {root.owner} · {root.affected_component_ids.length} affected
        </button>)}
        {!activeRoots.length && <p>{graph.blocker_calculation_state === "not_analyzed" ? "Analyze a brief to calculate blockers." :
            graph.nodes.some(node => node.type === "requirement" && ["missing", "unclear"].includes(node.status))
              ? "No active development blockers. Clarifications remain open." :
              roots.length > 0 && roots.every(root => root.state === "resolved")
                ? "All evaluated blockers are resolved." : "No active development blockers."}</p>}
      </section>}
      <div className="explorer-actions graph-filters">
        {mode === "architecture" && <div className="architecture-line-key" aria-label="Relationship line styles">
          <span><i /> Verified and reviewed</span><span><i className="dashed" /> Proposed or conditional</span>
          <span>Read from the top. Fit view shows the entire diagram.</span>
        </div>}
        {mode === "dependencies" && <label>Dependency groups
          <select aria-label="Dependency groups" value={dependencyGroup} onChange={event => {clear(); setDependencyGroup(event.target.value);}}>
            <option value="all">All components</option>
            {graph.dependency_view?.connected_groups.map((group, index) =>
              <option key={index} value={index}>Connected group {index + 1} · {group.length} components</option>)}
            <option value="independent">Independent components · {graph.dependency_view?.independent_component_ids.length ?? 0}</option>
          </select>
        </label>}
        {mode === "dependencies" && <small>Arrows show relationship direction. Hard prerequisites run toward the dependent. Data, runtime and external links run toward the provider.</small>}
        <details className="graph-menu"><summary><ChevronDown size={14}/> Advanced filters</summary><div className="graph-menu-content">
        {(["review", "entity", "relationship"] as const).map(key =>
          <label key={key}>{key}
            <select aria-label={"Filter " + key} value={filters[key]} onChange={event => {
              clear(); setFilters({...filters, [key]:event.target.value});
            }}>
              <option value="">All</option>
              {[...new Set([...filterOptions[key],filters[key]])].filter(Boolean).sort().map(value =>
                <option key={value} value={value}>{value.replaceAll("_"," ")}</option>)}
            </select>
          </label>)}
        <button onClick={clearFilters}>Clear filters</button>
        </div></details>
        {mode === "blockers" && <label>Blocker view
          <select aria-label="Filter blocking" value={filters.blocking} onChange={event => {clear(); setFilters({...filters, blocking:event.target.value});}}>
            <option value="">All blockers</option><option value="roots">Root blockers</option><option value="affected">Affected components</option>
          </select>
        </label>}
      </div>
      <div className="explorer-actions">
        {selected && <>
          {(["Direct","Upstream","Downstream","Connected"] as const).map(value =>
            <button key={value} aria-pressed={scope === value} onClick={() => setScope(value)}>{value}</button>)}
          <button aria-pressed={focus} onClick={() => setFocus(!focus)}>Focus chain</button>
        </>}
        <button className="graph-text-toggle" aria-pressed={directory} onClick={() => setDirectory(!directory)}><List size={18} aria-hidden="true" /> Text view</button>
        <button className="graph-icon" title={fullscreen ? "Exit fullscreen" : "Fullscreen"} aria-label={fullscreen ? "Exit fullscreen" : "Fullscreen"} aria-pressed={fullscreen} onClick={() => setFullscreen(value => !value)}>{fullscreen ? <Minimize2 size={18}/> : <Maximize2 size={18}/>}</button>
        <button className="graph-icon" title="Auto layout" aria-label="Auto layout" onClick={() => autoLayout(false)}><LayoutGrid size={18}/></button>
        {onRefresh && <button className="graph-icon" title="Refresh architecture proposals" aria-label="Refresh architecture proposals" onClick={() => void onRefresh()}><RefreshCw size={18}/></button>}
        <details className="graph-menu"><summary>Layout <ChevronDown size={14}/></summary><div className="graph-menu-content">
          {mode === "architecture" && <>
            <button aria-pressed={layoutChoice === "automatic"} onClick={() => autoLayout(false)}>Automatic · top to bottom</button>
            <button aria-pressed={layoutChoice === "manual"} onClick={selectManualLayout}>Manual positioning</button>
          </>}
          <button onClick={() => autoLayout(true)}>Reset layout</button></div></details>
      </div>
      {directory && <section className="explorer-directory" aria-label="Modules and relationships">
          <div><strong>Entities</strong><ul>{visible.nodes.map(item =>
            <li key={item.id}><button onClick={() => selectVisible(item.id)}>{item.label} · {(item.readiness_status || item.status || "Expand").replaceAll("_"," ")}</button></li>)}</ul></div>
          <div><strong>Relationships</strong><ul>{visible.edges.map(item => {
          const actual = visible.originals.get(item.id)!;
            return <li key={item.id}><button onClick={() => chooseEdge(item.id)}>
            {names.get(actual.source)} · {relation(actual).label} → {names.get(actual.target)} · {actual.explanation}
            </button></li>;
          })}</ul></div>
      </section>}
      <div className={"architecture-layout" + (link || selected ? " has-selection" : "")} id="diagram-panel" role="tabpanel" aria-label={mode}>
        <div ref={canvasRef} className="architecture-canvas" onKeyDown={event => {
          if (!["Enter", " "].includes(event.key)) return;
          const node = (event.target as Element).closest(".react-flow__node")?.getAttribute("data-id");
          if (node) { event.preventDefault(); selectVisible(node); return; }
          const id = (event.target as Element).closest(".react-flow__edge")?.getAttribute("data-id");
          if (id) { event.preventDefault(); chooseEdge(id); }
        }} aria-label="Interactive project architecture graph">
          {visible.nodes.length ? <Diagram key={mode + generation + topology} topology={topology}
              items={visible.nodes} selected={selected?.id} edges={edges} arrangement={arrangement} select={selectVisible} inspect={chooseEdge} clear={clear} highlights={highlights.nodes} connectedIds={connectedIds}
              layoutChoice={layoutChoice} manualPositions={manualPositions} onManualMove={moveManually} /> : <div className="graph-empty" role="status">{filtering ? "No matches. Clear filters to restore the graph." : mode === "blockers" ? "No active architecture blockers were identified." : "No logical components are currently in this view. Review traceability or analyze project requirements."}</div>}
        </div>
        <aside className="architecture-details" aria-label="Architecture inspector">
          <details className="diagram-key"><summary>Legend &amp; direction</summary>
            <p>Required by arrows point from a prerequisite to its dependent. Data and communication arrows describe the source component’s action.</p>
            <div className="architecture-legend">
              {statuses.map(status => <span key={status} className={"architecture-node-" + status}><i />{status.replaceAll("_"," ")}</span>)}
              {[...legend].map(([type,look]) => <span key={type}>
                <svg width="32" height="8" aria-hidden="true"><path d="M0,4 H32" strokeWidth={2} stroke={look.color} strokeDasharray={look.dash}/></svg>
                {look.label}</span>)}
              <span>Orange outline · selected</span><span>Blue · upstream</span><span>Mint · downstream</span>
              <span>Violet dashed · connected</span><span>Red dashed · blocker impact</span>
            </div>
          </details>
          {(link || selected) && <button className="explore-link close-inspector" onClick={clear}>Close details</button>}
          <div aria-live="polite" className="sr-only">{selected?.label ?? (link ? "Inspecting relationship" : "No selection")}</div>
          {link ? <RelationshipInfo link={link} names={names} select={navigate} /> : <>
          <h3>{selected?.label ?? "Project structure"}</h3>
          <p>{selected?.description ?? "Select a component to inspect its purpose, evidence and open decisions."}</p>
          {mode === "traceability" && selected && !fullTrace && <div className="trace-actions">
            {selected.id !== currentTraceFocus && <button onClick={() => focusTrace(selected.id)}>Focus trace here</button>}
            {selected.id !== currentTraceFocus && !traceExpanded.has(selected.id) && <button onClick={() => setTraceExpanded(previous => new Set([...previous, selected.id]))}>Expand connections</button>}
          </div>}
          {selectedRoot && <div className="architecture-blockers">
            <strong>{selectedRoot.title} · {selectedRoot.state}</strong>
            <p>{selectedRoot.explanation}</p>
            <p>{selectedRoot.category.replaceAll("_", " ")} · {selectedRoot.severity} · Owner {selectedRoot.owner}</p>
            <p>Resolution · {selectedRoot.resolution_condition}</p>
            {selectedRoot.questions.map(question => <button className="explore-link" key={question.id} onClick={() => onQuestion(question.id)}>{question.text}</button>)}
          </div>}
          {selected?.type === "component" && <div className="proposal-note">Logical component · {selected.readiness_status?.replaceAll("_", " ") ?? selected.status} · review: {selected.review_status ?? "pending"}</div>}
          {selected?.type === "component" && selected.applicability && <label className="component-applicability">Applicability
            <select value={selected.applicability} onChange={event => void onReview(selected.id, undefined, undefined, event.target.value as "applicable" | "conditional" | "not_applicable" | "undecided")}>
              <option value="applicable">Applicable</option><option value="conditional">Conditional</option>
              <option value="not_applicable">Not applicable</option><option value="undecided">Undecided</option>
            </select>
          </label>}
          {selected?.type === "capability" && <div className="proposal-note">Project capability · review: {selected.review_status ?? "pending"} · not a client-approved requirement</div>}
          {selected?.type === "capability" && selected.decision_proposals?.length ? <div className="architecture-blockers"><strong>Potential decisions after approval</strong>{selected.decision_proposals.map((decision) => <p key={decision}>{decision}</p>)}</div> : null}
          {selected?.type === "component" && selected.review_status !== "approved" && selected.review_status !== "rejected" && <div className="architecture-review-actions"><button onClick={() => onReview(selected.id, "approved")}>Approve component</button><button onClick={() => onReview(selected.id, "rejected")}>Reject component</button></div>}
          {selected?.type === "capability" && selected.review_status !== "approved" && selected.review_status !== "rejected" && <div className="architecture-review-actions"><button onClick={() => onReviewCapability(selected.id, "approved")}>Approve capability</button><button onClick={() => onReviewCapability(selected.id, "rejected")}>Reject capability</button></div>}
          {selected?.type === "component" && selected.review_issues?.length ? <div className="architecture-blockers"><strong>Architecture review issues</strong>{selected.review_issues.filter((issue) => issue.status === "open").map((issue) => <div key={issue.key}><strong>{issue.title}</strong><p>{issue.reason}</p><button className="icon-button" onClick={() => onReview(selected.id, undefined, [issue.key])}>Mark reviewed as non-blocking</button></div>)}</div> : null}
          {selected && <Inspector {...traceProps} index={index} id={selected.id} select={navigate} inspect={inspectOriginal} />}
          {selected && blockers.length > 0 && <div className="architecture-blockers">
            <strong>Blocker impact</strong>
            {[...new Set(blockers.map(rootOf))].map(root => {
              if (!root) return null;
              const affected = graph.blockers.filter(item => rootOf(item) === root);
              return <div key={root}>
                <strong>Root · {names.get(root) ?? "Unavailable source"}</strong>
                <button className="explore-link" onClick={() => {
                  clearFilters(); chooseNode(root); setMode("blockers"); setScope("Impact"); setFocus(true);
                }}>Show impact ({new Set(affected.map(item => item.component_id)).size})</button>
                {affected.map(item => <div key={item.component_id}>
                  <strong>{pathOf(item).length > 2 ? "Indirect" : "Direct"}</strong>
                  <div>{pathOf(item).map((id, position) => <span key={id}>{position > 0 && " → "}
                    <button className="explore-link" onClick={() => {clearFilters(); setMode("blockers"); chooseNode(id);}}>{names.get(id) ?? "Unavailable"}</button>
                  </span>)}</div>
                  <p>{item.explanation}</p>
                  {item.activity && <p>Activity · {item.activity}</p>}
                  {item.resolution_condition && <p>Resolution · {item.resolution_condition}</p>}
                  {item.owner && <small>{item.severity} · {item.owner}</small>}
                </div>)}
              </div>;
            })}
          </div>}
          {questions.size > 0 && <div className="architecture-sources"><strong>Clarification questions</strong>{[...questions].map(([id, text]) => <button className="explore-link" key={id} onClick={() => onQuestion(id)}>{text}</button>)}</div>}
          </>}
        </aside>
      </div>
    </div>
  );
}
