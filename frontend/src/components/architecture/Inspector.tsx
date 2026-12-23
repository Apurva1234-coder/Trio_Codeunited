import type { Evidence, Requirement, Source } from "@/lib/api";
import { References } from "../MediaInput";
import { relation, type Link } from "./Relationship";
import type { Index } from "./graph";

export type TraceProps = {
  project: string;
  requirements: Requirement[];
  sources: Source[];
  onEvidence: (source: Source, range: [number,number] | null) => void;
};

function evidenceRange(source: Source, item: Evidence): [number,number] | null {
  const {start_offset: start, end_offset: end} = item;
  const text = Array.from(source.original_text);
  if (start >= 0 && end <= text.length && start < end && text.slice(start,end).join("") === item.quote) return [start,end];
  const offset = source.original_text.indexOf(item.quote);
  if (!item.quote || offset < 0 || offset !== source.original_text.lastIndexOf(item.quote)) return null;
  const actual = Array.from(source.original_text.slice(0,offset)).length;
  return [actual, actual + Array.from(item.quote).length];
}

export function Inspector({index, id, select, inspect, project, sources, requirements, onEvidence}: TraceProps & {
  index: Index; id: string; select: (id: string) => void; inspect: (id: string) => void;
}) {
  const node = index.nodes.get(id)!;
  const supporting = new Map(requirements.map(item => [item.id, item]));
  const records = new Map(sources.map(source => [source.id, source]));
  const quotes = [...(node.evidence ?? []), ...node.source_requirement_ids.flatMap(key => supporting.get(key)?.evidence ?? [])];
  const evidence = new Map(quotes.map(item => [JSON.stringify([item.source_id,item.start_offset,item.end_offset,item.quote]), item]));
  const incoming = index.incoming.get(id) ?? [];
  const outgoing = index.outgoing.get(id) ?? [];
  const reference = (key: string) => index.nodes.has(key)
    ? <button className="explore-link" onClick={() => select(key)}>{index.nodes.get(key)?.label}</button>
    : <span>{supporting.get(key)?.title ?? "Reference unavailable"}</span>;
  function section(label: string, links: Link[]) {
    if (!links.length) return null;
    return <section><strong>{label} ({links.length})</strong>
      {links.map(edge => <div key={edge.id}>
        {reference(edge.source === id ? edge.target : edge.source)}
        <button className="explore-link" onClick={() => inspect(edge.id)}>
          {index.nodes.get(edge.source)?.label} · {relation(edge).label} → {index.nodes.get(edge.target)?.label}
        </button>
        <p>{edge.explanation}</p>
      </div>)}
    </section>;
  }
  return <div className="module-trace">
    <small>{node.category?.replaceAll("_"," ") ?? node.type} · {node.provenance} · {node.status.replaceAll("_"," ")}</small>
    {section("Depends on", incoming.filter(edge => edge.type === "depends_on"))}
    {section("Required by", outgoing.filter(edge => edge.type === "depends_on"))}
    {section("Supporting capabilities", incoming.filter(edge => edge.source_type === "capability"))}
    {section("Other relationships", [...outgoing, ...incoming.filter(edge => edge.source_type !== "capability")].filter(edge => edge.type !== "depends_on"))}
    {node.type !== "requirement" && node.source_requirement_ids.length > 0 && <section>
      <strong>Related requirements</strong>
      {node.source_requirement_ids.map(key => <div key={key}>{reference(key)}</div>)}
    </section>}
    {evidence.size > 0 && <section><strong>Source evidence</strong>
      {[...evidence].map(([key,item]) => {
        const source = records.get(item.source_id);
        const range = source && evidenceRange(source,item);
        return <div key={key}>
          <blockquote>“{item.quote}”</blockquote>
          {source ? <>
            <button className="explore-link" onClick={() => onEvidence(source,range ?? null)}>
              {range ? "View excerpt" : "View full source · location unavailable"}
            </button>
            {range && <References project={project} source={source} range={range} />}
          </> : <small>Source unavailable · {item.source_id}</small>}
        </div>;
      })}
    </section>}
  </div>;
}
