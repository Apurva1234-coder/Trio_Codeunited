import { BaseEdge, getSmoothStepPath, type Edge, type EdgeProps } from "@xyflow/react";
import { pair, type Highlight } from "./graph";
import type { ProjectGraph } from "@/lib/api";
import { CARD_HEIGHT, CARD_WIDTH } from "./visualLayout";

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

type Connection = Edge<{link: Link; lane: number; vertical?: boolean; gutter?: number}>;
function RelationshipEdge(props: EdgeProps<Connection>) {
  const {sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data} = props;
  const {link, lane, vertical, gutter} = data!;
  const gap = lane * 32;
  const [route, middleX, middleY] = getSmoothStepPath({
    sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition,
    borderRadius: 12, offset: 18, centerX: (sourceX + targetX) / 2 + gap,
    centerY: (sourceY + targetY) / 2 + (vertical ? gap : 0),
  });
  const parallel = !vertical && lane !== 0 && targetX > sourceX + 40;
  const labelY = parallel ? (sourceY + targetY) / 2 + gap : middleY;
  const labelX = gutter !== undefined ? (sourceX + gutter) / 2 : parallel ? (sourceX + targetX) / 2 : middleX;
  const tagY = gutter !== undefined ? sourceY + 18 : labelY;
  const path = vertical && gutter !== undefined
    ? `M${sourceX},${sourceY} L${sourceX},${sourceY + 18} L${gutter},${sourceY + 18} L${gutter},${targetY - 18} L${targetX},${targetY - 18} L${targetX},${targetY}`
    : parallel
    ? `M${sourceX},${sourceY} C${sourceX+30},${sourceY} ${sourceX+25},${labelY} ${labelX},${labelY} S${targetX-30},${targetY} ${targetX},${targetY}`
    : route;
  const label = relation(link).label;
  const tagWidth = Math.max(52, label.length * 6.5 + 16);
  return <g>
    <title>{link.explanation}</title>
    <BaseEdge id={props.id} path={path} markerEnd={props.markerEnd} style={props.style} interactionWidth={22} />
    <g className="relation-tag" transform={`translate(${labelX},${tagY})`}>
      <rect x={-tagWidth / 2} y={-11} width={tagWidth} height={22} rx={6} stroke={String(props.style?.stroke)} />
      <text textAnchor="middle" y={4}>{label}</text>
    </g>
  </g>;
}

export const edgeTypes = {relationship: RelationshipEdge};

export function connections(links: Link[], names: Map<string,string>, selected: string | null, paths: Map<string, Highlight>, originals: Map<string, Link>, positions?: Map<string, {x: number; y: number}>, reviewed = new Set<string>()): Edge[] {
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
    const source = positions?.get(link.source);
    const target = positions?.get(link.target);
    const sameRow = source && target && source.y === target.y;
    const forward = source && target && source.x < target.x;
    const verified = Boolean(actual.dependency_details?.relationship_evidence?.some(e => e.verified)
      || actual.dependency_details?.evidence?.some(row => row.evidence.some(e => e.verified)));
    const confirmed = verified && reviewed.has(actual.source) && reviewed.has(actual.target)
      && actual.dependency_details?.applicability !== "conditional"
      && !["optional_depends_on", "conditional_on"].includes(actual.type);
    const longLink = source && target && Math.abs(target.y - source.y) > CARD_HEIGHT * 2;
    const width = positions ? Math.max(0, ...[...positions.values()].map(p => p.x + CARD_WIDTH)) : 0;
    const gutter = longLink ? (source.x + target.x < width ? 8 : width + 12) : undefined;
    return {
      id: link.id, type: "relationship", source: link.source, target: link.target,
      sourceHandle: sameRow ? (forward ? "right-source" : "left-source") : undefined,
      targetHandle: sameRow ? (forward ? "left-target" : "right-target") : undefined,
      data: {link, lane: index - (totals.get(pairKey)! - 1) / 2, vertical: true, gutter},
      ariaLabel: [names.get(actual.source), label, names.get(actual.target), link.explanation].join(" "),
      focusable: true, selectable: true,
      style: {stroke, opacity: paths.size && !highlight ? 0.42 : 1,
        strokeDasharray: positions ? (confirmed ? "" : "7 5") : dash,
        strokeWidth: active || highlight ? 4 : link.blocking ? 3 : 2.5},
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
