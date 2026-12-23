import type { ProjectGraph } from "@/lib/api";
import type { Link } from "./Relationship";

export type Scope = "Direct" | "Upstream" | "Downstream" | "Connected" | "Impact";
export type Highlight = "selected" | "upstream" | "downstream" | "connected" | "impact" | "muted";

export function indexGraph(graph: ProjectGraph) {
  const incoming = new Map<string, Link[]>();
  const outgoing = new Map<string, Link[]>();
  for (const edge of graph.edges) {
    if (!incoming.has(edge.target)) incoming.set(edge.target, []);
    if (!outgoing.has(edge.source)) outgoing.set(edge.source, []);
    incoming.get(edge.target)!.push(edge);
    outgoing.get(edge.source)!.push(edge);
  }
  return {incoming, outgoing, nodes: new Map(graph.nodes.map(node => [node.id, node]))};
}

export type Index = ReturnType<typeof indexGraph>;
export type Blocker = ProjectGraph["blockers"][number];
export const rootOf = (blocker: Blocker) => blocker.requirement_id ?? blocker.root_component_id;
export const pathOf = (blocker: Blocker) => [...new Set([...(blocker.requirement_id ? [blocker.requirement_id] : []), ...blocker.dependency_path, blocker.component_id])];

export function trace(index: Index, start: string | null, scope: Scope, blockers: Blocker[]) {
  const nodes = new Map<string, Highlight>();
  const links = new Map<string, Highlight>();
  if (!start || !index.nodes.has(start)) return {nodes, links};
  nodes.set(start, "selected");
  if (scope === "Impact") {
    for (const blocker of blockers.filter(item => rootOf(item) === start)) {
      const path = pathOf(blocker);
      for (const id of path) if (id !== start) nodes.set(id, "impact");
      path.slice(1).forEach((id, position) => links.set(pair(path[position], id), "impact"));
    }
    return {nodes, links};
  }
  const queue = [start];
  for (let head = 0; head < queue.length; head++) {
    const current = queue[head];
    for (const direction of ["upstream", "downstream"] as const) {
      if (scope === "Upstream" && direction === "downstream" || scope === "Downstream" && direction === "upstream") continue;
      const incoming = direction === "upstream";
      for (const edge of (incoming ? index.incoming : index.outgoing).get(current) ?? []) {
        const next = incoming ? edge.source : edge.target;
        if (!index.nodes.has(next)) continue;
        if (scope !== "Connected" && scope !== "Direct" && !["depends_on", "requires"].includes(edge.type)) continue;
        const role = scope === "Connected" && current !== start ? "connected" : direction;
        if (!links.has(edge.id)) links.set(edge.id, role);
        if (!nodes.has(next)) {
          nodes.set(next, role);
          if (scope !== "Direct") queue.push(next);
        }
      }
    }
  }
  return {nodes, links};
}

export const pair = (source: string, target: string) => JSON.stringify([source,target]);

type Node = ProjectGraph["nodes"][number];
export type DisplayItem = Node & {members?: Node[]};
export const initialFilters = {status:"", review:"", relationship:"", entity:"", blocking:""};
export type Filters = typeof initialFilters;
export function projectView(base: {nodes: Node[]; edges: Link[]}, filters: Filters, blockers: Blocker[], collapsed: Set<string>) {
  const affected = new Set(blockers.map(item => item.component_id));
  let nodes = base.nodes.filter(node =>
    (!filters.status || (node.readiness_status ?? node.status) === filters.status) &&
    (!filters.review || node.review_status === filters.review) &&
    (!filters.entity || node.type === filters.entity) &&
    (!filters.blocking || (filters.blocking === "affected" ? affected.has(node.id) || node.readiness_status === "blocked" : blockers.some(item => rootOf(item) === node.id))));
  const ids = new Set(nodes.map(node => node.id));
  const links = base.edges.filter(edge => ids.has(edge.source) && ids.has(edge.target) &&
    (!filters.relationship || edge.type === filters.relationship));
  if (filters.relationship) {
    const connected = new Set(links.flatMap(edge => [edge.source,edge.target]));
    nodes = nodes.filter(node => connected.has(node.id));
  }
  const groups = new Map<string, Node[]>();
  const membership = new Map<string,string>();
  for (const node of nodes) {
    if (node.type !== "component" || !node.category) continue;
    if (!groups.has(node.category)) groups.set(node.category, []);
    groups.get(node.category)!.push(node);
    if (collapsed.has(node.category)) membership.set(node.id, "group:" + node.category);
  }
  const items: DisplayItem[] = nodes.filter(node => !membership.has(node.id));
  for (const [category, members] of groups) {
    if (!collapsed.has(category)) continue;
    items.push({id:"group:" + category, category, label:category.replaceAll("_"," ") + " (" + members.length + ")",
      members, type:"component", status:"", description:"Select to expand this group", provenance:"", source_requirement_ids:[]});
  }
  const edges = links.flatMap(edge => {
    const source = membership.get(edge.source) ?? edge.source;
    const target = membership.get(edge.target) ?? edge.target;
    return source === target && membership.has(edge.source) ? [] : [{...edge,source,target}];
  });
  return {nodes:items, edges, groups, originals:new Map(links.map(link => [link.id,link]))};
}

export function traceNeighborhood(graph: ProjectGraph, focus: string | null, expanded: Set<string>, limit: number) {
  if (!focus) return {ids: undefined, truncated: false};
  const ids = new Set([focus]);
  let truncated = false;
  for (const source of [focus, ...expanded]) {
    if (!ids.has(source)) continue;
    const links = graph.edges.filter(edge => edge.source === source || edge.target === source);
    if (links.length > limit) truncated = true;
    for (const edge of links.slice(0, limit)) {
      if (edge.source === source) ids.add(edge.target);
      if (edge.target === source) ids.add(edge.source);
    }
  }
  return {ids, truncated};
}

export function defaultTraceFocus(graph: ProjectGraph) {
  const linked = new Set(graph.edges.flatMap(edge => [edge.source, edge.target]));
  return (graph.nodes.find(node => node.type === "requirement" && linked.has(node.id))
    ?? graph.nodes.find(node => node.type === "component") ?? graph.nodes[0])?.id ?? null;
}
