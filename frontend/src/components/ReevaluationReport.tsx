"use client";

import { ArrowRight, ChevronDown } from "lucide-react";
import type { Brief, ProjectGraph, Reevaluation } from "@/lib/api";
import { BlockerList, groupBlockers, percentage, readable } from "./ProjectReadinessDashboard";

type RequirementSnapshot = { title: string; status: string; review?: string; disposition?: string };
type ComponentSnapshot = { label: string; readiness_status?: string; status?: string };
type EdgeSnapshot = { source?: string; target?: string; type?: string };
type EdgeChange = { id: string; before?: EdgeSnapshot | null; after?: EdgeSnapshot | null };

function requirementCategory(before: RequirementSnapshot | null, after: RequirementSnapshot | null) {
  if (after?.disposition === "conflicting" && before?.disposition !== "conflicting") return "New conflicts";
  if (after?.status === "confirmed" && before && before.status !== "confirmed") return "Resolved uncertainties";
  if (after?.status === "confirmed" && !before) return "Newly confirmed";
  if (after?.status === "missing" && !before) return "Newly discovered missing";
  return "Modified requirements";
}

function signedChange(before: number | null, after: number | null) {
  if (before == null || after == null) return "Change unavailable";
  const difference = Math.round((after - before) * 10) / 10;
  return (difference > 0 ? "+" : difference < 0 ? "−" : "") + Math.abs(difference) + " percentage points";
}

function requirementStatus(item: RequirementSnapshot | null) {
  if (!item) return "New";
  return [readable(item.status), item.disposition === "conflicting" ? "Conflicting" : null, item.review === "required" ? "Review required" : null].filter(Boolean).join(" · ");
}

export default function ReevaluationReport({ report, brief, graph, currentReadiness, onRequirement }: { report: Reevaluation; brief: Brief; graph: ProjectGraph | null; currentReadiness: number | null; onRequirement: (id: string) => void }) {
  const before = report.previous_readiness;
  const after = currentReadiness ?? report.updated_readiness;
  const hasLaterAssessment = currentReadiness != null && currentReadiness !== report.updated_readiness;
  const categories = new Map<string, Reevaluation["requirements"]>();
  for (const item of report.requirements) {
    const category = requirementCategory(item.before, item.after);
    categories.set(category, [...(categories.get(category) ?? []), item]);
  }
  const edgeChanges = report.relationships as EdgeChange[];
  const componentName = (id: string) => graph?.nodes.find(node => node.id === id)?.label ?? report.components.find(item => item.id === id)?.after?.label ?? report.components.find(item => item.id === id)?.before?.label ?? id;
  const edgeLabel = (edge?: EdgeSnapshot | null) => edge ? [edge.source ? componentName(edge.source) : null, edge.type ? readable(edge.type) : null, edge.target ? componentName(edge.target) : null].filter(Boolean).join(" → ") : "None";
  const blockerGroups = [
    { label: "Resolved", items: report.resolved_blockers, tone: "resolved" },
    { label: "New", items: report.new_blockers, tone: "new" },
    { label: "Remaining", items: report.current_blockers, tone: "remaining" },
  ];
  const change = before == null || after == null ? "unknown" : after > before ? "positive" : after < before ? "negative" : "unchanged";
  return <section className="reevaluation-report" aria-label="Latest reevaluation">
    <div className="reevaluation-top"><div><span className="report-kicker">Latest reevaluation</span><h2>Readiness comparison</h2></div>
      <div className="report-comparison"><div><small>Previous</small><strong>{percentage(before)}</strong></div><ArrowRight size={19} /><div><small>{hasLaterAssessment ? "Current" : "Updated"}</small><strong>{percentage(after)}</strong></div></div>
      <span className={"report-delta " + change}>{signedChange(before, after)}</span>
    </div>
    {hasLaterAssessment && <p>The latest saved analysis recorded {percentage(report.updated_readiness)}. The details below describe that analysis; the comparison includes subsequent project changes.</p>}
    <div className="report-blocker-stats">{blockerGroups.map(group => <div className={group.tone} key={group.label}><b>{group.items.length}</b> {group.label} blockers</div>)}</div>
    <details className="report-details"><summary><ChevronDown size={16} /> Assessment changes</summary>
      <div className="report-sections">
        <section><h3>Requirement changes</h3>
          {categories.size ? Array.from(categories).map(([category, items]) => <div className="report-group" key={category}><h4>{category} · {items.length}</h4>
            {items.map(item => <div className="report-line" key={item.id}><button className="refined-link" onClick={() => onRequirement(item.id)}>{item.after?.title ?? item.before?.title}</button>
              <small>{requirementStatus(item.before)} → {item.after ? requirementStatus(item.after) : "Removed"}</small></div>)}</div>) : <p>No requirement changes recorded.</p>}
        </section>
        <section><h3>Architecture impact</h3><p>{report.components.length} changed components · {edgeChanges.length} changed relationships</p>
          {report.components.map(item => {
            const previous = item.before as ComponentSnapshot | null;
            const updated = item.after as ComponentSnapshot | null;
            return <div className="report-line" key={item.id}><b>{updated?.label ?? previous?.label}</b>
              {(previous?.readiness_status || updated?.readiness_status) && <small>{previous?.readiness_status ? readable(previous.readiness_status) : "New"} → {updated?.readiness_status ? readable(updated.readiness_status) : "Removed"}</small>}</div>;
          })}
          {edgeChanges.map(item => <div className="report-line" key={item.id}><small>{edgeLabel(item.before)} → {edgeLabel(item.after)}</small></div>)}
        </section>
        <section><h3>Module readiness changes</h3>{report.modules.length ? report.modules.map(item => <div className="report-line" key={item.id}>
          <b>{item.after?.label ?? item.before?.label}</b><small>{percentage(item.before?.score)} → {percentage(item.after?.score)} · {signedChange(item.before?.score ?? null, item.after?.score ?? null)}</small>
          {Array.from(new Set(item.after?.reasons ?? [])).map(reason => <p key={reason}>{reason}</p>)}
          {graph?.nodes.find(node => node.id === item.id)?.source_requirement_ids?.map(id => report.requirements.find(change => change.id === id)).filter(change => change !== undefined).map(change => change && <small key={change.id}>Changed supporting requirement · {change.after?.title ?? change.before?.title} · {requirementStatus(change.before)} → {change.after ? requirementStatus(change.after) : "Removed"}</small>)}
        </div>) : <p>No module changes recorded.</p>}</section>
        <section><h3>Blocker details</h3>{blockerGroups.map(group => <div className="report-group" key={group.label}><h4>{group.label} · {group.items.length} records, {groupBlockers(group.items).length} groups</h4>
          {group.items.length ? <BlockerList items={group.items} brief={brief} graph={graph} onRequirement={onRequirement} /> : <p>None recorded.</p>}</div>)}</section>
      </div>
    </details>
  </section>;
}
