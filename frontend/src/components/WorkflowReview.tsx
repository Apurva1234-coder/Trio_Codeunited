"use client";

import { useState } from "react";
import { ArrowRight, Check, CircleCheck, ClipboardList, GitBranch, Pencil, Workflow as WorkflowIcon, X } from "lucide-react";
import type { Brief, Workflow, WorkflowPatch } from "@/lib/api";

type Props = {
  workflows: Workflow[];
  goals: Brief["goals"];
  onSave: (id: string, patch: WorkflowPatch) => Promise<boolean>;
  onViewSource: (sourceId: string, start: number, end: number) => void;
};

const detailLabels = {
  required_information: "Information needed",
  business_rules: "Business rules",
  state_transitions: "State changes",
  recovery_paths: "Recovery paths",
  acceptance_criteria: "Acceptance criteria",
};
type DetailKey = keyof typeof detailLabels;
const detailKeys = Object.keys(detailLabels) as DetailKey[];
const lines = (value: string) => value.split("\n").map((item) => item.trim()).filter(Boolean);
const detailDraft = (workflow: Workflow) => Object.fromEntries(detailKeys.map((key) => [key, (workflow[key] ?? []).join("\n")])) as Record<DetailKey, string>;

export default function WorkflowReview({ workflows, goals, onSave, onViewSource }: Props) {
  const [view, setView] = useState<"diagram" | "details">("diagram");
  return <section className="workflow-review">
    <div className="panel-heading"><div><h2>User workflows</h2><p>Explore the journey or review its supporting details before approving it.</p></div></div>
    <div className="workflow-view-switch" role="group" aria-label="Workflow view">
      <button type="button" aria-pressed={view === "diagram"} onClick={() => setView("diagram")}><WorkflowIcon size={17} />Diagram</button>
      <button type="button" aria-pressed={view === "details"} onClick={() => setView("details")}><ClipboardList size={17} aria-hidden="true" />Text details</button>
    </div>
    <div className="workflow-review-list">{workflows.map((workflow) => <WorkflowReviewCard key={workflow.id} workflow={workflow} goals={goals} view={view} onSave={onSave} onViewSource={onViewSource} onDetails={() => setView("details")} />)}</div>
    {!workflows.length && <div className="empty-state"><GitBranch size={22} /><strong>No user workflows identified</strong><span>Journeys will appear here when the request describes how people use the product.</span></div>}
  </section>;
}

function WorkflowReviewCard({ workflow, goals, view, onSave, onViewSource, onDetails }: Omit<Props, "workflows"> & {
  workflow: Workflow; view: "diagram" | "details"; onDetails: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [steps, setSteps] = useState(workflow.steps.join("\n"));
  const [failures, setFailures] = useState(workflow.failure_scenarios.join("\n"));
  const [details, setDetails] = useState(() => detailDraft(workflow));
  const [saving, setSaving] = useState(false);
  const goalsForWorkflow = goals.filter((goal) => workflow.related_goal_ids.includes(goal.id));
  const status = workflow.review_state === "accepted" ? "Approved" : workflow.review_state === "rejected" ? "Excluded" : "Review required";
  function resetDraft() {
    setSteps(workflow.steps.join("\n")); setFailures(workflow.failure_scenarios.join("\n")); setDetails(detailDraft(workflow)); setEditing(false);
  }
  async function save(patch: WorkflowPatch, close = false) {
    setSaving(true);
    try { if (await onSave(workflow.id, patch) && close) setEditing(false); } finally { setSaving(false); }
  }
  return <article className="workflow-review-card">
    <header className="workflow-review-header">
      <span className="workflow-review-icon"><GitBranch size={20} /></span>
      <div className="workflow-review-heading"><div className="workflow-review-meta"><span className={`workflow-status status-${workflow.review_state}`}>{status}</span><span>{workflow.related_requirement_ids.length} linked requirements</span></div>
        <h3>{workflow.actor}: {workflow.goal}</h3></div>
    </header>
    {editing ? <div className="workflow-review-editor">
      <label>Steps <small>One step per line</small><textarea aria-label="Workflow steps" rows={5} value={steps} onChange={(event) => setSteps(event.target.value)} /></label>
      <label>Possible user-facing problems <small>One per line</small><textarea aria-label="Workflow failure scenarios" rows={3} value={failures} onChange={(event) => setFailures(event.target.value)} /></label>
      <details><summary>Other behavior details</summary>{detailKeys.map((key) => <label key={key}>{detailLabels[key]}<textarea aria-label={key.replaceAll("_", " ")} rows={2} value={details[key]} onChange={(event) => setDetails((current) => ({ ...current, [key]: event.target.value }))} /></label>)}</details>
      <div className="workflow-review-actions"><button className="workflow-action primary" disabled={saving || !lines(steps).length} onClick={() => save({ steps: lines(steps), failure_scenarios: lines(failures), ...Object.fromEntries(detailKeys.map((key) => [key, lines(details[key])])) }, true)}>Save workflow</button><button className="workflow-action" onClick={resetDraft}>Cancel</button></div>
    </div> : view === "diagram" ? <div className="workflow-diagram">
      <div className="workflow-section-label"><WorkflowIcon size={15} />Journey flow</div>
      <ol className="workflow-flow" aria-label="Journey steps" tabIndex={0}>
        {workflow.trigger && <li className="flow-endpoint"><span>Start</span><p>{workflow.trigger}</p></li>}
        {workflow.steps.map((step, index) => <li className="flow-step" key={`${index}-${step}`}><span className="flow-number">{String(index + 1).padStart(2, "0")}</span><p>{step}</p></li>)}
        {workflow.expected_outcome && <li className="flow-endpoint flow-outcome"><span>Outcome</span><p>{workflow.expected_outcome}</p></li>}
      </ol>
      {!workflow.steps.length && <p className="workflow-muted">No steps have been recorded yet.</p>}
      {workflow.steps.length > 3 && <p className="workflow-scroll-hint">On wider screens, scroll horizontally to explore the full journey.</p>}
      {(workflow.alternatives.length > 0 || workflow.failure_scenarios.length > 0) && <div className="workflow-path-note"><GitBranch size={16} /><span>Other paths and possible problems are available in Details.</span><button onClick={onDetails}>View details <ArrowRight size={14} /></button></div>}
    </div> : <div className="workflow-review-details">
      {goalsForWorkflow.map((goal) => <div className="workflow-context" key={goal.id}><span>Supports goal</span><p>{goal.description}</p></div>)}
      <div className="workflow-facts">
        {workflow.trigger && <Fact title="Starts when" items={[workflow.trigger]} />}
        <Fact title="Preconditions" items={workflow.preconditions} />
      </div>
      <div className="workflow-section-label"><ClipboardList size={15} />Steps</div>
      <ol className="workflow-detail-steps">{workflow.steps.map((step, index) => <li key={`${index}-${step}`}><span>{index + 1}</span>{step}</li>)}</ol>
      <div className="workflow-facts">
        <Fact title="Expected outcome" items={workflow.expected_outcome ? [workflow.expected_outcome] : []} />
        <Fact title="Other paths" items={workflow.alternatives} />
        <Fact title="Possible problems" items={workflow.failure_scenarios} />
      </div>
      {detailKeys.some((key) => (workflow[key] ?? []).length > 0) && <details className="workflow-extra"><summary>Detailed behavior and decisions</summary><div className="workflow-facts">{detailKeys.map((key) => <Fact key={key} title={detailLabels[key]} items={workflow[key] ?? []} />)}</div></details>}
      {workflow.uncertainty_reason && <p className="workflow-path-note">{workflow.uncertainty_reason}</p>}
      {workflow.evidence.length > 0 && <div className="workflow-evidence"><div className="workflow-section-label">Source evidence</div>{workflow.evidence.map((evidence, index) => <blockquote key={`${evidence.source_id}-${index}`}><p>“{evidence.quote}”</p><button onClick={() => onViewSource(evidence.source_id, evidence.start_offset, evidence.end_offset)}>View source <ArrowRight size={14} /></button></blockquote>)}</div>}
    </div>}
    {!editing && <footer className="workflow-review-actions">
      <button className="workflow-action" disabled={saving} onClick={() => { resetDraft(); setEditing(true); }}><Pencil size={15} />Edit steps</button>
      <span className="workflow-action-spacer" />
      {workflow.review_state === "required" ? <><button className="workflow-action" disabled={saving} onClick={() => save({ review_state: "rejected" })}><X size={15} />Exclude</button><button className="workflow-action primary" disabled={saving} onClick={() => save({ review_state: "accepted" })}><Check size={16} />Approve</button></> : <button className="workflow-action" disabled={saving} onClick={() => save({ review_state: "required" })}><CircleCheck size={15} />Return to review</button>}
    </footer>}
  </article>;
}

function Fact({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return <div className="workflow-fact"><strong>{title}</strong><ul>{items.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul></div>;
}
