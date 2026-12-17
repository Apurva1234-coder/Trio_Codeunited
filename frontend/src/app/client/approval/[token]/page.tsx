"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Check, Layers3, LoaderCircle } from "lucide-react";
import { getPublicApproval, submitPublicApproval, type PublicApproval } from "@/lib/api";

export default function ClientApprovalPage() {
  return <Suspense fallback={<main className="public-shell"><div className="public-card">Loading project scope…</div></main>}><ApprovalContent /></Suspense>;
}

function ApprovalContent() {
  const { token } = useParams<{ token: string }>();
  const [brief, setBrief] = useState<PublicApproval | null>(null);
  const [name, setName] = useState("");
  const [comment, setComment] = useState("");
  const [decision, setDecision] = useState<"approved" | "changes_requested">("approved");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => { getPublicApproval(token).then(setBrief).catch((reason: Error) => setError(reason.message)).finally(() => setLoading(false)); }, [token]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await submitPublicApproval(token, { client_name: name, decision, comment }, crypto.randomUUID());
      setSubmitted(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your decision could not be saved.");
    } finally { setBusy(false); }
  }

  if (loading) return <main className="public-shell"><div className="public-card">Loading the project scope…</div></main>;
  if (error && !brief) return <main className="public-shell"><div className="public-card"><Brand /><h1>This review link is unavailable</h1><p>{error}</p></div></main>;
  if (submitted) return <main className="public-shell"><div className="public-card"><Brand /><div className="public-success"><Check size={24} /></div><h1>{decision === "approved" ? "Scope approval recorded" : "Change request recorded"}</h1><p>The project team can see your decision and will follow up as needed.</p></div></main>;
  if (!brief) return null;
  return <main className="public-shell"><form className="public-card approval-card" onSubmit={submit}>
    <Brand /><span className="public-kicker">PROJECT SCOPE REVIEW</span><h1>{brief.project_name}</h1><p>Review the current project scope. Your decision is recorded against this specific version.</p>
    {error && <div className="public-error" role="alert">{error}</div>}
    <section className="approval-section"><h2>Project overview</h2><p>{brief.overview || "To be confirmed."}</p></section>
    <section className="approval-section"><h2>Reviewed project brief</h2><pre className="approval-brief-text">{brief.edited_text}</pre></section>
    <section className="approval-section"><h2>Requirements</h2>{brief.requirements.map((item) => <article className="approval-item" key={item.id}><strong>{item.title}</strong><span className={`approval-status status-${item.status}`}>{item.status.replaceAll("_", " ")}</span>{item.description && <p>{item.description}</p>}{item.evidence.map((evidence, index) => <blockquote key={`${item.id}-evidence-${index}`}>“{evidence.quote}”</blockquote>)}{item.review_state === "required" && <small>Needs project team review</small>}</article>)}</section>
    <section className="approval-section"><h2>Deliverables</h2>{brief.deliverables.length ? <ul>{brief.deliverables.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul> : <p>To be confirmed.</p>}</section>
    {brief.proposed_components.length > 0 && <section className="approval-section"><h2>Proposed system components</h2><p className="public-help">These are planning suggestions for the project team, not choices you need to make.</p>{brief.proposed_components.map((item) => <article className="approval-item" key={`${item.label}-${item.status}`}><strong>{item.label}</strong><span className="approval-status">{item.status}</span><p>{item.description}</p></article>)}</section>}
    {brief.unresolved_decisions.length > 0 && <section className="approval-section"><h2>Still to be decided</h2><ul>{brief.unresolved_decisions.map((item) => <li key={item}>{item}</li>)}</ul></section>}
    <label className="public-input-label">Your name<input required value={name} onChange={(event) => setName(event.target.value)} maxLength={160} /></label>
    <label className="public-input-label">Comment or requested changes<textarea rows={3} value={comment} onChange={(event) => setComment(event.target.value)} maxLength={4000} /></label>
    <div className="approval-actions"><button type="button" className="public-secondary" onClick={() => setDecision("changes_requested")} aria-pressed={decision === "changes_requested"}>Request changes</button><button type="button" className="public-approve" onClick={() => setDecision("approved")} aria-pressed={decision === "approved"}>Approve this scope</button></div>
    <button className="public-submit" disabled={busy}>{busy ? <LoaderCircle className="spin" size={17} /> : null}{busy ? "Saving decision…" : decision === "approved" ? "Confirm approval" : "Send change request"}</button>
    <small className="public-footnote">Approval applies to this reviewed version. Later project changes may require another review.</small>
  </form></main>;
}

function Brand() { return <div className="public-brand"><span><Layers3 size={19} /></span><strong>BriefReady</strong></div>; }
