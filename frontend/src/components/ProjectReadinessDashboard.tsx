"use client";

import { ChevronDown, Info } from "lucide-react";
import type { Brief, ProjectGraph, Readiness } from "@/lib/api";

export const readable = (value: string) => value.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());
export const percentage = (value: number | null | undefined) => value == null ? "Unassessed" : value + "%";
const clamp = (value: number) => Math.max(0, Math.min(100, value));
type Blocker = { explanation: string; component_id?: string; requirement_id?: string | null; root_id?: string; root_component_id?: string | null; dependency_path?: string[] };

export function groupBlockers(items: Blocker[]) {
  const groups = new Map<string, { explanations: Set<string>; components: Set<string>; requirements: Set<string>; paths: Set<string> }>();
  for (const item of items) {
    const key = item.root_id || (item.requirement_id ? "requirement:" + item.requirement_id + ":" + item.explanation.trim().toLowerCase() : "reason:" + (item.root_component_id ?? item.component_id ?? "") + ":" + item.explanation.trim().toLowerCase());
    const group = groups.get(key) ?? { explanations: new Set<string>(), components: new Set<string>(), requirements: new Set<string>(), paths: new Set<string>() };
    group.explanations.add(item.explanation);
    if (item.component_id) group.components.add(item.component_id);
    if (item.requirement_id) group.requirements.add(item.requirement_id);
    if (item.dependency_path?.length) group.paths.add(item.dependency_path.join(" → "));
    groups.set(key, group);
  }
  return Array.from(groups.entries());
}

export function BlockerList({ items, graph, brief, onRequirement }: { items: Blocker[]; graph: ProjectGraph | null; brief: Brief; onRequirement: (id: string) => void }) {
  const name = (id: string) => graph?.nodes.find(node => node.id === id)?.label ?? id;
  return <ul className="refined-blocker-list">{groupBlockers(items).map(([key, group]) => <li key={key}>
    {Array.from(group.explanations).map(reason => <p key={reason}>{reason}</p>)}
    {!!group.components.size && <small>Affected components · {Array.from(group.components).map(name).join(", ")}</small>}
    {Array.from(group.requirements).map(id => <button className="refined-link" key={id} onClick={() => onRequirement(id)}>{brief.requirements.find(item => item.id === id)?.title ?? id}</button>)}
    {Array.from(group.paths).map(path => <small key={path}>Dependency path · {path.split(" → ").map(name).join(" → ")}</small>)}
  </li>)}</ul>;
}

function Progress({ value, label }: { value: number | null | undefined; label: string }) {
  return <div className="refined-progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value == null ? undefined : clamp(value)}>
    <span style={{width: (value == null ? 0 : clamp(value)) + "%"}} />
  </div>;
}

type Props = { brief: Brief; readiness: Readiness; graph: ProjectGraph | null; counts: Record<"confirmed" | "unclear" | "missing", number>; onFilter: (status: "confirmed" | "unclear" | "missing" | "all") => void; onRequirement: (id: string) => void; onQuestion: (id: string) => void };

export default function ProjectReadinessDashboard({ brief, readiness, graph, counts, onFilter, onRequirement, onQuestion }: Props) {
  const scores = readiness.scores;
  const overall = scores?.overall;
  const conflicting = brief.requirements.filter(item => item.disposition === "conflicting").length;
  const verified = brief.requirements.some(item => item.evidence?.some(evidence => evidence.verified));
  const coverage = brief.discovery_coverage;
  const name = (id: string) => graph?.nodes.find(node => node.id === id)?.label ?? id;
  return <section className="project-readiness" aria-label="Project readiness">
    <div className="readiness-overview">
      <div className="readiness-main">
        <div className="readiness-ring" style={{background: "conic-gradient(var(--ready-accent) " + (overall == null ? 0 : clamp(overall)) + "%, #39302d 0)"}}>
          <div><strong>{overall == null ? "—" : overall + "%"}</strong></div>
        </div>
        <div><h2>Project readiness</h2><span>{overall == null ? "Unassessed" : "Overall module readiness"}</span></div>
      </div>
      <div className="readiness-stats" aria-label="Requirement statistics">
        <button onClick={() => onFilter("all")}><strong>{brief.requirements.length}</strong><span>Total</span></button>
        {(["confirmed", "unclear", "missing"] as const).map(status => <button key={status} className={"stat-" + status} onClick={() => onFilter(status)}><strong>{counts[status]}</strong><span>{readable(status)}</span></button>)}
        {conflicting > 0 && <button className="stat-missing" onClick={() => onFilter("all")}><strong>{conflicting}</strong><span>Conflicting</span></button>}
      </div>
    </div>
    <div className="readiness-metrics">
      <div><div className="metric-label"><span>Modules assessed</span><b>{scores ? scores.assessed_count + "/" + scores.module_count : "Unavailable"}</b></div><Progress label="Modules assessed" value={scores?.module_count ? 100 * scores.assessed_count / scores.module_count : null} /></div>
      <div><div className="metric-label"><span>Known requirements resolved</span><b>{percentage(readiness.requirement_completeness)}</b></div><Progress label="Known requirements resolved" value={readiness.requirement_completeness} /></div>
    </div>
    <div className="readiness-statuses"><span className={verified ? "status-verified" : ""}>{verified ? "Evidence checked" : "No verified excerpts"}</span>
      <span>{readiness.unresolved_decisions.length} pending decisions</span><span>{readiness.critical_blockers.length} component blockers</span><span>Scope · {readable(readiness.current_scope_approval)}</span></div>
    <details className="readiness-expand"><summary><ChevronDown size={16} /> Detailed readiness</summary>
      <div className="readiness-expanded">
        <div className="readiness-section-title"><h3>Module readiness</h3><details className="method-info"><summary aria-label="Scoring methodology" title="Scoring methodology"><Info size={16} /></summary><p>Module scores use resolved requirement weight and developer approval. Pending approval halves the score. Conditional or undecided applicability caps it at 50%. Blocked modules score zero. Unassessed modules are excluded from the average.</p></details></div>
        {scores?.modules.length ? <div className="module-rows">{scores.modules.map(module => {
          const node = graph?.nodes.find(item => item.id === module.id);
          const requirements = (node?.source_requirement_ids ?? []).map(id => brief.requirements.find(item => item.id === id)).filter(item => item && item.status !== "confirmed");
          const decisions = brief.open_questions.filter(question => question.related_requirement_ids?.some(id => node?.source_requirement_ids?.includes(id)));
          const blockers = readiness.critical_blockers.filter(item => item.component_id === module.id);
          const dependencies = graph?.edges.filter(edge => edge.blocking && edge.target === module.id) ?? [];
          return <details className="module-row" key={module.id}><summary><strong>{module.label}</strong><span className="module-state">{readable(module.status)}</span><b>{percentage(module.score)}</b><ChevronDown size={14} /></summary>
            <Progress label={module.label + " readiness"} value={module.score} />
            <div className="module-detail"><p>Resolved weight · {module.resolved_weight}/{module.total_weight}</p><p>Developer approval · {module.approved ? "Approved" : "Pending"}</p>
              {node?.review_status && <p>Developer review · {readable(node.review_status)}</p>}
              {node?.applicability && <p>Applicability · {readable(node.applicability)}</p>}
              {!!requirements.length && <div><b>Unresolved requirements</b>{requirements.map(item => item && <button className="refined-link" key={item.id} onClick={() => onRequirement(item.id)}>{item.title} · {readable(item.status)}</button>)}</div>}
              {!!decisions.length && <div><b>Related questions</b>{decisions.map(item => <button className="refined-link" key={item.id} onClick={() => onQuestion(item.id)}>{item.text}</button>)}</div>}
              {!!dependencies.length && <div><b>Blocking dependencies</b>{dependencies.map(edge => <p key={edge.id}>{name(edge.source)} · {edge.explanation}</p>)}</div>}
              {!!blockers.length && <div><b>Component blockers</b><BlockerList items={blockers} graph={graph} brief={brief} onRequirement={onRequirement} /></div>}
              {Array.from(new Set(module.reasons.map(reason => reason.trim()).filter(Boolean))).map(reason => <p key={reason}>{reason}</p>)}
            </div>
          </details>;
        })}</div> : <p>No module scores available.</p>}
        <div className="coverage-grid">
          <div><h3>Requirement resolution</h3><p>{percentage(readiness.requirement_completeness)} of known requirements resolved</p>
            {readiness.category_readiness.map(item => <p key={item.category}>{readable(item.category)} · {percentage(item.completeness)}</p>)}</div>
          <div><h3>Workflow coverage</h3><p>{percentage(readiness.workflow_coverage)} · {readiness.reviewed_workflow_count}/{readiness.workflow_count} reviewed</p></div>
          <div><h3>Discovery coverage</h3>{coverage && coverage.summary.assessed_dimensions > 0 ? <>
            <p>{coverage.summary.assessed_dimensions} dimensions assessed · {coverage.summary.understood ?? 0} understood · {coverage.summary.open_gaps ?? 0} open areas</p>
            <p>Open areas are for review and do not automatically become requirements.</p>
            {!!coverage.gaps.length && <details><summary>Inspect coverage gaps</summary>{coverage.gaps.map(gap => <article className="coverage-gap" key={gap.id}><b>{gap.dimension_label}</b><small>{gap.capability_label} · {readable(gap.owner)}</small><p>{gap.reason}</p>
              {gap.requirement_ids?.map(id => <button className="refined-link" key={id} onClick={() => onRequirement(id)}>{brief.requirements.find(item => item.id === id)?.title ?? id}</button>)}</article>)}</details>}
          </> : <p>Not assessed</p>}</div>
        </div>
      </div>
    </details>
  </section>;
}
