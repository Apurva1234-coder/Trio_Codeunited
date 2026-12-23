"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import WorkflowPreview from "@/components/WorkflowPreview";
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
  GitBranch,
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
  refreshProjectArchitecture,
  listProjects,
  updateBrief,
  updateArchitectureComponent,
  updateProjectCapability,
  updateRequirement,
  updateWorkflow,
  updateQuestion,
  createQuestionnaireLink,
  getQuestionnaireResponses,
  correctQuestionnaireTranslation,
  createApprovalLink,
  getProjectBrief,
  getProjectReadiness,
  getReevaluation,
  retrySupplementalDiscovery,
  type Reevaluation,
  revokeQuestionnaireLink,
  revokeApprovalLink,
  type Brief,
  type Project,
  type ProjectGraph,
  type Requirement,
  type Source,
  type Readiness,
  type Workflow,
  type WorkflowPatch,
  type QuestionnaireLanguage,
  type QuestionnaireResponse,
} from "@/lib/api";

import { MediaInput, type Attachment, prepare, selected, References } from "@/components/MediaInput";

const ArchitectureGraph = dynamic(() => import("@/components/ArchitectureGraph"), { ssr: false });

type Tab = "brief" | "requirements" | "workflows" | "architecture" | "questions" | "source";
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
  const [files, setFiles] = useState<Attachment[]>([]);
  const pending = files.some(item => !item.parts);
  const excerpts = selected(files);
  const length = [sourceText, ...excerpts.map(item => item.text)].filter(Boolean).join("\n\n").trim().length;
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [sourceId, setSourceId] = useState<string>();
  const [originalSource, setOriginalSource] = useState("");
  const [projectSources, setProjectSources] = useState<Source[]>([]);
  const [refreshEpoch] = useState(() => {
    let serial = 0;
    return {advance: () => ++serial, current: () => serial};
  });
  const [graphWarning, setGraphWarning] = useState("");
  const [architecture, setArchitecture] = useState<ProjectGraph | null>(null);
  const [sourceRange, setSourceRange] = useState<[number, number] | null>(null);
  const [briefEdits, setBriefEdits] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("brief");
  const [filter, setFilter] = useState<Status | "all">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [analysisIncomplete, setAnalysisIncomplete] = useState(false);
  const [apiOnline, setApiOnline] = useState<boolean | null>(null);
  const [mobileNav, setMobileNav] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [clientLink, setClientLink] = useState("");
  const [clientLinkId, setClientLinkId] = useState("");
  const [approvalLink, setApprovalLink] = useState("");
  const [approvalLinkId, setApprovalLinkId] = useState("");
  const [readiness, setReadiness] = useState<Readiness | null>(null);
  const [addingInformation, setAddingInformation] = useState(false);
  const [reevaluation, setReevaluation] = useState<Reevaluation | null>(null);
  const [questionnaireLanguage, setQuestionnaireLanguage] = useState<QuestionnaireLanguage>("en");
  const [questionnaireResponses, setQuestionnaireResponses] = useState<QuestionnaireResponse[]>([]);
  const [translationDrafts, setTranslationDrafts] = useState<Record<string, string>>({});

  function startNewProject() {
    setAddingInformation(false);
    setReevaluation(null);
    setBrief(null);
    setActiveProject(null);
    setProjectName("");
    setSourceText("");
    setFiles([]);
    setSourceId(undefined);
    setOriginalSource("");
    setProjectSources([]);
    refreshEpoch.advance();
    setArchitecture(null);
    setGraphWarning("");
    setBriefEdits(null);
    setClientLink("");
    setClientLinkId("");
    setApprovalLink("");
    setApprovalLinkId("");
    setReadiness(null);
    setQuestionnaireResponses([]);
    setTranslationDrafts({});
    setError("");
    setNotice("");
    setAnalysisIncomplete(false);
    setMobileNav(false);
  }

  useEffect(() => {
    void listProjects()
      .then((items) => {
        setProjects(items);
        setApiOnline(true);
      })
      .catch(() => setApiOnline(false));
  }, []);

  const activeProjectId = activeProject?.id;
  useEffect(() => {
    if (!activeProjectId) return;
    let cancelled = false;
    void getReevaluation(activeProjectId).then(report => {
      if (!cancelled) setReevaluation(current => current ?? report);
    }).catch(() => {});
    return () => { cancelled = true; };
  }, [activeProjectId]);
  useEffect(() => {
    if (!activeProjectId) return;
    let cancelled = false;
    async function refreshOnReturn() {
      if (document.visibilityState === "hidden") return;
      const epoch = refreshEpoch.advance();
      try {
        const [updatedBrief, responses, graph, currentReadiness, sources] = await Promise.all([
          getProjectBrief(activeProjectId!), getQuestionnaireResponses(activeProjectId!),
          getProjectArchitecture(activeProjectId!), getProjectReadiness(activeProjectId!), getProjectSources(activeProjectId!),
        ]);
        if (cancelled || epoch !== refreshEpoch.current()) return;
        setProjectSources(sources);
        setBrief(updatedBrief);
        setQuestionnaireResponses(responses);
        refreshEpoch.advance();
        setArchitecture(graph);
        setReadiness(currentReadiness);
        setGraphWarning("");
      } catch {
        if (!cancelled && epoch === refreshEpoch.current()) setGraphWarning("Refresh failed. Showing the last available architecture.");
      }
    }
    void getQuestionnaireResponses(activeProjectId).then((responses) => {
      if (!cancelled) setQuestionnaireResponses(responses);
    }).catch(() => {});
    window.addEventListener("focus", refreshOnReturn);
    document.addEventListener("visibilitychange", refreshOnReturn);
    return () => {
      cancelled = true;
      window.removeEventListener("focus", refreshOnReturn);
      document.removeEventListener("visibilitychange", refreshOnReturn);
    };
  }, [activeProjectId, refreshEpoch]);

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
      if (pending) {
        await prepare(project.id, files, setFiles);
        return;
      }
      const result = await analyzeProject(project.id, sourceText, excerpts);
      setReevaluation(result.reevaluation ?? null);
      const discoveryIncomplete = ["failed", "skipped_state_changed"].includes(result.gap_investigation?.status);
      setAnalysisIncomplete(discoveryIncomplete);
      setAddingInformation(false);
      setSourceText("");
      setFiles([]);
      setActiveProject(result.project);
      setBrief(result.brief);
      setBriefEdits(result.brief.edited_text ?? null);
      const [sources, graph] = await Promise.all([getProjectSources(project.id), getProjectArchitecture(project.id)]);
      setReadiness(await getProjectReadiness(project.id));
      setProjectSources(sources);
      refreshEpoch.advance();
      setArchitecture(graph);
      setGraphWarning("");
      setSourceId(result.source_id);
      setOriginalSource(sources.find((source) => source.id === result.source_id)?.original_text ?? sourceText);
      setSourceRange(null);
      setTab("brief");
      setApiOnline(true);
      setNotice(discoveryIncomplete
        ? "Initial analysis is saved, but deeper question discovery could not finish. Review these questions or retry the deeper pass."
        : result.cache_hit
          ? "Loaded a verified cached analysis."
          : "Analysis complete. Review the evidence before sharing the brief.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn't analyze this request.");
      setApiOnline(true);
    } finally {
      setBusy(false);
    }
  }

  async function retryDiscovery() {
    if (!activeProject || !sourceId) return;
    setBusy(true);
    setError("");
    try {
      const result = await retrySupplementalDiscovery(activeProject.id, sourceId);
      const discoveryIncomplete = ["failed", "skipped_state_changed"].includes(result.gap_investigation?.status);
      const [sources, graph, currentReadiness] = await Promise.all([
        getProjectSources(activeProject.id),
        getProjectArchitecture(activeProject.id),
        getProjectReadiness(activeProject.id),
      ]);
      setActiveProject(result.project);
      setBrief(result.brief);
      setBriefEdits(result.brief.edited_text ?? null);
      setProjectSources(sources);
      setArchitecture(graph);
      setReadiness(currentReadiness);
      setReevaluation(result.reevaluation ?? null);
      setAnalysisIncomplete(discoveryIncomplete);
      setNotice(discoveryIncomplete
        ? "Gemini's deeper discovery is still unavailable. Your saved project and questions are unchanged. You can retry later."
        : "Deeper discovery completed. Review the updated questions and brief.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn't retry deeper discovery.");
    } finally {
      setBusy(false);
    }
  }

  async function openProject(project: Project) {
    setAddingInformation(false);
    setReevaluation(null);
    setFiles([]);
    setSourceText("");
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const [loadedBrief, sources, graph, currentReadiness] = await Promise.all([getProjectBrief(project.id), getProjectSources(project.id), getProjectArchitecture(project.id), getProjectReadiness(project.id)]);
      setActiveProject(project);
      setQuestionnaireResponses([]);
      setTranslationDrafts({});
      setClientLink("");
      setClientLinkId("");
      setBrief(loadedBrief);
      setBriefEdits(loadedBrief.edited_text ?? null);
      setProjectSources(sources);
      refreshEpoch.advance();
      setArchitecture(graph);
      setReadiness(currentReadiness);
      setSourceId(sources.at(-1)?.id);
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

  function downloadBrief() {
    if (!brief) return;
    const blob = new Blob([briefEdits ?? briefText], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${(activeProject?.name ?? projectName ?? "briefready-brief").trim().replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase() || "project-brief"}.md`;
    anchor.click();
    URL.revokeObjectURL(url);
    setNotice("Markdown brief downloaded.");
  }

  async function saveRequirement(id: string, patch: Partial<Pick<Requirement, "title" | "status">>) {
    try {
      const updated = await updateRequirement(id, patch);
      setBrief((current) => current ? {
        ...current,
        requirements: current.requirements.map((item) => item.id === id ? updated : item),
      } : current);
      if (activeProject) {
        refreshEpoch.advance();
        setArchitecture(await getProjectArchitecture(activeProject.id));
        setReadiness(await getProjectReadiness(activeProject.id));
      }
      setNotice("Requirement updated.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this requirement.");
    }
  }

  async function saveWorkflow(id: string, patch: WorkflowPatch): Promise<boolean> {
    if (!activeProject) return false;
    try {
      await updateWorkflow(id, patch);
      refreshEpoch.advance();
      setArchitecture(await getProjectArchitecture(activeProject.id));
      setBrief(await getProjectBrief(activeProject.id));
      setReadiness(await getProjectReadiness(activeProject.id));
      setNotice(patch.review_state === "accepted" ? "Workflow approved for the project brief." : patch.review_state === "rejected" ? "Workflow excluded from the project brief." : "Workflow review saved.");
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this workflow review.");
      return false;
    }
  }

  async function refreshArchitecture() {
    if (!activeProject) return;
    try {
      const epoch = refreshEpoch.advance();
      const graph = await refreshProjectArchitecture(activeProject.id);
      if (epoch !== refreshEpoch.current()) return;
      setArchitecture(graph);
      setReadiness(await getProjectReadiness(activeProject.id));
      setBrief(await getProjectBrief(activeProject.id));
      setNotice("Architecture refreshed from current requirements.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to refresh architecture.");
    }
  }

  async function reviewComponent(id: string, status?: "approved" | "rejected", acknowledgeIssueKeys?: string[], applicability?: "applicable" | "conditional" | "not_applicable" | "undecided") {
    try {
      const epoch = refreshEpoch.advance();
      const reviewed = await updateArchitectureComponent(id, {
        ...(status ? { status } : {}),
        ...(applicability ? { applicability } : {}),
        ...(acknowledgeIssueKeys ? { acknowledge_issue_keys: acknowledgeIssueKeys } : {}),
      });
      if (epoch !== refreshEpoch.current()) return;
      setArchitecture(reviewed);
      if (activeProject) {
        setReadiness(await getProjectReadiness(activeProject.id));
        setBrief(await getProjectBrief(activeProject.id));
      }
      setNotice(acknowledgeIssueKeys ? "Architecture issue reviewed." : status === "approved" ? "Architecture component approved." : "Architecture component rejected.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this architecture review.");
    }
  }

  async function reviewCapability(id: string, reviewState: "approved" | "rejected") {
    try {
      const epoch = refreshEpoch.advance();
      const reviewed = await updateProjectCapability(id, reviewState);
      if (epoch !== refreshEpoch.current()) return;
      setArchitecture(reviewed);
      if (activeProject) {
        setBrief(await getProjectBrief(activeProject.id));
        setReadiness(await getProjectReadiness(activeProject.id));
      }
      setNotice(reviewState === "approved" ? "Capability approved; its relevant decisions are now available for clarification." : "Capability rejected and excluded from the current project scope.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this capability review.");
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
      setReadiness(await getProjectReadiness(activeProject.id));
      setNotice("Brief edits saved to this project.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save brief edits.");
    }
  }

  async function makeClientLink() {
    if (!activeProject) return;
    try {
      const share = await createQuestionnaireLink(activeProject.id, questionnaireLanguage);
      setClientLink(share.url);
      setClientLinkId(share.id);
      setNotice("Secure client questionnaire link created.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to create a questionnaire link.");
    }
  }

  async function loadQuestionnaireResponses() {
    if (!activeProject) return;
    try {
      const [responses, updatedBrief, graph, currentReadiness] = await Promise.all([
        getQuestionnaireResponses(activeProject.id), getProjectBrief(activeProject.id),
        getProjectArchitecture(activeProject.id), getProjectReadiness(activeProject.id),
      ]);
      setQuestionnaireResponses(responses);
      setBrief(updatedBrief);
      refreshEpoch.advance();
      setArchitecture(graph);
      setReadiness(currentReadiness);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to load client responses.");
    }
  }

  async function saveTranslationCorrection(answerId: string) {
    if (!activeProject) return;
    try {
      await correctQuestionnaireTranslation(activeProject.id, answerId, translationDrafts[answerId] ?? "");
      setNotice("Translation correction saved. Review the linked decision before confirming it.");
      await loadQuestionnaireResponses();
      setBrief(await getProjectBrief(activeProject.id));
      setReadiness(await getProjectReadiness(activeProject.id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save the translation correction.");
    }
  }

  async function makeApprovalLink() {
    if (!activeProject) return;
    try {
      const saved = await updateBrief(activeProject.id, briefEdits ?? briefText);
      setBrief(saved);
      setBriefEdits(saved.edited_text ?? null);
      const share = await createApprovalLink(activeProject.id);
      setApprovalLink(share.url);
      setApprovalLinkId(share.id);
      setReadiness(await getProjectReadiness(activeProject.id));
      setNotice("Client scope review link created.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to create a scope review link.");
    }
  }

  async function revokeClientLink() {
    if (!activeProject || !clientLinkId) return;
    try {
      await revokeQuestionnaireLink(activeProject.id, clientLinkId);
      setClientLink(""); setClientLinkId(""); setNotice("Client questionnaire link revoked.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to revoke this link."); }
  }

  async function revokeClientApprovalLink() {
    if (!activeProject || !approvalLinkId) return;
    try {
      await revokeApprovalLink(activeProject.id, approvalLinkId);
      setApprovalLink(""); setApprovalLinkId(""); setNotice("Client scope review link revoked.");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Unable to revoke this link."); }
  }

  const responsibilityRequirements = brief?.requirements.filter((requirement) =>
    requirement.status === "confirmed"
    && requirement.evidence.some((evidence) => evidence.verified)
    && /responsib|content|photograph|photo|image|material supply/i.test(`${requirement.title} ${requirement.category}`)
  ) ?? [];

  const briefText = brief ? [
    `# ${activeProject?.name ?? (projectName || "Project brief")}`,
    "",
    "## Overview",
    brief.overview || "To be confirmed.",
    "",
    "## Objective",
    brief.objective || "To be confirmed.",
    "",
    "## Project goals",
    ...(brief.goals.length ? brief.goals.map((goal) => `- ${goal.goal_type === "business" ? "Business" : "User"} goal: ${goal.description}`) : ["- To be confirmed."]),
    "",
    "## User workflows",
    ...(brief.workflows.some((workflow) => workflow.review_state !== "rejected") ? brief.workflows.filter((workflow) => workflow.review_state !== "rejected").flatMap((workflow) => [
      `### ${workflow.actor}: ${workflow.goal}${workflow.review_state === "required" ? " (developer review required)" : " (developer approved)"}`,
      ...workflow.related_goal_ids.flatMap((goalId) => {
        const goal = brief.goals.find((item) => item.id === goalId);
        return goal ? [`Supports project goal: ${goal.description}`] : [];
      }),
      ...(workflow.trigger ? [`Trigger: ${workflow.trigger}`] : []),
      ...workflow.steps.map((step, index) => `${index + 1}. ${step}`),
      ...(workflow.expected_outcome ? [`Expected outcome: ${workflow.expected_outcome}`] : []),
      ...(workflow.alternatives.length ? [`Alternative paths: ${workflow.alternatives.join("; ")}`] : []),
      ...(workflow.failure_scenarios.length ? [`Possible exceptions to review: ${workflow.failure_scenarios.join("; ")}`] : []),
      "",
    ]) : ["- No approved or reviewable workflows remain." ]),
    "",
    "## Target users",
    ...(brief.requirements.some((r) => /audience|target user/i.test(`${r.category} ${r.title}`)) ? brief.requirements.filter((r) => /audience|target user/i.test(`${r.category} ${r.title}`)).map((r) => `- ${r.description || r.title}`) : ["To be confirmed."]),
    "",
    "## Confirmed requirements",
    ...brief.requirements.filter((r) => r.status === "confirmed" && r.disposition !== "excluded").map((r) => `- ${r.title}${r.description ? ` — ${r.description}` : ""}`),
    "",
    "## Scope exclusions",
    ...(brief.requirements.filter((r) => r.disposition === "excluded").map((r) => `- ${r.title}${r.description ? ` — ${r.description}` : ""}`) || ["- None stated"]),
    "",
    "## Deliverables",
    ...(brief.deliverables.length ? brief.deliverables.map((item) => `- [ ] ${item}`) : ["- To be confirmed"]),
    "",
    "## Constraints",
    ...brief.requirements.filter((r) => /timeline|budget|constraint/i.test(`${r.category} ${r.title}`)).map((r) => `- ${r.title}: ${r.description || (r.status === "confirmed" ? "Not specified" : "To be confirmed.")}`),
    ...(brief.requirements.some((r) => /timeline|budget|constraint/i.test(`${r.category} ${r.title}`)) ? [] : ["- Budget: To be confirmed.", "- Timeline: To be confirmed."]),
    "",
    "## Acceptance criteria",
    ...(brief.requirements.some((r) => /acceptance|success criteria/i.test(`${r.category} ${r.title}`)) ? brief.requirements.filter((r) => /acceptance|success criteria/i.test(`${r.category} ${r.title}`)).map((r) => `- ${r.description || r.title}`) : ["- To be agreed with the project team"]),
    "",
    "## Responsibilities",
    ...(responsibilityRequirements.length
      ? responsibilityRequirements.map((requirement) => `- ${requirement.title}: ${requirement.description || "Confirmed from client source."}`)
      : ["- Client-provided content and materials: To be confirmed."]),
    "- Development and delivery responsibilities: To be agreed.",
    "",
    "## Open decisions",
    ...brief.requirements.filter((r) => r.status !== "confirmed").map((r) => `- ${r.title} (${statusLabels[r.status]})`),
    "",
    "## Proposed architecture",
    ...(architecture?.nodes.filter((node) => node.type === "component").map((node) => `- ${node.label} (${node.status})${node.description ? ` — ${node.description}` : ""}`) ?? ["- To be confirmed"]),
    "",
    "## Development blockers",
    ...(architecture
      ? architecture.blockers.length
        ? architecture.blockers.map((blocker) => `- ${blocker.explanation}`)
        : ["- None identified in the current proposed architecture."]
      : ["- Blockers unassessed because the proposed architecture is unavailable."]),
    "",
    "## Clarification questions",
    ...brief.open_questions.map((q) => `- ${q.text}`),
    "",
    "## Source evidence",
    ...brief.goals.flatMap((goal) => goal.evidence.filter((e) => e.verified).map((e) => `- Goal: “${e.quote}” (source ${e.source_id})`)),
    ...brief.workflows.flatMap((workflow) => workflow.evidence.filter((e) => e.verified).map((e) => `- Workflow “${workflow.goal}”: “${e.quote}” (source ${e.source_id})`)),
    ...brief.requirements.flatMap((r) => r.evidence.filter((e) => e.verified).map((e) => `- ${r.title}: “${e.quote}” (source ${e.source_id})`)),
    "",
    `## Approval status\n${readiness?.current_scope_approval ?? "Pending client review"} · project revision ${brief.project_revision ?? "unknown"}`,
    "",
    brief.completion_note,
  ].join("\n") : "";

  return (
    <main className="app-shell">
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <div className="brand-lockup">
          <div className="brand-mark"><svg width="26" height="26" viewBox="0 0 26 26" fill="none" aria-hidden="true"><path d="M3 7.5 13 2l10 5.5L13 13 3 7.5Z" fill="#ff7650" /><path d="m3 12.5 10 5.6 10-5.6" stroke="#ff4c32" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /><path d="m3 18 10 5.5L23 18" stroke="#e52825" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg></div>
          <div><span className="brand-name">briefready</span><span className="brand-caption">PROJECT CLARITY</span></div>
          <button className="icon-button mobile-close" aria-label="Close navigation" onClick={() => setMobileNav(false)}><X size={18} /></button>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <button disabled={busy} className={`nav-item ${!brief ? "nav-active" : ""}`} onClick={startNewProject}>
          <Plus size={16} /><span>New project brief</span>
        </button>
        <div className="project-heading"><span>RECENT PROJECTS</span><span className="project-count">{projects.length}</span></div>
        <div className="project-list">
          {projects.map((project) => (
            <button disabled={busy} key={project.id} className={`project-link ${activeProject?.id === project.id ? "project-link-active" : ""}`} onClick={() => openProject(project)}>
              <FolderKanban size={15} /><span>{project.name}</span>
            </button>
          ))}
          {!projects.length && <p className="sidebar-empty">Your briefs will appear here.</p>}
        </div>
        <div className="sidebar-bottom">
          <div className="privacy-note"><ShieldCheck size={15} /><span>Your source stays attached to its project.</span></div>
        </div>
      </aside>

      <section className="main-column">
        <header className="topbar">
          <button className="icon-button menu-button" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Menu size={19} /></button>
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{activeProject?.name ?? "New project"}</strong></div>
          <div className="topbar-right"><span className={`connection ${apiOnline === false ? "connection-offline" : ""}`}><span />{apiOnline === false ? "API offline" : apiOnline ? "Workspace ready" : "Connecting…"}</span><div className="help-wrap"><button className="help-button" aria-label="Help" aria-expanded={helpOpen} onClick={() => setHelpOpen(!helpOpen)}><CircleHelp size={17} /></button>{helpOpen && <div className="help-popover"><strong>How BriefReady works</strong><p>Paste the client’s original request. Review every finding against its source, then edit or copy your brief, checklist, and clarification questions.</p><button onClick={() => setHelpOpen(false)}>Got it <Check size={12} /></button></div>}</div></div>
        </header>

        <div className="content-wrap">
          {!brief || addingInformation ? (
            <div className="intake-workspace">
              <section className="workspace-hero">
                <div className="hero-copy">
                  <div className="hero-kicker"><Sparkles size={14} /> REQUIREMENTS WORKSPACE</div>
                  <h1>From client notes to<br /><span>build-ready briefs.</span></h1>
                  <p>Turn scattered conversations into structured requirements, verified evidence, and clear next steps.</p>
                </div>
                <WorkflowPreview />
              </section>
            <div className="composer-layout">
              <div className="composer-main">
                <div className="intake-heading"><div><div className="section-kicker">PROJECT INTAKE</div><h2>{activeProject ? "Add project information" : "Create a project brief"}</h2><p>{activeProject ? "Add clarifications or files to reassess this project." : "Add the original client request to start your analysis."}</p></div><button disabled={!!activeProject || busy} className="sample-button" type="button" onClick={() => { setProjectName("Northstar Storefront"); setSourceText("I need an online store for my handmade ceramics. Customers should be able to browse products and pay online. I will provide product photos. We want to launch before the spring market, but I am not sure how many pages we need yet."); }}><FileText size={14} /> Use sample</button></div>
                {addingInformation && <button type="button" disabled={busy} className="secondary-button" onClick={() => {setAddingInformation(false); setSourceText(""); setFiles([]); setError("");}}>Back to project</button>}

                <form className="intake-card" onSubmit={handleAnalyze}>
                  <div className="field-heading"><label htmlFor="project-name">Project name</label><span>Required</span></div>
                  <input id="project-name" readOnly={!!activeProject || busy} className="text-input" value={projectName} onChange={(e) => setProjectName(e.target.value)} placeholder="e.g. Northstar storefront" minLength={2} maxLength={160} required />
                  <div className="field-heading source-label"><label htmlFor="source-text">Client request</label><span>Paste a message, email, or project note</span></div>
                  <textarea id="source-text" value={sourceText} onChange={(e) => setSourceText(e.target.value)} placeholder={'“I need a modern online store for my handmade ceramics. I want people to browse products and pay online. I’m hoping to launch before the spring market. I’ll provide product photos, but I’m not sure how many pages we need yet.”'} minLength={files.length ? undefined : 20} maxLength={30000} required={!files.length} readOnly={busy} />
                  <MediaInput files={files} change={setFiles} busy={busy} />
                  <div className="input-foot"><span>{length.toLocaleString()} / 30,000 characters</span><span><ShieldCheck size={13} /> Original wording is preserved</span></div>
                  {error && <div className="alert alert-error" role="alert"><X size={15} />{error}</div>}
                  {notice && <div className={`alert ${analysisIncomplete ? "alert-warning" : "alert-success"}`} role="status"><Check size={15} />{notice}</div>}
                  <div className="submit-row"><span className="submit-hint"><BadgeCheck size={15} /> Evidence is checked before it becomes a requirement.</span><button className="primary-button" type="submit" disabled={busy || (!pending && length < 20) || projectName.trim().length < 2}>{busy ? <><LoaderCircle size={16} className="spin" /> {pending ? "Processing" : "Analyzing"}</> : <>{pending ? "Extract and review" : "Analyze request"} <ArrowRight size={16} /></>}</button></div>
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
            </div>
          ) : (
            <div className="results-view">
              {error && <div className="alert alert-error result-alert" role="alert"><X size={15} />{error}</div>}
              {notice && <div className={`alert ${analysisIncomplete ? "alert-warning" : "alert-success"} result-alert`} role="status"><Check size={15} />{notice}</div>}
              <div className="result-heading">
                <div><div className="eyebrow"><Sparkles size={14} /> PROJECT ANALYSIS</div><h1>{activeProject?.name ?? projectName}</h1><p>Review the source-backed findings and resolve the open decisions.</p></div>
                <div>{analysisIncomplete && sourceId && <button className="secondary-button" disabled={busy} onClick={retryDiscovery}>{busy ? "Retrying deeper discovery…" : "Retry deeper discovery"}</button>} <button className="secondary-button" onClick={() => {setProjectName(activeProject?.name ?? ""); setSourceText(""); setFiles([]); setError(""); setNotice(""); setAddingInformation(true);}}>Add information / reevaluate</button>
                <button className="secondary-button" onClick={startNewProject}><Plus size={15} /> New brief</button></div>
              </div>
              {reevaluation && <section className="side-card" aria-label="Latest reevaluation">
                <h2>Latest reevaluation</h2>
                <p>Overall readiness · {reevaluation.previous_readiness == null ? "Unassessed" : reevaluation.previous_readiness + "%"} → {reevaluation.updated_readiness == null ? "Unassessed" : reevaluation.updated_readiness + "%"}</p>
                <p>{reevaluation.resolved_blockers.length} resolved blockers · {reevaluation.new_blockers.length} new blockers · {reevaluation.current_blockers.length} current blockers</p>
                <details><summary>Assessment changes</summary>
                  {reevaluation.requirements.map(item => <p key={item.id}>{item.after?.title ?? item.before?.title} · {item.before?.status ?? "New"} → {item.after?.status ?? "Removed"}</p>)}
                  {reevaluation.modules.map(item => <div key={item.id}><strong>{item.after?.label ?? item.before?.label}</strong>
                    <p>{item.before?.score == null ? "Unassessed" : item.before.score + "%"} → {item.after?.score == null ? "Unassessed" : item.after.score + "%"}</p>
                    {item.after?.reasons.map((reason, index) => <p key={index}>{reason}</p>)}</div>)}
                  <p>{reevaluation.components.length} changed components · {reevaluation.relationships.length} changed relationships</p>
                  {reevaluation.components.map(item => <p key={item.id}>{item.after?.label ?? item.before?.label}</p>)}
                  {reevaluation.resolved_blockers.map((item, index) => <p key={"resolved" + index}>Resolved · {item.explanation}</p>)}
                  {reevaluation.current_blockers.map((item, index) => <p key={"current" + index}>Current · {item.explanation}</p>)}
                </details>
              </section>}
              <div className="summary-strip">
                <div className="summary-label"><span className="summary-icon"><FileText size={16} /></span><span><strong>{brief.requirements.length}</strong><small>requirements found</small></span></div>
                <button className={`summary-stat status-confirmed ${filter === "confirmed" ? "summary-selected" : ""}`} onClick={() => {setTab("requirements"); setFilter(filter === "confirmed" ? "all" : "confirmed");}}><strong>{counts.confirmed}</strong><span>Confirmed</span></button>
                <button className={`summary-stat status-unclear ${filter === "unclear" ? "summary-selected" : ""}`} onClick={() => {setTab("requirements"); setFilter(filter === "unclear" ? "all" : "unclear");}}><strong>{counts.unclear}</strong><span>Unclear</span></button>
                <button className={`summary-stat status-missing ${filter === "missing" ? "summary-selected" : ""}`} onClick={() => {setTab("requirements"); setFilter(filter === "missing" ? "all" : "missing");}}><strong>{counts.missing}</strong><span>Missing</span></button>
                <div className="summary-last"><span className="live-dot" />Evidence checked</div>
              </div>
              {readiness && <section className="readiness-strip" aria-label="Project readiness">
                <div><strong>{readiness.scores?.overall == null ? "Unassessed" : readiness.scores.overall + "%"}</strong><span>Overall module readiness</span></div>
                <div><strong>{readiness.scores ? readiness.scores.assessed_count + " / " + readiness.scores.module_count : "Unavailable"}</strong><span>Modules assessed</span></div>
                <div><strong>{readiness.requirement_completeness}%</strong><span>Known requirements resolved</span></div>
                <div><strong>{readiness.current_scope_approval.replaceAll("_", " ")}</strong><span>Client scope approval</span></div>
                <p>{readiness.development_ready ? "Scope approved and no unresolved blockers remain." : readiness.unresolved_decisions.length + " decisions and " + readiness.critical_blockers.length + " component blocker records remain."}</p>
                <details className="readiness-details"><summary>Score details</summary><div>
                  <span>Module scores use resolved requirement weight and developer approval. Blocked modules score zero. Unassessed modules are excluded from the average.</span>
                  {readiness.scores?.modules.map(module => <article key={module.id}>
                    <strong>{module.label} · {module.score === null ? "Unassessed" : module.score + "%"}</strong>
                    <p>{module.status.replaceAll("_", " ")} · {module.resolved_weight}/{module.total_weight} requirement weight resolved</p>
                    <ul>{module.reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul>
                  </article>)}
                  <span>Workflow coverage · {readiness.workflow_coverage == null ? "Unassessed" : readiness.workflow_coverage + "%"}</span>
                  {readiness.category_readiness.map(item => <span key={item.category}>{item.category.replaceAll("_", " ")}: {item.completeness}%</span>)}
                </div></details>
              </section>}
              <div className="results-tabs" role="tablist" aria-label="Project analysis views">
                <button role="tab" aria-selected={tab === "brief"} className={tab === "brief" ? "tab-active" : ""} onClick={() => setTab("brief")}><FileText size={15} />Project brief</button>
                <button role="tab" aria-selected={tab === "requirements"} className={tab === "requirements" ? "tab-active" : ""} onClick={() => setTab("requirements")}><Layers3 size={15} />Requirements <span>{brief.requirements.length}</span></button>
              <button role="tab" aria-selected={tab === "workflows"} className={tab === "workflows" ? "tab-active" : ""} onClick={() => setTab("workflows")}><GitBranch size={15} />Workflows <span>{brief.workflows.length}</span></button>
              <button role="tab" aria-selected={tab === "architecture"} className={tab === "architecture" ? "tab-active" : ""} onClick={() => setTab("architecture")}><Layers3 size={15} />Architecture <span>{architecture?.nodes.filter((node) => node.type === "component").length ?? 0}</span></button>
              <button role="tab" aria-selected={tab === "questions"} className={tab === "questions" ? "tab-active" : ""} onClick={() => setTab("questions")}><MessageSquareText size={15} />Questions <span>{brief.open_questions.length}</span></button>
              <button role="tab" aria-selected={tab === "source"} className={tab === "source" ? "tab-active" : ""} onClick={() => setTab("source")}><BookOpenText size={15} />Original request</button>
                <div className="tabs-spacer" />
                {tab === "brief" && <button className="copy-tab" onClick={() => copy(briefText, "Project brief")}><Clipboard size={14} />Copy brief</button>}
              </div>
              {tab === "brief" && <div className="brief-layout">
                <div className="brief-editor-card"><div className="editor-toolbar"><div><span className="editor-dot" /><span className="editor-dot" /><span className="editor-dot" /></div><span>EDITABLE BRIEF · MARKDOWN</span><button className="icon-button" aria-label="Copy project brief" onClick={() => copy(briefEdits ?? briefText, "Project brief")}><Clipboard size={15} /></button></div><textarea className="brief-editor" value={briefEdits ?? briefText} onChange={(event) => setBriefEdits(event.target.value)} aria-label="Edit generated project brief" />
                  <div className="brief-bottom"><span><ShieldCheck size={14} />Unresolved fields are clearly marked</span><div className="brief-actions">{briefEdits !== null && <button onClick={saveBriefEdits}><Check size={14} />Save edits</button>}<button onClick={() => copy(briefEdits ?? briefText, "Project brief")}><Clipboard size={14} />Copy text</button><button onClick={downloadBrief}><ArrowDownToLine size={14} />Download Markdown</button></div></div>
                </div>
                <aside className="brief-side"><div className="side-card"><div className="side-card-title"><span className="side-icon"><BookOpenText size={15} /></span><strong>Deliverables checklist</strong></div><p>Items mentioned in the request.</p>{brief.deliverables.length ? <ul className="checklist">{brief.deliverables.map((item, index) => <li key={`${item}-${index}`}><span className="check-box" />{item}</li>)}</ul> : <div className="empty-inline">No deliverables identified. Add them after clarifying scope.</div>}<button className="text-action" onClick={() => copy(brief.deliverables.map((d) => `- [ ] ${d}`).join("\n") || "No deliverables identified yet.", "Deliverables checklist")}>Copy checklist <ArrowRight size={14} /></button></div>
                  <div className="side-card"><div className="side-card-title"><span className="side-icon"><Check size={15} /></span><strong>Client scope review</strong></div><p>After reviewing the updated brief, send a link for the client to approve this version or request changes.</p><button className="secondary-button" onClick={makeApprovalLink} disabled={!activeProject}>Create review link</button>{approvalLink && <div className="share-result"><input aria-label="Client approval link" readOnly value={approvalLink} onFocus={(event) => event.currentTarget.select()} /><button onClick={() => copy(approvalLink, "Client approval link")}>Copy</button><button onClick={revokeClientApprovalLink}>Revoke</button></div>}</div>
                  {brief.discovery_coverage && brief.discovery_coverage.summary.assessed_dimensions > 0 && <div className="side-card discovery-coverage-card"><div className="side-card-title"><span className="side-icon"><GitBranch size={15} /></span><strong>Discovery coverage</strong></div><p>Coverage is assessed only for capabilities identified in this project. Open gaps are areas to review, not automatically required features.</p><div className="coverage-summary"><span><b>{brief.discovery_coverage.summary.understood ?? 0}</b> understood</span><span><b>{brief.discovery_coverage.summary.open_gaps ?? 0}</b> open areas</span></div>{brief.discovery_coverage.gaps.length > 0 && <details className="coverage-gap-list"><summary>Inspect coverage gaps</summary>{brief.discovery_coverage.gaps.slice(0, 8).map((gap) => <article key={gap.id}><strong>{gap.dimension_label}</strong><span>{gap.capability_label} · {gap.owner === "client" ? "client clarification may help" : gap.owner === "joint" ? "client and developer decision" : gap.owner === "external_stakeholder" ? "external stakeholder input" : "developer review"}</span><p>{gap.reason}</p></article>)}{brief.discovery_coverage.gaps.length > 8 && <small>{brief.discovery_coverage.gaps.length - 8} more areas remain in the full assessment.</small>}</details>}</div>}
                  <div className="side-card source-card"><div className="side-card-title"><span className="side-icon side-icon-green"><ShieldCheck size={15} /></span><strong>Evidence first</strong></div><p>Confirmed claims include exact quotations from the source. Review unclear items before sharing.</p><button className="text-action" onClick={() => setTab("requirements")}>Review evidence <ArrowRight size={14} /></button></div></aside>
              </div>}
              {tab === "requirements" && <div className="requirement-panel"><div className="panel-heading"><div><h2>Requirement review</h2><p>Select a finding to inspect its source evidence. You can edit the title or status.</p></div><label className="filter-select"><span className="sr-only">Filter requirements by status</span><select value={filter} onChange={(e) => setFilter(e.target.value as Status | "all")}><option value="all">All statuses</option><option value="confirmed">Confirmed</option><option value="unclear">Unclear</option><option value="missing">Missing</option></select><ChevronDown size={14} /></label></div>
                {brief.review_items.length > 0 && <div className="uncertainty-note" role="status"><strong>Analysis items requiring review</strong>{brief.review_items.map((item, index) => <p key={`${item.title}-${index}`}><b>{item.title}:</b> {item.reason}</p>)}</div>}
                <div className="requirement-list">{filteredRequirements.map((item) => <RequirementCard key={item.id} requirement={item} goalDescription={brief.goals.find((goal) => goal.id === item.parent_goal_id)?.description} onSave={saveRequirement} onViewSource={(sourceId, start, end) => { const source = projectSources.find((candidate) => candidate.id === sourceId); if (source) { setSourceId(source.id); setOriginalSource(source.original_text); } setSourceRange([start, end]); setTab("source"); }} />)}{!filteredRequirements.length && <div className="empty-state"><Layers3 size={22} /><strong>No requirements in this filter</strong><span>Try another status or inspect the full list.</span></div>}</div>
              </div>}
              {tab === "workflows" && <div className="question-panel"><div className="panel-heading"><div><h2>User workflows</h2><p>Review the client journeys inferred from source material. Approve only the steps that match the intended experience.</p></div></div><div className="question-list">{brief.workflows.map((workflow) => <WorkflowCard key={workflow.id} workflow={workflow} goals={brief.goals} onSave={saveWorkflow} onViewSource={(sourceId, start, end) => { const source = projectSources.find((candidate) => candidate.id === sourceId); if (source) { setSourceId(source.id); setOriginalSource(source.original_text); } setSourceRange([start, end]); setTab("source"); }} />)}{!brief.workflows.length && <div className="empty-state"><GitBranch size={22} /><strong>No user workflows identified</strong><span>Workflow journeys will appear here when the request describes how people use the product.</span></div>}</div></div>}
              {tab === "architecture" && <div className="architecture-panel"><div className="panel-heading"><div><h2>Proposed project architecture</h2><p>Logical components are derived from verified requirements. Select a node to inspect its links and unresolved blockers.</p></div></div>{graphWarning && <p role="alert">{graphWarning}</p>}{architecture ? <ArchitectureGraph project={activeProjectId!} requirements={brief.requirements} sources={projectSources} onEvidence={(source, range) => {
                setSourceId(source.id); setOriginalSource(source.original_text); setSourceRange(range); setTab("source");
                requestAnimationFrame(() => document.querySelector(".source-highlight")?.scrollIntoView({block: "center"}));
              }} onQuestion={id => { setTab("questions"); requestAnimationFrame(() => document.getElementById("question-" + id)?.focus()); }} key={activeProjectId} graph={architecture} onRefresh={refreshArchitecture} onReview={reviewComponent} onReviewCapability={reviewCapability} /> : <div className="graph-empty">Loading project architecture…</div>}</div>}
              {tab === "questions" && <div className="question-panel"><div className="panel-heading"><div><h2>Clarification questions</h2><p>Review the current open questions before sharing the next client link.</p></div><div className="question-toolbar"><button className="secondary-button" onClick={() => copy(brief.open_questions.map((q, i) => `${i + 1}. ${q.text}`).join("\n"), "Clarification questions")}><Clipboard size={14} />Copy questions</button><label className="filter-select"><span>Client language</span><select aria-label="Initial client questionnaire language" value={questionnaireLanguage} onChange={(event) => setQuestionnaireLanguage(event.target.value as QuestionnaireLanguage)}><option value="en">English</option><option value="hi">हिन्दी</option><option value="mr">मराठी</option><option value="bn">বাংলা</option><option value="ta">தமிழ்</option><option value="te">తెలుగు</option></select></label><button className="primary-button" disabled={!activeProject || !brief.open_questions.length} onClick={makeClientLink}>Create client link</button></div></div>{clientLink && <div className="share-result share-banner"><span>Share this secure link with your client</span><input aria-label="Client questionnaire link" readOnly value={clientLink} onFocus={(event) => event.currentTarget.select()} /><button onClick={() => copy(clientLink, "Client questionnaire link")}>Copy link</button><button onClick={revokeClientLink}>Revoke</button></div>}{questionnaireResponses[0] && <QuestionHistory response={questionnaireResponses[0]} openQuestions={brief.open_questions} />}<div className="question-list">{brief.open_questions.map((question, index) => <QuestionCard key={question.id} question={question} index={index} count={brief.open_questions.length} onSave={saveQuestion} onCopy={() => copy(question.text, "Question")} />)}{!brief.open_questions.length && <div className="empty-state"><Check size={22} /><strong>No clarification questions yet</strong><span>No questions are currently queued for the client.</span></div>}</div><section className="responses-panel"><div className="panel-heading"><div><h3>Client responses</h3><p>Original answers are preserved. Review English translations before relying on them.</p></div><button className="secondary-button" onClick={loadQuestionnaireResponses}>Load responses</button></div>{questionnaireResponses.map((response) => <article className="response-card" key={response.id}><strong>{response.client_name || "Client"}</strong><small>{new Date(response.submitted_at).toLocaleString()}</small>{response.answers.map((answer) => <div className="response-answer" key={answer.id}><b>{answer.question_text}</b><span>Original ({answer.language_code}): {answer.answer_text || String(answer.answer_value ?? "")}</span>{answer.language_code !== "en" && <label>English translation<textarea placeholder="Translation pending" value={translationDrafts[answer.id] ?? answer.corrected_translation ?? answer.translated_text ?? ""} onChange={(event) => setTranslationDrafts((current) => ({ ...current, [answer.id]: event.target.value }))} rows={2} /></label>}<small>Translation status: {answer.translation_status}{answer.translation_model ? ` · ${answer.translation_model}` : ""}</small>{answer.language_code !== "en" && <button className="secondary-button" disabled={!(translationDrafts[answer.id] ?? answer.corrected_translation ?? answer.translated_text ?? "").trim()} onClick={() => saveTranslationCorrection(answer.id)}>Save translation correction</button>}</div>)}</article>)}{!questionnaireResponses.length && <p className="empty-inline">No responses loaded yet.</p>}</section></div>}
              {tab === "source" && <div className="source-review"><div className="panel-heading"><div><h2>Reviewed source</h2><p>Preserved as submitted. Evidence excerpts link back to this source.</p></div><button className="secondary-button" onClick={() => copy(originalSource, "Original request")}><Clipboard size={14} />Copy source</button></div><References project={activeProject?.id} source={projectSources.find(item => item.id === sourceId)} range={sourceRange} /><div className="source-document"><div className="source-document-top"><span><span className="source-type-dot" />SOURCE TEXT</span><span>{originalSource.length.toLocaleString()} characters · preserved</span></div><pre>{sourceRange ? <><span>{Array.from(originalSource).slice(0, sourceRange[0]).join("")}</span><mark className="source-highlight">{Array.from(originalSource).slice(sourceRange[0], sourceRange[1]).join("")}</mark><span>{Array.from(originalSource).slice(sourceRange[1]).join("")}</span></> : originalSource}</pre></div></div>}
              {tab === "source" && <button type="button" className="secondary-button" disabled={busy} onClick={() => { setBrief(null); setSourceText(""); setNotice(""); setError(""); }}>Add information to this project</button>}
              <div className="result-footnote"><ShieldCheck size={14} /><span>BriefReady can organize evidence, but the freelancer makes the final scope decisions.</span><span className="footnote-spacer" /><span>Analysis is saved to this project</span></div>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

function WorkflowCard({
  workflow,
  goals,
  onSave,
  onViewSource,
}: {
  workflow: Workflow;
  goals: Brief["goals"];
  onSave: (id: string, patch: WorkflowPatch) => Promise<boolean>;
  onViewSource: (sourceId: string, start: number, end: number) => void;
}) {
  const [editing, setEditing] = useState(false);
  const requiredInformation = workflow.required_information ?? [];
  const businessRules = workflow.business_rules ?? [];
  const stateTransitions = workflow.state_transitions ?? [];
  const recoveryPaths = workflow.recovery_paths ?? [];
  const acceptanceCriteria = workflow.acceptance_criteria ?? [];
  const [steps, setSteps] = useState(workflow.steps.join("\n"));
  const [failures, setFailures] = useState(workflow.failure_scenarios.join("\n"));
  const [details, setDetails] = useState({
    required_information: requiredInformation.join("\n"),
    business_rules: businessRules.join("\n"),
    state_transitions: stateTransitions.join("\n"),
    recovery_paths: recoveryPaths.join("\n"),
    acceptance_criteria: acceptanceCriteria.join("\n"),
  });
  const stepItems = steps.split("\n").map((item) => item.trim()).filter(Boolean);
  const failureItems = failures.split("\n").map((item) => item.trim()).filter(Boolean);
  const detailItems = Object.fromEntries(Object.entries(details).map(([key, value]) => [key, value.split("\n").map((item) => item.trim()).filter(Boolean)]));
  const relatedGoals = goals.filter((goal) => workflow.related_goal_ids.includes(goal.id));
  return (
    <article className="question-card workflow-card">
      <div className="question-index"><GitBranch size={15} /></div>
      <div className="question-body">
        <div className="question-meta">
          <span className={`priority priority-${workflow.review_state === "accepted" ? "low" : workflow.review_state === "rejected" ? "critical" : "high"}`}>
            {workflow.review_state === "accepted" ? "Approved" : workflow.review_state === "rejected" ? "Excluded" : "Review required"}
          </span>
          <span>{workflow.related_requirement_ids.length} linked requirements</span>
        </div>
        <h3>{workflow.actor}: {workflow.goal}</h3>
        {relatedGoals.map((goal) => <p className="question-help" key={goal.id}>Supports goal: {goal.description}</p>)}
        {workflow.trigger && <p><strong>Starts when:</strong> {workflow.trigger}</p>}
        {workflow.preconditions.length > 0 && <p><strong>Assumes:</strong> {workflow.preconditions.join("; ")}</p>}
        {editing ? (
          <div className="question-edit">
            <label>Steps, one per line
              <textarea aria-label="Workflow steps" rows={5} value={steps} onChange={(event) => setSteps(event.target.value)} />
            </label>
            <label>Possible user-facing problems, one per line
              <textarea aria-label="Workflow failure scenarios" rows={3} value={failures} onChange={(event) => setFailures(event.target.value)} />
            </label>
            <details className="workflow-detail-editor"><summary>Other behavior details</summary>
              {Object.entries(details).map(([key, value]) => <label key={key}>{key.replaceAll("_", " ")}, one per line
                <textarea aria-label={key.replaceAll("_", " ")} rows={2} value={value} onChange={(event) => setDetails((current) => ({ ...current, [key]: event.target.value }))} />
              </label>)}
            </details>
            <div>
              <button disabled={!stepItems.length} onClick={async () => { if (await onSave(workflow.id, { steps: stepItems, failure_scenarios: failureItems, ...detailItems })) setEditing(false); }}>Save workflow</button>
              <button onClick={() => { setSteps(workflow.steps.join("\n")); setFailures(workflow.failure_scenarios.join("\n")); setDetails({ required_information: requiredInformation.join("\n"), business_rules: businessRules.join("\n"), state_transitions: stateTransitions.join("\n"), recovery_paths: recoveryPaths.join("\n"), acceptance_criteria: acceptanceCriteria.join("\n") }); setEditing(false); }}>Cancel</button>
            </div>
          </div>
        ) : (
          <>
            <ol>{workflow.steps.map((step, index) => <li key={`${workflow.id}-step-${index}`}>{step}</li>)}</ol>
            {workflow.expected_outcome && <p><strong>Expected outcome:</strong> {workflow.expected_outcome}</p>}
            {workflow.alternatives.length > 0 && <p><strong>Other paths:</strong> {workflow.alternatives.join("; ")}</p>}
            {workflow.failure_scenarios.length > 0 && <p><strong>Possible problems to review:</strong> {workflow.failure_scenarios.join("; ")}</p>}
            {(requiredInformation.length + businessRules.length + stateTransitions.length + recoveryPaths.length + acceptanceCriteria.length) > 0 && <details className="workflow-detail-view"><summary>Detailed behavior and decisions</summary>{requiredInformation.length > 0 && <p><strong>Information needed:</strong> {requiredInformation.join("; ")}</p>}{businessRules.length > 0 && <p><strong>Business rules:</strong> {businessRules.join("; ")}</p>}{stateTransitions.length > 0 && <p><strong>State changes:</strong> {stateTransitions.join("; ")}</p>}{recoveryPaths.length > 0 && <p><strong>Recovery:</strong> {recoveryPaths.join("; ")}</p>}{acceptanceCriteria.length > 0 && <p><strong>Acceptance criteria:</strong> {acceptanceCriteria.join("; ")}</p>}</details>}
            {workflow.uncertainty_reason && <p className="uncertainty-note">{workflow.uncertainty_reason}</p>}
          </>
        )}
        {workflow.evidence.map((evidence, index) => (
          <blockquote className="evidence-quote" key={`${evidence.source_id}-${index}`}>
            <p>“{evidence.quote}”</p>
            <button className="source-link" onClick={() => onViewSource(evidence.source_id, evidence.start_offset, evidence.end_offset)}>
              View source <ArrowRight size={12} />
            </button>
          </blockquote>
        ))}
        <div className="question-actions workflow-actions">
          {!editing && <button className="icon-button" onClick={() => setEditing(true)}>Edit steps</button>}
          {workflow.review_state === "required" ? (
            <>
              <button className="icon-button" onClick={() => onSave(workflow.id, { review_state: "accepted" })}>Approve</button>
              <button className="icon-button" onClick={() => onSave(workflow.id, { review_state: "rejected" })}>Exclude</button>
            </>
          ) : <button className="icon-button" onClick={() => onSave(workflow.id, { review_state: "required" })}>Return to review</button>}
        </div>
      </div>
    </article>
  );
}

function QuestionHistory({ response, openQuestions }: { response: QuestionnaireResponse; openQuestions: import("@/lib/api").Question[] }) {
  const shared = response.shared_questions ?? [];
  const answeredIds = new Set(response.answers.map((answer) => answer.question_id));
  const openIds = new Set(openQuestions.map((question) => question.id));
  if (!shared.length) return null;
  const answered = shared.filter((question) => answeredIds.has(question.id)).length;
  const stillOpen = shared.filter((question) => openIds.has(question.id)).length;
  return <section className="question-history" aria-label="Last shared questionnaire">
    <div className="history-kicker">LAST CLIENT SUBMISSION</div>
    <div className="history-stats"><span><b>{shared.length}</b> shared</span><span><b>{answered}</b> answered</span><span><b>{stillOpen}</b> still open</span></div>
    <p>The Questions badge shows the current open draft. Answered questions can remain open when a decision needs clarification.</p>
    <details><summary>View shared questions</summary><ul>{shared.map((question) => <li key={question.id}>
      <span>{question.text}</span><small>{answeredIds.has(question.id) ? "Answered" : "Unanswered"} · {openIds.has(question.id) ? "Still open" : "No longer in draft"}</small>
    </li>)}</ul></details>
  </section>;
}

function QuestionCard({ question, index, count, onSave, onCopy }: { question: import("@/lib/api").Question; index: number; count: number; onSave: (id: string, patch: { text?: string; why_it_matters?: string; priority?: string; active?: boolean; position?: number }) => Promise<void>; onCopy: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(question.text);
  const [why, setWhy] = useState(question.why_it_matters);
  const [priority, setPriority] = useState(question.priority);
  return <article tabIndex={-1} id={"question-" + question.id} className="question-card"><div className="question-index">{String(index + 1).padStart(2, "0")}</div><div className="question-body"><div className="question-meta"><span className={`priority priority-${question.priority}`}>{question.priority} priority</span><span>{question.related_requirement_ids.length} related decision{question.related_requirement_ids.length === 1 ? "" : "s"}</span>{question.manually_reviewed && <span>Edited</span>}</div>{editing ? <div className="question-edit"><textarea aria-label="Client-facing question" value={text} onChange={(event) => setText(event.target.value)} /><input aria-label="Why this question matters" value={why} onChange={(event) => setWhy(event.target.value)} /><label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value)}><option>critical</option><option>high</option><option>medium</option><option>low</option></select></label><div><button onClick={async () => { await onSave(question.id, { text, why_it_matters: why, priority }); setEditing(false); }}>Save question</button><button onClick={() => { setText(question.text); setWhy(question.why_it_matters); setPriority(question.priority); setEditing(false); }}>Cancel</button></div></div> : <><h3>{question.text}</h3>{question.why_it_matters && <p>{question.why_it_matters}</p>}{question.options.length > 0 && <div className="question-options">{question.options.map((option) => <span key={option.value}>{option.label}</span>)}</div>}{question.help_text && <p className="question-help">{question.help_text}</p>}<details className="question-intent"><summary>Internal intent</summary><p>{question.internal_intent}</p></details></>}</div><div className="question-actions"><button className="icon-button" aria-label="Copy question" onClick={onCopy}><Clipboard size={15} /></button>{!editing && <button className="icon-button" aria-label="Edit question" onClick={() => setEditing(true)}>Edit</button>}{index > 0 && <button className="icon-button" aria-label="Move question up" onClick={() => onSave(question.id, { position: index - 1 })}>↑</button>}{index < count - 1 && <button className="icon-button" aria-label="Move question down" onClick={() => onSave(question.id, { position: index + 1 })}>↓</button>}<button className="icon-button" aria-label="Remove question" onClick={() => onSave(question.id, { active: false })}>Remove</button></div></article>;
}

function RequirementCard({ requirement, goalDescription, onSave, onViewSource }: { requirement: Requirement; goalDescription?: string; onSave: (id: string, patch: Partial<Pick<Requirement, "title" | "status">>) => Promise<void>; onViewSource: (sourceId: string, start: number, end: number) => void }) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(requirement.title);
  const [expanded, setExpanded] = useState(requirement.status !== "missing");
  return (
    <article className="requirement-card">
      <div className="requirement-top"><div className="requirement-main"><span className={`status-pill status-pill-${requirement.status}`}><span />{statusLabels[requirement.status]}</span><span className="category-label">{requirement.kind === "decision" ? "Decision" : "Requirement"}</span><span className="category-label">{requirement.category}</span><span className={`importance importance-${requirement.importance}`}>{requirement.importance} importance</span></div><button className="icon-button evidence-toggle" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? <ChevronDown size={16} /> : <ArrowRight size={15} />}</button></div>
      <div className="requirement-title-row">{editing ? <input className="edit-title" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Requirement title" /> : <h3>{requirement.title}</h3>}<div className="requirement-actions">{editing ? <><button className="save-inline" onClick={async () => { await onSave(requirement.id, { title }); setEditing(false); }}>Save</button><button className="cancel-inline" onClick={() => { setTitle(requirement.title); setEditing(false); }}>Cancel</button></> : <button className="edit-link" onClick={() => setEditing(true)}>Edit</button>}</div></div>
      {(requirement.disposition === "excluded" || requirement.review_state === "required") && <p className="uncertainty-note">{requirement.review_state === "required" ? `Scope conflict requires review. ${requirement.conflicts.join(" ")}` : "Explicitly excluded from project scope."}</p>}
      {requirement.applicability !== "applicable" && <p className="uncertainty-note">{requirement.applicability === "conditional" ? "Conditionally relevant; an earlier decision is still unresolved." : requirement.applicability === "not_applicable" ? "Not applicable based on the current project decisions." : "Applicability needs review."} {requirement.activation_reason}</p>}
      {requirement.origin === "rule_derived" && <p className="question-help">{requirement.active_parent_capability_keys.length ? `Currently supported by: ${requirement.active_parent_capability_keys.join(", ")}.` : "No capability rule currently supports this decision."}{requirement.parent_capability_keys.some((key) => !requirement.active_parent_capability_keys.includes(key)) ? ` Earlier support: ${requirement.parent_capability_keys.filter((key) => !requirement.active_parent_capability_keys.includes(key)).join(", ")}.` : ""}</p>}
      {goalDescription && <p className="question-help">Supports goal: {goalDescription}</p>}
      {requirement.description && <p className="requirement-description">{requirement.description}</p>}
      {expanded && <div className="evidence-area">{requirement.evidence.length ? requirement.evidence.map((evidence, index) => <blockquote className="evidence-quote" key={`${evidence.source_id}-${evidence.start_offset}-${index}`}><div><ShieldCheck size={14} /><span>VERIFIED SOURCE EXCERPT</span><span className="quote-offset">Characters {evidence.start_offset}–{evidence.end_offset}</span></div><p>“{evidence.quote}”</p><button className="source-link" onClick={() => onViewSource(evidence.source_id, evidence.start_offset, evidence.end_offset)}>View in original request <ArrowRight size={12} /></button></blockquote>) : <div className="missing-evidence"><CircleHelp size={14} /><span>No supporting quote. This is listed as a missing decision, not a confirmed fact.</span></div>}{requirement.uncertainty_reason && <p className="uncertainty-note">{requirement.uncertainty_reason}</p>}<div className="status-edit"><label htmlFor={`status-${requirement.id}`}>Classification</label><select id={`status-${requirement.id}`} value={requirement.status} onChange={(e) => onSave(requirement.id, { status: e.target.value as Status })}><option value="confirmed">Confirmed</option><option value="unclear">Unclear</option><option value="missing">Missing</option></select></div></div>}
    </article>
  );
}
