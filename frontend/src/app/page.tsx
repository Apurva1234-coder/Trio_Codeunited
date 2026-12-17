"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import {
  ArrowDownToLine,
  ArrowRight,
  BadgeCheck,
  BookOpenText,
  Check,
  ChevronDown,
  CircleHelp,
  Clipboard,
  FileText,
  FolderKanban,
  Layers3,
  LoaderCircle,
  Menu,
  MessageSquareText,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import {
  analyzeProject,
  createProject,
  getProjectSources,
  getProjectArchitecture,
  listProjects,
  updateBrief,
  updateArchitectureComponent,
  updateRequirement,
  updateQuestion,
  type Brief,
  type Project,
  type ProjectGraph,
  type Requirement,
  type Source,
} from "@/lib/api";

const ArchitectureGraph = dynamic(() => import("@/components/ArchitectureGraph"), { ssr: false });

type Tab = "brief" | "requirements" | "architecture" | "questions" | "source";
type Status = "confirmed" | "unclear" | "missing";

const statusLabels: Record<Status, string> = {
  confirmed: "Confirmed",
  unclear: "Unclear",
  missing: "Missing",
};

export default function Home() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectName, setProjectName] = useState("");
  const [sourceText, setSourceText] = useState("");
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [originalSource, setOriginalSource] = useState("");
  const [projectSources, setProjectSources] = useState<Source[]>([]);
  const [architecture, setArchitecture] = useState<ProjectGraph | null>(null);
  const [sourceRange, setSourceRange] = useState<[number, number] | null>(null);
  const [briefEdits, setBriefEdits] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("brief");
  const [filter, setFilter] = useState<Status | "all">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  function startNewProject() {
    setBrief(null);
    setActiveProject(null);
    setProjectName("");
    setSourceText("");
    setOriginalSource("");
    setProjectSources([]);
    setArchitecture(null);
    setBriefEdits(null);
    setError("");
    setNotice("");
    setMobileNav(false);
  }

  useEffect(() => {
    listProjects()
      .then((items) => {
        setProjects(items);
        setApiOnline(true);
      })
      .catch(() => setApiOnline(false));
  }, []);

  const counts = useMemo(() => {
    const all = brief?.requirements ?? [];
    return {
      confirmed: all.filter((item) => item.status === "confirmed").length,
      unclear: all.filter((item) => item.status === "unclear").length,
      missing: all.filter((item) => item.status === "missing").length,
    };
  }, [brief]);

  const filteredRequirements = useMemo(
    () => (brief?.requirements ?? []).filter((item) => filter === "all" || item.status === filter),
    [brief, filter],
  );

  async function handleAnalyze(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const project = activeProject ?? await createProject(projectName.trim());
      if (!activeProject) {
        setActiveProject(project);
        setProjects((current) => [project, ...current]);
      }
      const result = await analyzeProject(project.id, sourceText);
      setActiveProject(result.project);
      setBrief(result.brief);
      setBriefEdits(result.brief.edited_text ?? null);
      const [sources, graph] = await Promise.all([getProjectSources(project.id), getProjectArchitecture(project.id)]);
      setProjectSources(sources);
      setArchitecture(graph);
      setOriginalSource(sources.find((source) => source.id === result.source_id)?.original_text ?? sourceText);
      setSourceRange(null);
      setTab("brief");
      setApiOnline(true);
      setNotice(result.cache_hit ? "Loaded a verified cached analysis." : "Analysis complete. Review the evidence before sharing the brief.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn't analyze this request.");
      setApiOnline(true);
    } finally {
      setBusy(false);
    }
  }

  async function openProject(project: Project) {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/api/v1/projects/${project.id}/brief`);
      if (!response.ok) throw new Error("This project has no completed analysis yet.");
      const [loadedBrief, sources, graph] = await Promise.all([response.json(), getProjectSources(project.id), getProjectArchitecture(project.id)]);
      setActiveProject(project);
      setBrief(loadedBrief);
      setBriefEdits(loadedBrief.edited_text ?? null);
      setProjectSources(sources);
      setArchitecture(graph);
      setOriginalSource(sources.at(-1)?.original_text ?? "");
      setSourceRange(null);
      setProjectName(project.name);
      setTab("brief");
      setMobileNav(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to open this project.");
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      setNotice(`${label} copied to clipboard.`);
    } catch {
      setError("Clipboard access was blocked by your browser. Select and copy the text instead.");
    }
  }

  async function saveRequirement(id: string, patch: Partial<Pick<Requirement, "title" | "status">>) {
    try {
      const updated = await updateRequirement(id, patch);
      setBrief((current) => current ? {
        ...current,
        requirements: current.requirements.map((item) => item.id === id ? updated : item),
      } : current);
      if (activeProject) setArchitecture(await getProjectArchitecture(activeProject.id));
      setNotice("Requirement updated.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this requirement.");
    }
  }

  async function reviewComponent(id: string, status: "approved" | "rejected") {
    try {
      setArchitecture(await updateArchitectureComponent(id, { status }));
      setNotice(status === "approved" ? "Architecture proposal approved." : "Architecture proposal rejected.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this architecture review.");
    }
  }

  async function saveQuestion(id: string, patch: { text?: string; why_it_matters?: string; priority?: string; active?: boolean; position?: number }) {
    try {
      const result = await updateQuestion(id, patch);
      setBrief((current) => current ? { ...current, open_questions: result.questions } : current);
      setNotice(patch.active === false ? "Question removed from the draft." : "Question draft updated.");
      if (activeProject) setActiveProject({ ...activeProject, state_revision: result.project_revision });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this question.");
    }
  }

  async function saveBriefEdits() {
    if (!activeProject || briefEdits === null) return;
    try {
      const saved = await updateBrief(activeProject.id, briefEdits);
      setBrief(saved);
      setNotice("Brief edits saved to this project.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save brief edits.");
    }
  }

  const briefText = useMemo(() => brief ? [
    `# ${activeProject?.name ?? (projectName || "Project brief")}`,
    "",
    "## Overview",
    brief.overview || "To be confirmed.",
    "",
    "## Objective",
    brief.objective || "To be confirmed.",
    "",
    "## Confirmed requirements",
    ...brief.requirements.filter((r) => r.status === "confirmed").map((r) => `- ${r.title}${r.description ? ` — ${r.description}` : ""}`),
    "",
    "## Deliverables",
    ...(brief.deliverables.length ? brief.deliverables.map((item) => `- [ ] ${item}`) : ["- To be confirmed"]),
    "",
    "## Open decisions",
    ...brief.requirements.filter((r) => r.status !== "confirmed").map((r) => `- ${r.title} (${statusLabels[r.status]})`),
    "",
    "## Clarification questions",
    ...brief.open_questions.map((q) => `- ${q.text}`),
    "",
    brief.completion_note,
  ].join("\n") : "", [brief, activeProject?.name, projectName]);

  return (
    <main className="app-shell">
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="brand-lockup">
          <div className="brand-mark"><Layers3 size={19} strokeWidth={2.2} /></div>
          <div><span className="brand-name">briefready</span><span className="brand-caption">PROJECT CLARITY</span></div>
          <button className="icon-button mobile-close" aria-label="Close navigation" onClick={() => setMobileNav(false)}><X size={18} /></button>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <button className="nav-item nav-active" onClick={startNewProject}>
          <Plus size={16} /><span>New project brief</span><span className="nav-shortcut">N</span>
        </button>
        <div className="project-heading"><span>RECENT PROJECTS</span><span className="project-count">{projects.length}</span></div>
        <div className="project-list">
          {projects.map((project) => (
            <button key={project.id} className={`project-link ${activeProject?.id === project.id ? "project-link-active" : ""}`} onClick={() => openProject(project)}>
              <FolderKanban size={15} /><span>{project.name}</span>
            </button>
          ))}
          {!projects.length && <p className="sidebar-empty">Your briefs will appear here.</p>}
        </div>
        <div className="sidebar-bottom">
          <div className="privacy-note"><ShieldCheck size={15} /><span>Your source stays attached to its project.</span></div>
          <div className="profile-row"><div className="avatar">A</div><div className="profile-copy"><strong>Local workspace</strong><span>Personal account</span></div><ChevronDown size={15} /></div>
        </div>
      </aside>

      <section className="main-column">
        <header className="topbar">
          <button className="icon-button menu-button" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Menu size={19} /></button>
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{activeProject?.name ?? "New project"}</strong></div>
          <div className="topbar-right"><span className={`connection ${apiOnline === false ? "connection-offline" : ""}`}><span />{apiOnline === false ? "API offline" : "Private workspace"}</span><div className="help-wrap"><button className="help-button" aria-label="Help" aria-expanded={helpOpen} onClick={() => setHelpOpen(!helpOpen)}><CircleHelp size={17} /></button>{helpOpen && <div className="help-popover"><strong>How BriefReady works</strong><p>Paste the client’s original request. Review every finding against its source, then edit or copy your brief, checklist, and clarification questions.</p><button onClick={() => setHelpOpen(false)}>Got it <Check size={12} /></button></div>}</div></div>
        </header>

        <div className="content-wrap">
          {!brief ? (
            <div className="composer-layout">
              <div className="composer-main">
                <div className="eyebrow"><Sparkles size={14} /> REQUIREMENTS, WITH RECEIPTS</div>
                <h1>Turn client notes into<br /><span>a brief you can build from.</span></h1>
                <p className="intro-copy">Start with the conversation as it happened. BriefReady separates what’s clear from what still needs a decision, and keeps every finding tied to its source.</p>

                <form className="intake-card" onSubmit={handleAnalyze}>
                  <div className="field-heading"><label htmlFor="project-name">Project name</label><span>Required</span></div>
                  <input id="project-name" className="text-input" value={projectName} onChange={(e) => setProjectName(e.target.value)} placeholder="e.g. Northstar storefront" minLength={2} maxLength={160} required />
                  <div className="field-heading source-label"><label htmlFor="source-text">Client request</label><span>Paste a message, email, or project note</span></div>
                  <textarea id="source-text" value={sourceText} onChange={(e) => setSourceText(e.target.value)} placeholder={'“I need a modern online store for my handmade ceramics. I want people to browse products and pay online. I’m hoping to launch before the spring market. I’ll provide product photos, but I’m not sure how many pages we need yet.”'} minLength={20} maxLength={30000} required />
                  <div className="input-foot"><span>{sourceText.length.toLocaleString()} / 30,000 characters</span><span><ShieldCheck size={13} /> Original wording is preserved</span></div>
                  {error && <div className="alert alert-error" role="alert"><X size={15} />{error}</div>}
                  {notice && <div className="alert alert-success" role="status"><Check size={15} />{notice}</div>}
                  <div className="submit-row"><span className="submit-hint"><BadgeCheck size={15} /> Evidence is checked before it becomes a requirement.</span><button className="primary-button" type="submit" disabled={busy || sourceText.trim().length < 20 || projectName.trim().length < 2}>{busy ? <><LoaderCircle size={16} className="spin" /> Analyzing</> : <>Analyze request <ArrowRight size={16} /></>}</button></div>
                </form>
                {apiOnline === false && <div className="backend-hint"><span className="pulse-dot" /><div><strong>Connect your local API</strong><p>Start the FastAPI service on port 8000, then add a Gemini API key to the project’s <code>.env</code>.</p></div></div>}
              </div>
              <aside className="process-card">
                <div className="process-kicker">WHAT HAPPENS NEXT</div>
                <h2>Clarity, step by step.</h2>
                <div className="process-step"><div className="step-icon step-purple"><MessageSquareText size={17} /></div><div><strong>Read the request</strong><p>Semantic extraction finds deliverables, constraints, and open decisions.</p></div></div>
                <div className="step-connector" />
                <div className="process-step"><div className="step-icon step-green"><Search size={17} /></div><div><strong>Check every claim</strong><p>Quoted evidence is matched back to the original text.</p></div></div>
                <div className="step-connector" />
                <div className="process-step"><div className="step-icon step-amber"><BookOpenText size={17} /></div><div><strong>Build the brief</strong><p>Review requirements, questions, and a copy-ready project brief.</p></div></div>
                <div className="process-foot"><ShieldCheck size={15} /><span>AI suggests. You decide what’s final.</span></div>
              </aside>
            </div>
          ) : (
            <div className="results-view">
              {error && <div className="alert alert-error result-alert" role="alert"><X size={15} />{error}</div>}
              {notice && <div className="alert alert-success result-alert" role="status"><Check size={15} />{notice}</div>}
              <div className="result-heading">
                <div><div className="eyebrow"><Sparkles size={14} /> PROJECT ANALYSIS</div><h1>{activeProject?.name ?? projectName}</h1><p>Review the source-backed findings and resolve the open decisions.</p></div>
                <button className="secondary-button" onClick={startNewProject}><Plus size={15} /> New brief</button>
              </div>
              <div className="summary-strip">
                <div className="summary-label"><span className="summary-icon"><FileText size={16} /></span><span><strong>{brief.requirements.length}</strong><small>requirements found</small></span></div>
                <button className={`summary-stat status-confirmed ${filter === "confirmed" ? "summary-selected" : ""}`} onClick={() => {setTab("requirements"); setFilter(filter === "confirmed" ? "all" : "confirmed");}}><strong>{counts.confirmed}</strong><span>Confirmed</span></button>
                <button className={`summary-stat status-unclear ${filter === "unclear" ? "summary-selected" : ""}`} onClick={() => {setTab("requirements"); setFilter(filter === "unclear" ? "all" : "unclear");}}><strong>{counts.unclear}</strong><span>Unclear</span></button>
                <button className={`summary-stat status-missing ${filter === "missing" ? "summary-selected" : ""}`} onClick={() => {setTab("requirements"); setFilter(filter === "missing" ? "all" : "missing");}}><strong>{counts.missing}</strong><span>Missing</span></button>
                <div className="summary-last"><span className="live-dot" />Evidence checked</div>
              </div>
              <div className="results-tabs" role="tablist" aria-label="Project analysis views">
                <button role="tab" aria-selected={tab === "brief"} className={tab === "brief" ? "tab-active" : ""} onClick={() => setTab("brief")}><FileText size={15} />Project brief</button>
                <button role="tab" aria-selected={tab === "requirements"} className={tab === "requirements" ? "tab-active" : ""} onClick={() => setTab("requirements")}><Layers3 size={15} />Requirements <span>{brief.requirements.length}</span></button>
              <button role="tab" aria-selected={tab === "architecture"} className={tab === "architecture" ? "tab-active" : ""} onClick={() => setTab("architecture")}><Layers3 size={15} />Architecture <span>{architecture?.nodes.filter((node) => node.type === "component").length ?? 0}</span></button>
              <button role="tab" aria-selected={tab === "questions"} className={tab === "questions" ? "tab-active" : ""} onClick={() => setTab("questions")}><MessageSquareText size={15} />Questions <span>{brief.open_questions.length}</span></button>
              <button role="tab" aria-selected={tab === "source"} className={tab === "source" ? "tab-active" : ""} onClick={() => setTab("source")}><BookOpenText size={15} />Original request</button>
                <div className="tabs-spacer" />
                {tab === "brief" && <button className="copy-tab" onClick={() => copy(briefText, "Project brief")}><Clipboard size={14} />Copy brief</button>}
              </div>
              {tab === "brief" && <div className="brief-layout">
                <div className="brief-editor-card"><div className="editor-toolbar"><div><span className="editor-dot" /><span className="editor-dot" /><span className="editor-dot" /></div><span>EDITABLE BRIEF · MARKDOWN</span><button className="icon-button" aria-label="Copy project brief" onClick={() => copy(briefEdits ?? briefText, "Project brief")}><Clipboard size={15} /></button></div><textarea className="brief-editor" value={briefEdits ?? briefText} onChange={(event) => setBriefEdits(event.target.value)} aria-label="Edit generated project brief" />
                  <div className="brief-bottom"><span><ShieldCheck size={14} />Unresolved fields are clearly marked</span><div className="brief-actions">{briefEdits !== null && <button onClick={saveBriefEdits}><Check size={14} />Save edits</button>}<button onClick={() => copy(briefEdits ?? briefText, "Project brief")}><ArrowDownToLine size={14} />Copy as text</button></div></div>
                </div>
                <aside className="brief-side"><div className="side-card"><div className="side-card-title"><span className="side-icon"><BookOpenText size={15} /></span><strong>Deliverables checklist</strong></div><p>Items mentioned in the request.</p>{brief.deliverables.length ? <ul className="checklist">{brief.deliverables.map((item, index) => <li key={`${item}-${index}`}><span className="check-box" />{item}</li>)}</ul> : <div className="empty-inline">No deliverables identified. Add them after clarifying scope.</div>}<button className="text-action" onClick={() => copy(brief.deliverables.map((d) => `- [ ] ${d}`).join("\n") || "No deliverables identified yet.", "Deliverables checklist")}>Copy checklist <ArrowRight size={14} /></button></div>
                  <div className="side-card source-card"><div className="side-card-title"><span className="side-icon side-icon-green"><ShieldCheck size={15} /></span><strong>Evidence first</strong></div><p>Confirmed claims include exact quotations from the source. Review unclear items before sharing.</p><button className="text-action" onClick={() => setTab("requirements")}>Review evidence <ArrowRight size={14} /></button></div></aside>
              </div>}
              {tab === "requirements" && <div className="requirement-panel"><div className="panel-heading"><div><h2>Requirement review</h2><p>Select a finding to inspect its source evidence. You can edit the title or status.</p></div><label className="filter-select"><span className="sr-only">Filter requirements by status</span><select value={filter} onChange={(e) => setFilter(e.target.value as Status | "all")}><option value="all">All statuses</option><option value="confirmed">Confirmed</option><option value="unclear">Unclear</option><option value="missing">Missing</option></select><ChevronDown size={14} /></label></div>
                {brief.review_items.length > 0 && <div className="uncertainty-note" role="status"><strong>Analysis items requiring review</strong>{brief.review_items.map((item, index) => <p key={`${item.title}-${index}`}><b>{item.title}:</b> {item.reason}</p>)}</div>}
                <div className="requirement-list">{filteredRequirements.map((item) => <RequirementCard key={item.id} requirement={item} onSave={saveRequirement} onViewSource={(sourceId, start, end) => { const source = projectSources.find((candidate) => candidate.id === sourceId); if (source) setOriginalSource(source.original_text); setSourceRange([start, end]); setTab("source"); }} />)}{!filteredRequirements.length && <div className="empty-state"><Layers3 size={22} /><strong>No requirements in this filter</strong><span>Try another status or inspect the full list.</span></div>}</div>
              </div>}
              {tab === "architecture" && <div className="architecture-panel"><div className="panel-heading"><div><h2>Proposed project architecture</h2><p>Logical components are derived from verified requirements. Select a node to inspect its links and unresolved blockers.</p></div></div>{architecture ? <ArchitectureGraph graph={architecture} onReview={reviewComponent} /> : <div className="graph-empty">Loading project architecture…</div>}</div>}
              {tab === "questions" && <div className="question-panel"><div className="panel-heading"><div><h2>Clarification questions</h2><p>Review a short, prioritized draft in everyday client language.</p></div><button className="secondary-button" onClick={() => copy(brief.open_questions.map((q, i) => `${i + 1}. ${q.text}`).join("\n"), "Clarification questions")}><Clipboard size={14} />Copy questions</button></div><div className="question-list">{brief.open_questions.map((question, index) => <QuestionCard key={question.id} question={question} index={index} count={brief.open_questions.length} onSave={saveQuestion} onCopy={() => copy(question.text, "Question")} />)}{!brief.open_questions.length && <div className="empty-state"><Check size={22} /><strong>No clarification questions yet</strong><span>There are no unresolved requirements in this analysis.</span></div>}</div></div>}
              {tab === "source" && <div className="source-review"><div className="panel-heading"><div><h2>Original client request</h2><p>Preserved as submitted. Evidence excerpts link back to this source.</p></div><button className="secondary-button" onClick={() => copy(originalSource, "Original request")}><Clipboard size={14} />Copy source</button></div><div className="source-document"><div className="source-document-top"><span><span className="source-type-dot" />PASTED TEXT</span><span>{originalSource.length.toLocaleString()} characters · preserved</span></div><pre>{sourceRange ? <><span>{originalSource.slice(0, sourceRange[0])}</span><mark className="source-highlight">{originalSource.slice(sourceRange[0], sourceRange[1])}</mark><span>{originalSource.slice(sourceRange[1])}</span></> : originalSource}</pre></div></div>}
              <div className="result-footnote"><ShieldCheck size={14} /><span>BriefReady can organize evidence, but the freelancer makes the final scope decisions.</span><span className="footnote-spacer" /><span>Analysis is saved to this project</span></div>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

function QuestionCard({ question, index, count, onSave, onCopy }: { question: import("@/lib/api").Question; index: number; count: number; onSave: (id: string, patch: { text?: string; why_it_matters?: string; priority?: string; active?: boolean; position?: number }) => Promise<void>; onCopy: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(question.text);
  const [why, setWhy] = useState(question.why_it_matters);
  const [priority, setPriority] = useState(question.priority);
  return <article className="question-card"><div className="question-index">{String(index + 1).padStart(2, "0")}</div><div className="question-body"><div className="question-meta"><span className={`priority priority-${question.priority}`}>{question.priority} priority</span><span>{question.related_requirement_ids.length} related decision{question.related_requirement_ids.length === 1 ? "" : "s"}</span>{question.manually_reviewed && <span>Edited</span>}</div>{editing ? <div className="question-edit"><textarea aria-label="Client-facing question" value={text} onChange={(event) => setText(event.target.value)} /><input aria-label="Why this question matters" value={why} onChange={(event) => setWhy(event.target.value)} /><label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value)}><option>critical</option><option>high</option><option>medium</option><option>low</option></select></label><div><button onClick={async () => { await onSave(question.id, { text, why_it_matters: why, priority }); setEditing(false); }}>Save question</button><button onClick={() => { setText(question.text); setWhy(question.why_it_matters); setPriority(question.priority); setEditing(false); }}>Cancel</button></div></div> : <><h3>{question.text}</h3>{question.why_it_matters && <p>{question.why_it_matters}</p>}{question.options.length > 0 && <div className="question-options">{question.options.map((option) => <span key={option.value}>{option.label}</span>)}</div>}{question.help_text && <p className="question-help">{question.help_text}</p>}<details className="question-intent"><summary>Internal intent</summary><p>{question.internal_intent}</p></details></>}</div><div className="question-actions"><button className="icon-button" aria-label="Copy question" onClick={onCopy}><Clipboard size={15} /></button>{!editing && <button className="icon-button" aria-label="Edit question" onClick={() => setEditing(true)}>Edit</button>}{index > 0 && <button className="icon-button" aria-label="Move question up" onClick={() => onSave(question.id, { position: index - 1 })}>↑</button>}{index < count - 1 && <button className="icon-button" aria-label="Move question down" onClick={() => onSave(question.id, { position: index + 1 })}>↓</button>}<button className="icon-button" aria-label="Remove question" onClick={() => onSave(question.id, { active: false })}>Remove</button></div></article>;
}

function RequirementCard({ requirement, onSave, onViewSource }: { requirement: Requirement; onSave: (id: string, patch: Partial<Pick<Requirement, "title" | "status">>) => Promise<void>; onViewSource: (sourceId: string, start: number, end: number) => void }) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(requirement.title);
  const [expanded, setExpanded] = useState(requirement.status !== "missing");
  return (
    <article className="requirement-card">
      <div className="requirement-top"><div className="requirement-main"><span className={`status-pill status-pill-${requirement.status}`}><span />{statusLabels[requirement.status]}</span><span className="category-label">{requirement.category}</span><span className={`importance importance-${requirement.importance}`}>{requirement.importance} importance</span></div><button className="icon-button evidence-toggle" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? <ChevronDown size={16} /> : <ArrowRight size={15} />}</button></div>
      <div className="requirement-title-row">{editing ? <input className="edit-title" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Requirement title" /> : <h3>{requirement.title}</h3>}<div className="requirement-actions">{editing ? <><button className="save-inline" onClick={async () => { await onSave(requirement.id, { title }); setEditing(false); }}>Save</button><button className="cancel-inline" onClick={() => { setTitle(requirement.title); setEditing(false); }}>Cancel</button></> : <button className="edit-link" onClick={() => setEditing(true)}>Edit</button>}</div></div>
      {(requirement.disposition === "excluded" || requirement.review_state === "required") && <p className="uncertainty-note">{requirement.review_state === "required" ? `Scope conflict requires review. ${requirement.conflicts.join(" ")}` : "Explicitly excluded from project scope."}</p>}
      {requirement.description && <p className="requirement-description">{requirement.description}</p>}
      {expanded && <div className="evidence-area">{requirement.evidence.length ? requirement.evidence.map((evidence, index) => <blockquote className="evidence-quote" key={`${evidence.source_id}-${evidence.start_offset}-${index}`}><div><ShieldCheck size={14} /><span>VERIFIED SOURCE EXCERPT</span><span className="quote-offset">Characters {evidence.start_offset}–{evidence.end_offset}</span></div><p>“{evidence.quote}”</p><button className="source-link" onClick={() => onViewSource(evidence.source_id, evidence.start_offset, evidence.end_offset)}>View in original request <ArrowRight size={12} /></button></blockquote>) : <div className="missing-evidence"><CircleHelp size={14} /><span>No supporting quote. This is listed as a missing decision, not a confirmed fact.</span></div>}{requirement.uncertainty_reason && <p className="uncertainty-note">{requirement.uncertainty_reason}</p>}<div className="status-edit"><label htmlFor={`status-${requirement.id}`}>Classification</label><select id={`status-${requirement.id}`} value={requirement.status} onChange={(e) => onSave(requirement.id, { status: e.target.value as Status })}><option value="confirmed">Confirmed</option><option value="unclear">Unclear</option><option value="missing">Missing</option></select></div></div>}
    </article>
  );
}
