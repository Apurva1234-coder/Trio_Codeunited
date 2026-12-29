"use client";

import { useEffect, useState } from "react";
import { AlertCircle, ArrowRight, ChevronDown } from "lucide-react";
import { getDecisionConflicts, reviewDecisionConflict, type DecisionConflict } from "@/lib/api";
import styles from "./DecisionReview.module.css";

type ReviewAction = "previous" | "incoming" | "revised" | "request_client" | "defer";

export default function DecisionReview({ projectId, refreshKey, onChanged, onCount }: {
  projectId: string; refreshKey: number; onChanged: () => void; onCount: (count: number | null) => void;
}) {
  const [data, setData] = useState<{ revision: number; conflicts: DecisionConflict[] } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  useEffect(() => {
    let active = true;
    onCount(null);
    void getDecisionConflicts(projectId).then(result => { if (active) { setData(result); setError(""); } })
      .catch(() => { if (active) { setData(null); setError("Unable to load conflicts. Please retry"); } });
    return () => { active = false; };
  }, [projectId, refreshKey, onCount, retry]);
  useEffect(() => {
    if (data) onCount(data.conflicts.filter(c => c.status === "open").length);
  }, [data, onCount]);
  async function act(id: string, action: ReviewAction) {
    if (!data || busy) return;
    setBusy(true); setError("");
    try {
      await reviewDecisionConflict(projectId, id, data.revision, action, drafts[id] ?? "");
      setData(await getDecisionConflicts(projectId));
      onChanged();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to review conflict."); }
    finally { setBusy(false); }
  }
  const open = data?.conflicts.filter(c => c.status === "open") ?? [];
  return <section className={"project-readiness " + styles.section} aria-label="Conflict review">
    <h2>Conflict review</h2>
    {error && <div><p role="alert">{error}</p><button className="secondary-button" disabled={busy}
      onClick={() => { setError(""); setData(null); setRetry(value => value + 1); }}>Retry</button></div>}
    {!data && !error && <p role="status">Loading conflict reviews…</p>}
    {data && !open.length && <p>No open conflicts to review.</p>}
    <div className={styles.list}>{open.map(c => <ConflictCard key={c.id} conflict={c} busy={busy}
      draft={drafts[c.id] ?? ""} onDraft={text => setDrafts(current => ({ ...current, [c.id]: text }))}
      onAction={action => void act(c.id, action)} />)}</div>
  </section>;
}

function ConflictCard({ conflict: c, busy, draft, onDraft, onAction }: {
  conflict: DecisionConflict; busy: boolean; draft: string; onDraft: (text: string) => void;
  onAction: (action: ReviewAction) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = "conflict-details-" + c.id;
  return <article className={styles.card}>
    <header className={styles.header}>
      <AlertCircle size={17} className={styles.icon} aria-hidden="true" />
      <h3>{c.title}</h3><span className={styles.status}>{c.status}</span>
    </header>
    <div className={styles.compare}>
      <div className={styles.box}><strong>Earlier</strong><p>{c.details.previous_text ?? "Statement unavailable in this record."}</p></div>
      <ArrowRight size={16} className={styles.arrow} aria-hidden="true" />
      <div className={styles.box + " " + styles.newer}><strong>New</strong><p>{c.details.incoming_text ?? "Statement unavailable in this record."}</p></div>
    </div>
    {c.summary && <p className={styles.explanation}>{c.summary}</p>}
    <div className={styles.actions}>
      {c.owner !== "developer" && <button className="secondary-button" disabled={busy} onClick={() => onAction("request_client")}>Ask client</button>}
      <button className="secondary-button" disabled={busy} onClick={() => onAction("defer")}>Review later</button>
      <button className={"secondary-button " + styles.detailsButton} aria-expanded={expanded} aria-controls={detailsId}
        onClick={() => setExpanded(value => !value)}>Details <ChevronDown size={15} aria-hidden="true" /></button>
    </div>
    <div id={detailsId} className={styles.expand} data-open={expanded} inert={!expanded} aria-hidden={!expanded}>
      <div className={styles.expandInner}><div className={styles.detailContent}>
        {([
          { label: "Original source evidence", evidence: c.details.previous_evidence },
          { label: "New source evidence", evidence: c.details.incoming_evidence },
        ]).map(item => <div className={styles.detailGroup} key={item.label}>
          <strong>{item.label}</strong>
          {item.evidence?.length ? item.evidence.map((e, i) => <blockquote key={e.source_id + i}>{e.quote}</blockquote>) : <p>No source evidence recorded.</p>}
        </div>)}
        <div className={styles.detailGroup}><strong>Responsible stakeholder</strong><p>{c.owner}</p></div>
        <div className={styles.detailGroup}><strong>Affected requirement</strong><p>{c.requirement_id}</p></div>
        {!!c.impact?.component_paths?.length && <div className={styles.detailGroup}>
          <strong>Affected components</strong>
          <ul>{c.impact.component_paths.map(p => <li key={p.id}>{p.label}{p.path?.length ? " · " + p.path.join(" → ") : ""}</li>)}</ul>
        </div>}
        {!!c.impact?.workflow_ids?.length && <div className={styles.detailGroup}><strong>Affected workflows</strong><p>{c.impact.workflow_ids.join(", ")}</p></div>}
        {!!c.impact?.question_ids?.length && <div className={styles.detailGroup}><strong>Affected questions</strong><p>{c.impact.question_ids.join(", ")}</p></div>}
        {!!c.impact?.capability_ids?.length && <div className={styles.detailGroup}><strong>Affected capabilities</strong><p>{c.impact.capability_ids.join(", ")}</p></div>}
        {c.details.category && <div className={styles.detailGroup}><strong>Category</strong><p>{c.details.category}</p></div>}
        {c.owner === "developer" && c.details.previous_text && <div className={styles.resolution}>
          <button className="secondary-button" disabled={busy} onClick={() => onAction("previous")}>Keep earlier</button>
          <button className="secondary-button" disabled={busy} onClick={() => onAction("incoming")}>Accept newer</button>
          <label>Revised requirement <textarea value={draft} onChange={e => onDraft(e.target.value)} /></label>
          <button className="secondary-button" disabled={busy || !draft.trim()} onClick={() => onAction("revised")}>Save revision</button>
        </div>}
      </div></div>
    </div>
  </article>;
}
