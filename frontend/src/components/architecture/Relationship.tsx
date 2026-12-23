import { BaseEdge, getSmoothStepPath, type Edge, type EdgeProps } from "@xyflow/react";
import { pair, type Highlight } from "./graph";
import type { ProjectGraph } from "@/lib/api";

export type Link = ProjectGraph["edges"][number];
const styles: Record<string, [string, string, string]> = {
  depends_on: ["Required by", "#f6b18e", ""],
  optional_depends_on: ["Optionally used by", "#95c8ff", "8 5"],
  conditional_on: ["May be required by", "#ffd475", "2 4"],
  integrates_with: ["Integrates with", "#c7abff", "10 4 2 4"],
  communicates_with: ["Communicates with", "#c7abff", "10 4 2 4"],
  reads_from: ["Reads from", "#95c8ff", "5 3"],
  writes_to: ["Writes to", "#80ddbd", ""],
  blocks: ["Blocks", "#ff807a", ""],
  enables: ["Enables", "#80ddbd", "6 3"],
  requires: ["Required for", "#ffd475", "9 3"],
  conflicts: ["Conflicts with", "#ffa6cd", "3 4"],
};

export function relation(link: Link) {
  const [label, color, dash] = styles[link.type] ?? [link.type.replaceAll("_", " "), "#cfc2bc", ""];
  return {label, color: link.blocking ? "#ff807a" : color, dash};
}

type Connection = Edge<{link: Link; lane: number}>;
function RelationshipEdge(props: EdgeProps<Connection>) {
  const {sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data} = props;
  const {link, lane} = data!;
  const gap = lane * 32;
  const [route, middleX, middleY] = getSmoothStepPath({
    sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
    borderRadius: 12, offset: 18, centerX: (sourceX + targetX) / 2 + gap,
  });
  const parallel = lane !== 0 && targetX > sourceX + 40;
  const labelY = parallel ? (sourceY + targetY) / 2 + gap : middleY;
  const labelX = parallel ? (sourceX + targetX) / 2 : middleX;
  const path = parallel
    ? `M${sourceX},${sourceY} C${sourceX+30},${sourceY} ${sourceX+25},${labelY} ${labelX},${labelY} S${targetX-30},${targetY} ${targetX},${targetY}`
    : route;
  return <g>
    <title>{link.explanation}</title>
    <BaseEdge id={props.id} path={path} markerEnd={props.markerEnd} style={props.style} interactionWidth={22} />
    <g className="relation-tag" transform={`translate(${labelX},${labelY})`}>
      <rect x={-62} y={-11} width={124} height={22} rx={6} stroke={String(props.style?.stroke)} />
      <text textAnchor="middle" y={4}>{relation(link).label}</text>
    </g>
  </g>;
}

export const edgeTypes = {relationship: RelationshipEdge};

export function connections(links: Link[], names: Map<string,string>, selected: string | null, paths: Map<string, Highlight>, originals: Map<string, Link>): Edge[] {
  const totals = new Map<string, number>();
  const used = new Map<string, number>();
  const key = (link: Link) => JSON.stringify([link.source, link.target].sort());
  for (const link of links) totals.set(key(link), (totals.get(key(link)) ?? 0) + 1);
  return links.map(link => {
    const actual = originals.get(link.id) ?? link;
    const pairKey = key(link);
    const index = used.get(pairKey) ?? 0;
    used.set(pairKey, index + 1);
    const {label, color, dash} = relation(link);
    const highlight = paths.get(link.id) ?? paths.get(pair(link.source, link.target));
    const active = selected === link.id;
    const stroke = active ? "#fff" : link.blocking ? color : highlight === "upstream" ? "#7dccff" : highlight === "downstream" ? "#84eabb" : color;
    return {
      id: link.id, type: "relationship", source: link.source, target: link.target,
      data: {link, lane: index - (totals.get(pairKey)! - 1) / 2},
      ariaLabel: [names.get(actual.source), label, names.get(actual.target), link.explanation].join(" "),
      focusable: true, selectable: true,
      style: {stroke, opacity: paths.size && !highlight ? 0.42 : 1, strokeDasharray: dash, strokeWidth: active || highlight ? 4 : link.blocking ? 3 : 2},
      markerEnd: {type:"arrowclosed" as const, color: stroke, width: 16, height: 16},
    };
  });
}

export function RelationshipInfo({link, names, select}: {
  link: Link; names: Map<string,string>; select: (id: string) => void;
}) {
  return <section className="relation-info">
    <h3>Relationship</h3>
    <button onClick={() => select(link.source)}>{names.get(link.source)}</button>
    <strong>{relation(link).label} →</strong>
    <button onClick={() => select(link.target)}>{names.get(link.target)}</button>
    <p>{link.explanation}</p>
    {link.dependency_details?.kind && <small>{link.dependency_details.kind} · {link.dependency_details.applicability ?? "applicable"}</small>}
    {link.dependency_details?.evidence?.map(item => <div key={item.requirement_id}>
      <button onClick={() => select(item.requirement_id)}>{names.get(item.requirement_id) ?? "Supporting requirement"}</button>
      {item.evidence.filter(e => e.verified).map((e, index) => <p key={index}>“{e.quote}”</p>)}
    </div>)}
    {link.dependency_details?.relationship_evidence?.filter(e => e.verified).map((e, index) =>
      <p key={index}>“{e.quote}”</p>)}
    <small>{link.blocking ? "Blocking relationship" : "No explicit blocking flag"}</small>
  </section>;
}
