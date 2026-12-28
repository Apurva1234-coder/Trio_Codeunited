"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import InteractiveFluidBackground from "@/components/InteractiveFluidBackground";
import ProjectInformation from "@/components/ProjectInformation";
import ProjectReadinessDashboard from "@/components/ProjectReadinessDashboard";
import DecisionReview from "@/components/DecisionReview";
import ReevaluationReport from "@/components/ReevaluationReport";
import WorkflowReview from "@/components/WorkflowReview";
import WorkflowPreview from "@/components/WorkflowPreview";
import ShareLink, { copyToClipboard } from "@/components/ShareLink";
import AnalysisCompanion, { type AnalysisStage } from "@/components/AnalysisCompanion";
import AnalysisReview from "@/components/AnalysisReview";
import {
  ArrowDownToLine,
  ArrowDown,
  ArrowUp,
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
  Link2,
  LoaderCircle,
  Menu,
  Pencil,
  MessageSquareText,
  Plus,
  Search,
  ShieldCheck,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import {
  ApiError,
  analyzeProject,
  createProject,
  getProjectSources,
  getProjectIntelligence,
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
  type WorkflowPatch,
  type QuestionnaireResponse,
} from "@/lib/api";

import { MediaInput, type Attachment, prepare, selected } from "@/components/MediaInput";

const ArchitectureGraph = dynamic(() => import("@/components/ArchitectureGraph"), { ssr: false });

type Tab = "brief" | "requirements" | "workflows" | "architecture" | "questions" | "conflicts" | "source";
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
  const [tab, setTabState] = useState<Tab>("brief");
  const [openConflictCount, setOpenConflictCount] = useState<number | null>(null);
  const [sourceOpen, setSourceOpen] = useState(false);
  function setTab(next: Tab) {
    if (next === "source") { setSourceOpen(true); return; }
    setTabState(next);
  }
  function openProjectInformation() {
    const source = projectSources[0];
    setSourceId(source?.id);
    setOriginalSource(source?.original_text ?? originalSource);
    setSourceRange(null);
    setSourceOpen(true);
  }
  function navigateRequirement(id: string) {
    setSourceOpen(false); setFilter("all"); setTab("requirements");
    requestAnimationFrame(() => document.getElementById("requirement-" + id)?.scrollIntoView({ block: "center" }));
  }
  function navigateQuestion(id: string) {
    setTab("questions");
    requestAnimationFrame(() => document.getElementById("question-" + id)?.focus());
  }
  const [filter, setFilter] = useState<Status | "all">("all");
  const [busy, setBusy] = useState(false);
  const [analysisStage, setAnalysisStage] = useState<AnalysisStage | null>(null);
  const [revealAnalysis, setRevealAnalysis] = useState(false);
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
  const [questionnaireResponses, setQuestionnaireResponses] = useState<QuestionnaireResponse[]>([]);
  const [translationDrafts, setTranslationDrafts] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!revealAnalysis) return;
    const timer = window.setTimeout(() => setRevealAnalysis(false), 400);
    return () => window.clearTimeout(timer);
  }, [revealAnalysis]);

  function startNewProject() {
    setSourceOpen(false);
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
      .then((items) => { setProjects(items); setApiOnline(true); })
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
        const [updatedBrief, responses, intelligence, sources] = await Promise.all([
          getProjectBrief(activeProjectId!).catch((cause: unknown) => {
            if (cause instanceof ApiError && cause.status === 409) return null;
            throw cause;
          }), getQuestionnaireResponses(activeProjectId!),
          getProjectIntelligence(activeProjectId!), getProjectSources(activeProjectId!),
        ]);
        if (cancelled || epoch !== refreshEpoch.current()) return;
        setProjectSources(sources);
        setBrief(updatedBrief);
        setQuestionnaireResponses(responses);
        refreshEpoch.advance();
        setArchitecture(intelligence.graph);
        setReadiness(intelligence.readiness);
        setGraphWarning("");
      } catch {
        if (!cancelled && epoch === refreshEpoch.current()) setGraphWarning("Refresh failed. Blocker calculation and readiness may be stale. Showing the last available project snapshot.");
      }
    }
    void (async () => {
      const responses = await getQuestionnaireResponses(activeProjectId);
      if (cancelled) return;
      setQuestionnaireResponses(responses);
    })().catch(() => {});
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
    setAnalysisStage("preparing");
    try {
      const project = activeProject ?? await createProject(projectName.trim());
      if (!activeProject) {
        setActiveProject(project);
        setProjects((current) => [project, ...current]);
      }
      if (pending) {
        setAnalysisStage("extracting");
        await prepare(project.id, files, setFiles);
        return;
      }
      setAnalysisStage("analyzing");
      const result = await analyzeProject(project.id, sourceText, excerpts);
      if (!result.brief?.requirements?.length) {
        throw new Error("Analysis returned no verified requirements. Your input is still here; please retry.");
      }
      setAnalysisStage("finishing");
      setReevaluation(result.reevaluation ?? null);
      const discoveryIncomplete = ["failed", "skipped_state_changed"].includes(result.gap_investigation?.status);
      setAnalysisIncomplete(discoveryIncomplete);
      setAddingInformation(false);
      setActiveProject(result.project);
      setBrief(result.brief);
      setBriefEdits(result.brief.edited_text ?? null);
      const [sources, intelligence] = await Promise.all([getProjectSources(project.id), getProjectIntelligence(project.id)]);
      setReadiness(intelligence.readiness);
      setProjectSources(sources);
      refreshEpoch.advance();
      setArchitecture(intelligence.graph);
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
      setAnalysisStage("complete");
      // Leave a short moment for the completion pose before opening the brief.
      await new Promise<void>(resolve => window.setTimeout(resolve,
        window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 120 : 900));
      setRevealAnalysis(true);
      setSourceText("");
      setFiles([]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn't analyze this request.");
      setApiOnline(true);
    } finally {
      setAnalysisStage(null);
      setBusy(false);
    }
  }

  async function retryDiscovery() {
    if (!activeProject || !sourceId) return;
    setBusy(true);
    setAnalysisStage("discovery");
    setError("");
    try {
      const result = await retrySupplementalDiscovery(activeProject.id, sourceId);
      const discoveryIncomplete = ["failed", "skipped_state_changed"].includes(result.gap_investigation?.status);
      const [sources, intelligence] = await Promise.all([
        getProjectSources(activeProject.id),
        getProjectIntelligence(activeProject.id),
      ]);
      setActiveProject(result.project);
      setBrief(result.brief);
      setBriefEdits(result.brief.edited_text ?? null);
      setProjectSources(sources);
      setArchitecture(intelligence.graph);
      setReadiness(intelligence.readiness);
      setReevaluation(result.reevaluation ?? null);
      setAnalysisIncomplete(discoveryIncomplete);
      setNotice(discoveryIncomplete
        ? "Gemini's deeper discovery is still unavailable. Your saved project and questions are unchanged. You can retry later."
        : "Deeper discovery completed. Review the updated questions and brief.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn't retry deeper discovery.");
    } finally {
      setAnalysisStage(null);
      setBusy(false);
    }
  }

  async function openProject(project: Project, preserveTab = false) {
    setSourceOpen(false);
    setAddingInformation(false);
    setReevaluation(null);
    setFiles([]);
    setSourceText("");
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const [loadedBrief, sources] = await Promise.all([
        getProjectBrief(project.id).catch((cause: unknown) => {
          if (cause instanceof ApiError && cause.status === 409) return null;
          throw cause;
        }),
        getProjectSources(project.id),
      ]);
      if (!loadedBrief) {
        setActiveProject(project);
        setBrief(null);
        setProjectName(project.name);
        setProjectSources(sources);
        setSourceId(sources.at(-1)?.id);
        setSourceText(sources.at(-1)?.original_text ?? "");
        setReadiness(null);
        setArchitecture(null);
        setMobileNav(false);
        setError("This project has no completed analysis yet. Review the saved request and retry.");
        return;
      }
      const intelligence = await getProjectIntelligence(project.id);
      setActiveProject(project);
      setQuestionnaireResponses([]);
      setTranslationDrafts({});
      setClientLink("");
      setClientLinkId("");
      setBrief(loadedBrief);
      setBriefEdits(loadedBrief.edited_text ?? null);
      setProjectSources(sources);
      refreshEpoch.advance();
      setArchitecture(intelligence.graph);
      setReadiness(intelligence.readiness);
      setSourceId(sources.at(-1)?.id);
      setOriginalSource(sources.at(-1)?.original_text ?? "");
      setSourceRange(null);
      setProjectName(project.name);
      if (!preserveTab) setTab("brief");
      setMobileNav(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to open this project.");
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string, label: string) {
    if (await copyToClipboard(text)) {
      setError("");
      setNotice(`${label} copied to clipboard.`);
    } else {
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

  async function syncIntelligence(projectId: string) {
    const epoch = refreshEpoch.current();
    const snapshot = await getProjectIntelligence(projectId);
    if (epoch !== refreshEpoch.current()) return;
    setArchitecture(snapshot.graph);
    setReadiness(snapshot.readiness);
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
        await syncIntelligence(activeProject.id);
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
      setBrief(await getProjectBrief(activeProject.id));
      await syncIntelligence(activeProject.id);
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
      await refreshProjectArchitecture(activeProject.id);
      if (epoch !== refreshEpoch.current()) return;
      await syncIntelligence(activeProject.id);
      setBrief(await getProjectBrief(activeProject.id));
      setNotice("Architecture refreshed from current requirements.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to refresh architecture.");
    }
  }

  async function reviewComponent(id: string, status?: "approved" | "rejected", acknowledgeIssueKeys?: string[], applicability?: "applicable" | "conditional" | "not_applicable" | "undecided") {
    try {
      const epoch = refreshEpoch.advance();
      await updateArchitectureComponent(id, {
        ...(status ? { status } : {}),
        ...(applicability ? { applicability } : {}),
        ...(acknowledgeIssueKeys ? { acknowledge_issue_keys: acknowledgeIssueKeys } : {}),
      });
      if (epoch !== refreshEpoch.current()) return;
      if (activeProject) {
        await syncIntelligence(activeProject.id);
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
      await updateProjectCapability(id, reviewState);
      if (epoch !== refreshEpoch.current()) return;
      if (activeProject) {
        setBrief(await getProjectBrief(activeProject.id));
        await syncIntelligence(activeProject.id);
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
      if (activeProject) {
        setActiveProject({ ...activeProject, state_revision: result.project_revision });
        refreshEpoch.advance();
        try {
          await syncIntelligence(activeProject.id);
        } catch {
          setError("Question saved, but the project overview could not be refreshed.");
        }
      }
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save this question.");
      return false;
    }
  }

  async function saveBriefEdits() {
    if (!activeProject || briefEdits === null) return;
    try {
      const saved = await updateBrief(activeProject.id, briefEdits);
      setBrief(saved);
      await syncIntelligence(activeProject.id);
      setNotice("Brief edits saved to this project.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to save brief edits.");
    }
  }

  async function makeClientLink() {
    if (!activeProject) return;
    try {
      const share = await createQuestionnaireLink(activeProject.id);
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
      const [responses, updatedBrief, intelligence] = await Promise.all([
        getQuestionnaireResponses(activeProject.id), getProjectBrief(activeProject.id),
        getProjectIntelligence(activeProject.id),
      ]);
      setQuestionnaireResponses(responses);
      setBrief(updatedBrief);
      refreshEpoch.advance();
      setArchitecture(intelligence.graph);
      setReadiness(intelligence.readiness);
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
      await syncIntelligence(activeProject.id);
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
      await syncIntelligence(activeProject.id);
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
      <InteractiveFluidBackground />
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
          {!brief || addingInformation || analysisStage === "finishing" || analysisStage === "complete" ? (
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
                  {analysisStage && <AnalysisCompanion stage={analysisStage} source={sourceText} attachmentCount={files.length} />}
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
            <div className={revealAnalysis ? "results-view analysis-results-reveal" : "results-view"}>
              {error && <div className="alert alert-error result-alert" role="alert"><X size={15} />{error}</div>}
              {notice && <div className={`alert ${analysisIncomplete ? "alert-warning" : "alert-success"} result-alert`} role="status"><Check size={15} />{notice}</div>}
              <div className="result-heading">
                <div><div className="eyebrow"><Sparkles size={14} /> PROJECT ANALYSIS</div><div className="project-title-with-info"><h1>{activeProject?.name ?? projectName}</h1><button className="icon-button project-information-trigger" aria-label="View project information" aria-describedby="project-information-tooltip" onClick={openProjectInformation}><FileText size={17} aria-hidden="true" /><ChevronDown size={12} aria-hidden="true" /><span id="project-information-tooltip" role="tooltip">View project information</span></button></div><p>Review the source-backed findings and resolve the open decisions.</p></div>
                <div>{analysisIncomplete && sourceId && <button className="secondary-button" disabled={busy} onClick={retryDiscovery}>{busy ? "Retrying deeper discovery…" : "Retry deeper discovery"}</button>} <button className="secondary-button" onClick={() => {setProjectName(activeProject?.name ?? ""); setSourceText(""); setFiles([]); setError(""); setNotice(""); setAddingInformation(true);}}>Add information / reevaluate</button>
                <button className="secondary-button" onClick={startNewProject}><Plus size={15} /> New brief</button></div>
              </div>
              {analysisStage === "discovery" && <AnalysisCompanion stage={analysisStage} source={originalSource} attachmentCount={0} />}
              {reevaluation && <ReevaluationReport report={reevaluation} brief={brief} graph={architecture} currentReadiness={readiness?.scores?.overall ?? null} onRequirement={navigateRequirement} />}
              {readiness ? <ProjectReadinessDashboard brief={brief} readiness={readiness} graph={architecture} counts={counts}
                onFilter={status => { setFilter(status); setTab("requirements"); }} onRequirement={navigateRequirement} onQuestion={navigateQuestion} />
                : <section className="project-readiness"><p>Project readiness is unavailable.</p></section>}
              <div className="results-tabs" role="tablist" aria-label="Project analysis views">
                <button role="tab" aria-selected={tab === "brief"} className={tab === "brief" ? "tab-active" : ""} onClick={() => setTab("brief")}><FileText size={15} />Project brief</button>
                <button role="tab" aria-selected={tab === "requirements"} className={tab === "requirements" ? "tab-active" : ""} onClick={() => setTab("requirements")}><Layers3 size={15} />Requirements <span>{brief.requirements.length}</span></button>
              <button role="tab" aria-selected={tab === "workflows"} className={tab === "workflows" ? "tab-active" : ""} onClick={() => setTab("workflows")}><GitBranch size={15} />Workflows <span>{brief.workflows.length}</span></button>
              <button role="tab" aria-selected={tab === "architecture"} className={tab === "architecture" ? "tab-active" : ""} onClick={() => setTab("architecture")}><Layers3 size={15} />Architecture <span>{architecture?.nodes.filter((node) => node.type === "component").length ?? 0}</span></button>
              <button role="tab" aria-selected={tab === "questions"} className={tab === "questions" ? "tab-active" : ""} onClick={() => setTab("questions")}><MessageSquareText size={15} />Questions <span>{brief.open_questions.length}</span></button>
                <button role="tab" aria-selected={tab === "conflicts"} className={tab === "conflicts" ? "tab-active" : ""} onClick={() => setTab("conflicts")}><ShieldAlert size={15} />Conflicts &amp; Reviews <span>{activeProjectId && openConflictCount != null ? openConflictCount : "—"}</span></button>
                <div className="tabs-spacer" />
              </div>
              {tab === "brief" && approvalLink && <ShareLink url={approvalLink} kind="approval" onRevoke={revokeClientApprovalLink} />}
              {tab === "brief" && <div className="project-brief-editor">
                <div className="brief-editor-card">
                  <div className="project-brief-toolbar"><div><FileText size={16} /><strong>Editable brief</strong><span>Markdown</span></div>
                    <div className="project-brief-actions">
                      <button disabled={briefEdits === null} onClick={saveBriefEdits}><Check size={14} />Save edits</button>
                      <button onClick={() => copy(briefEdits ?? briefText, "Project brief")}><Clipboard size={14} />Copy brief</button>
                      <button onClick={downloadBrief}><ArrowDownToLine size={14} />Download Markdown</button>
                      <button disabled={!activeProject} onClick={makeApprovalLink}><BadgeCheck size={14} />Create review link</button>
                    </div>
                  </div>
                  <textarea className="brief-editor" value={briefEdits ?? briefText} onChange={event => setBriefEdits(event.target.value)} aria-label="Edit generated project brief" />
                </div>
              </div>}
              {tab === "requirements" && <div className="requirement-panel"><div className="panel-heading"><div><h2>Requirement review</h2><p>Select a finding to inspect its source evidence. You can edit the title or status.</p></div><label className="filter-select"><span className="sr-only">Filter requirements by status</span><select value={filter} onChange={(e) => setFilter(e.target.value as Status | "all")}><option value="all">All statuses</option><option value="confirmed">Confirmed</option><option value="unclear">Unclear</option><option value="missing">Missing</option></select><ChevronDown size={14} /></label></div>
                <AnalysisReview findings={brief.review_items} />
                <div className="requirement-list">{filteredRequirements.map((item) => <RequirementCard key={item.id} requirement={item} goalDescription={brief.goals.find((goal) => goal.id === item.parent_goal_id)?.description} onSave={saveRequirement} onViewSource={(sourceId, start, end) => { const source = projectSources.find((candidate) => candidate.id === sourceId); if (source) { setSourceId(source.id); setOriginalSource(source.original_text); } setSourceRange([start, end]); setTab("source"); }} />)}{!filteredRequirements.length && <div className="empty-state"><Layers3 size={22} /><strong>No requirements in this filter</strong><span>Try another status or inspect the full list.</span></div>}</div>
              </div>}
              {tab === "workflows" && <WorkflowReview workflows={brief.workflows} goals={brief.goals} onSave={saveWorkflow} onViewSource={(sourceId, start, end) => {
                const source = projectSources.find((candidate) => candidate.id === sourceId);
                if (source) { setSourceId(source.id); setOriginalSource(source.original_text); }
                setSourceRange([start, end]); setTab("source");
              }} />}
              {tab === "architecture" && <div className="architecture-panel"><div className="panel-heading"><div><h2>Proposed project architecture</h2><p>Logical components are derived from verified requirements. Select a node to inspect its links and unresolved blockers.</p></div></div>{graphWarning && <p role="alert">{graphWarning}</p>}{architecture ? <ArchitectureGraph project={activeProjectId!} requirements={brief.requirements} sources={projectSources} onEvidence={(source, range) => {
                setSourceId(source.id); setOriginalSource(source.original_text); setSourceRange(range); setTab("source");
                requestAnimationFrame(() => document.querySelector(".source-highlight")?.scrollIntoView({block: "center"}));
              }} onQuestion={id => { setTab("questions"); requestAnimationFrame(() => document.getElementById("question-" + id)?.focus()); }} key={activeProjectId} graph={architecture} onRefresh={refreshArchitecture} onReview={reviewComponent} onReviewCapability={reviewCapability} /> : <div className="graph-empty">Loading project architecture…</div>}</div>}
              {tab === "questions" && <div className="question-panel"><div className="panel-heading"><div><h2>Clarification questions</h2><p>Review the current open questions before sharing the next client link.</p></div><div className="question-toolbar"><button className="secondary-button" onClick={() => copy(brief.open_questions.map((q, i) => `${i + 1}. ${q.text}`).join("\n"), "Clarification questions")}><Clipboard size={14} />Copy questions</button><button className="primary-button" disabled={!activeProject || !brief.open_questions.length} onClick={makeClientLink}><Link2 size={15} aria-hidden="true" />Create client link</button></div></div>{clientLink && <ShareLink url={clientLink} kind="questionnaire" onRevoke={revokeClientLink} />}{questionnaireResponses[0] && <QuestionHistory response={questionnaireResponses[0]} openQuestions={brief.open_questions} />}<div className="question-list">{brief.open_questions.map((question, index) => <QuestionCard key={question.id} question={question} index={index} count={brief.open_questions.length} onSave={saveQuestion} onCopy={() => copy(question.text, "Question")} />)}{!brief.open_questions.length && <div className="empty-state"><Check size={22} /><strong>{questionnaireResponses.length && !questionnaireResponses[0].question_progress?.pending && !brief.requirements.some(r => r.applicability === "applicable" && r.disposition !== "excluded" && ["client", "joint"].includes(r.decision_owner) && ["missing", "unclear"].includes(r.status)) ? "All clarification questions resolved. No further client input is required at this stage." : "No clarification questions currently queued"}</strong>{!questionnaireResponses.length && <span>No questions are currently queued for the client.</span>}</div>}</div><section className="responses-panel"><div className="panel-heading"><div><h3>Client responses</h3><p>Original answers are preserved. Review English translations before relying on them.</p></div><button className="secondary-button" onClick={loadQuestionnaireResponses}>Load responses</button></div>{questionnaireResponses.map((response) => <article className="response-card" key={response.id}><strong>{response.client_name || "Client"}</strong><small>{new Date(response.submitted_at).toLocaleString()}</small>{response.answers.map((answer) => <div className="response-answer" key={answer.id}><b>{repeatedResponseQuestions(response).has(answer.id) ? "Additional answer to the repeated question" : answer.question_text}</b><span>Original ({answer.language_code}): {answer.answer_text || String(answer.answer_value ?? "")}</span>{answer.validation_result && <small>Validation · {answer.validation_result.status}{answer.validation_result.reason ? ` · ${answer.validation_result.reason}` : ""}</small>}{answer.language_code !== "en" && <label>English translation<textarea placeholder="Translation pending" value={translationDrafts[answer.id] ?? answer.corrected_translation ?? answer.translated_text ?? ""} onChange={(event) => setTranslationDrafts((current) => ({ ...current, [answer.id]: event.target.value }))} rows={2} /></label>}<small>Translation status: {answer.translation_status}{answer.translation_model ? ` · ${answer.translation_model}` : ""}</small>{answer.language_code !== "en" && <button className="secondary-button" disabled={!(translationDrafts[answer.id] ?? answer.corrected_translation ?? answer.translated_text ?? "").trim()} onClick={() => saveTranslationCorrection(answer.id)}>Save translation correction</button>}</div>)}<div className="response-answer"><b>Repeated questions in this response</b>{response.answers.filter(answer => repeatedResponseQuestions(response).has(answer.id)).map(answer => <div key={answer.id}><span>Grouped · {answer.question_text}</span><small>Original answer preserved · {answer.answer_text || String(answer.answer_value ?? "")}</small></div>)}{!repeatedResponseQuestions(response).size && <span>No repeated answer questions found.</span>}<b>Active questions removed</b>{response.removed_repetitive_questions?.length
 ? response.removed_repetitive_questions.map(item => <div key={item.id}><span>Removed · {item.text}</span><small>Kept · {item.kept_text} — {item.reason}</small></div>)
 : <span>No repetitive questions removed.</span>}</div></article>)}{!questionnaireResponses.length && <p className="empty-inline">No responses loaded yet.</p>}</section></div>}
              <div hidden={tab !== "conflicts"}>
                {activeProjectId ? <DecisionReview key={activeProjectId} projectId={activeProjectId} refreshKey={refreshEpoch.current()}
                  onCount={setOpenConflictCount} onChanged={() => { if (activeProject) void openProject(activeProject, true); }} />
                  : <p>Conflict reviews are unavailable for this draft.</p>}
              </div>
              {sourceOpen && <ProjectInformation projectId={activeProject?.id} sources={projectSources} sourceId={sourceId} original={originalSource} range={sourceRange}
                onSelect={source => { setSourceId(source.id); setOriginalSource(source.original_text); setSourceRange(null); }}
                onClose={() => setSourceOpen(false)} onCopy={copy} />}
              <div className="result-footnote"><ShieldCheck size={14} /><span>BriefReady can organize evidence, but the freelancer makes the final scope decisions.</span><span className="footnote-spacer" /><span>Analysis is saved to this project</span></div>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}

function repeatedResponseQuestions(response: QuestionnaireResponse) {
  return new Map((response.repeated_question_answers ?? []).map(item => [item.answer_id, item.prior_answer_id]));
}

function QuestionHistory({ response, openQuestions }: { response: QuestionnaireResponse; openQuestions: import("@/lib/api").Question[] }) {
  const shared = response.shared_questions ?? [];
  const answeredIds = new Set(response.answers.map((answer) => answer.question_id));
  const openIds = new Set(openQuestions.map((question) => question.id));
  if (!shared.length) return null;
  const answered = shared.filter((question) => answeredIds.has(question.id)).length;
  const progress = response.question_progress;
  const states = new Map((response.question_lifecycle ?? []).map(item => [item.id, item.state]));
  return <section className="question-history" aria-label="Last shared questionnaire">
    <div className="history-kicker">LAST CLIENT SUBMISSION</div>
    <div className="history-stats"><span><b>{shared.length}</b> shared</span><span><b>{answered}</b> answered</span><span><b>{progress?.resolved ?? 0}</b> resolved</span>{!!progress?.pending && <span><b>{progress.pending}</b> awaiting validation</span>}<span><b>{progress?.needs_clarification ?? 0}</b> need clarification</span>{!!progress?.invalid && <span><b>{progress.invalid}</b> invalid</span>}{!!progress?.deferred && <span><b>{progress.deferred}</b> deferred</span>}<span><b>{progress?.follow_up ?? 0}</b> new follow-ups</span></div>
    <p>The Questions badge shows the current actionable draft. Submission history is preserved.</p>
    <details><summary>View shared questions</summary><ul>{shared.map((question) => <li key={question.id}>
      <span>{question.text}</span><small>{answeredIds.has(question.id) ? "Answered" : "Unanswered"} · {(states.get(question.id) ?? (openIds.has(question.id) ? "open" : "superseded")).replaceAll("_", " ")}</small>
    </li>)}</ul></details>
  </section>;
}

function QuestionCard({ question, index, count, onSave, onCopy }: { question: import("@/lib/api").Question; index: number; count: number; onSave: (id: string, patch: { text?: string; why_it_matters?: string; priority?: string; active?: boolean; position?: number }) => Promise<boolean>; onCopy: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(question.text);
  const [why, setWhy] = useState(question.why_it_matters);
  const [priority, setPriority] = useState(question.priority);
  return <article tabIndex={-1} id={"question-" + question.id} className="question-card"><div className="question-index">{String(index + 1).padStart(2, "0")}</div><div className="question-body"><div className="question-meta"><span className={`priority priority-${question.priority}`}>{question.priority} priority</span><span>{question.related_requirement_ids.length} related decision{question.related_requirement_ids.length === 1 ? "" : "s"}</span>{question.manually_reviewed && <span>Edited</span>}</div>{editing ? <div className="question-edit"><textarea aria-label="Client-facing question" value={text} onChange={(event) => setText(event.target.value)} /><input aria-label="Why this question matters" value={why} onChange={(event) => setWhy(event.target.value)} /><label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value)}><option>critical</option><option>high</option><option>medium</option><option>low</option></select></label><div><button onClick={async () => { if (await onSave(question.id, { text, why_it_matters: why, priority })) setEditing(false); }}>Save question</button><button onClick={() => { setText(question.text); setWhy(question.why_it_matters); setPriority(question.priority); setEditing(false); }}>Cancel</button></div></div> : <><h3>{question.text}</h3>{question.why_it_matters && <p>{question.why_it_matters}</p>}{question.options.length > 0 && <div className="question-options">{question.options.map((option) => <span key={option.value}>{option.label}</span>)}</div>}{question.help_text && <p className="question-help">{question.help_text}</p>}<details className="question-intent"><summary>Internal intent</summary><p>{question.internal_intent}</p></details></>}</div><div className="question-actions"><button className="icon-button" aria-label="Copy question" onClick={onCopy}><Clipboard size={15} /></button>{!editing && <button className="icon-button" aria-label="Edit question" onClick={() => setEditing(true)}><Pencil size={15} aria-hidden="true" />Edit</button>}{index > 0 && <button className="icon-button" aria-label="Move question up" onClick={() => onSave(question.id, { position: index - 1 })}><ArrowUp size={15} aria-hidden="true" /></button>}{index < count - 1 && <button className="icon-button" aria-label="Move question down" onClick={() => onSave(question.id, { position: index + 1 })}><ArrowDown size={15} aria-hidden="true" /></button>}<button className="icon-button" aria-label="Remove question" onClick={() => onSave(question.id, { active: false })}><Trash2 size={15} aria-hidden="true" />Remove</button></div></article>;
}

function RequirementCard({ requirement, goalDescription, onSave, onViewSource }: { requirement: Requirement; goalDescription?: string; onSave: (id: string, patch: Partial<Pick<Requirement, "title" | "status">>) => Promise<void>; onViewSource: (sourceId: string, start: number, end: number) => void }) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(requirement.title);
  const [expanded, setExpanded] = useState(requirement.status !== "missing");
  return (
    <article className="requirement-card" id={"requirement-" + requirement.id}>
      <div className="requirement-top"><div className="requirement-main"><span className={`status-pill status-pill-${requirement.status}`}><span />{statusLabels[requirement.status]}</span><span className="category-label">{requirement.kind === "decision" ? "Decision" : "Requirement"}</span><span className="category-label">{requirement.category}</span><span className={`importance importance-${requirement.importance}`}>{requirement.importance} importance</span></div><button className="icon-button evidence-toggle" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? <ChevronDown size={16} /> : <ArrowRight size={15} />}</button></div>
      <div className="requirement-title-row">{editing ? <input className="edit-title" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Requirement title" /> : <h3>{requirement.title}</h3>}<div className="requirement-actions">{editing ? <><button className="save-inline" onClick={async () => { await onSave(requirement.id, { title }); setEditing(false); }}>Save</button><button className="cancel-inline" onClick={() => { setTitle(requirement.title); setEditing(false); }}>Cancel</button></> : <button className="edit-link" onClick={() => setEditing(true)}><Pencil size={13} aria-hidden="true" />Edit</button>}</div></div>
      {(requirement.disposition === "excluded" || requirement.review_state === "required") && <p className="uncertainty-note">{requirement.review_state === "required" ? `Scope conflict requires review. ${requirement.conflicts.join(" ")}` : "Explicitly excluded from project scope."}</p>}
      {requirement.applicability !== "applicable" && <p className="uncertainty-note">{requirement.applicability === "conditional" ? "Conditionally relevant; an earlier decision is still unresolved." : requirement.applicability === "not_applicable" ? "Not applicable based on the current project decisions." : "Applicability needs review."} {requirement.activation_reason}</p>}
      {requirement.origin === "rule_derived" && <p className="question-help">{requirement.active_parent_capability_keys.length ? `Currently supported by: ${requirement.active_parent_capability_keys.join(", ")}.` : "No capability rule currently supports this decision."}{requirement.parent_capability_keys.some((key) => !requirement.active_parent_capability_keys.includes(key)) ? ` Earlier support: ${requirement.parent_capability_keys.filter((key) => !requirement.active_parent_capability_keys.includes(key)).join(", ")}.` : ""}</p>}
      {goalDescription && <p className="question-help">Supports goal: {goalDescription}</p>}
      {requirement.description && <p className="requirement-description">{requirement.description}</p>}
      {expanded && <div className="evidence-area">{requirement.evidence.length ? requirement.evidence.map((evidence, index) => <blockquote className="evidence-quote" key={`${evidence.source_id}-${evidence.start_offset}-${index}`}><div><ShieldCheck size={14} /><span>VERIFIED SOURCE EXCERPT</span><span className="quote-offset">Characters {evidence.start_offset}–{evidence.end_offset}</span></div><p>“{evidence.quote}”</p><button className="source-link" onClick={() => onViewSource(evidence.source_id, evidence.start_offset, evidence.end_offset)}>View in original request <ArrowRight size={12} /></button></blockquote>) : <div className="missing-evidence"><CircleHelp size={14} /><span>No supporting quote. This is listed as a missing decision, not a confirmed fact.</span></div>}{requirement.uncertainty_reason && <p className="uncertainty-note">{requirement.uncertainty_reason}</p>}<div className="status-edit"><label htmlFor={`status-${requirement.id}`}>Classification</label><select id={`status-${requirement.id}`} value={requirement.status} onChange={(e) => onSave(requirement.id, { status: e.target.value as Status })}><option value="confirmed">Confirmed</option><option value="unclear">Unclear</option><option value="missing">Missing</option></select></div></div>}
    </article>
  );
}
