import { uploadPresigned } from "@vercel/blob/client";

export type Status = "confirmed" | "unclear" | "missing";
export type Project = { id: string; name: string; created_at: string; state_revision: number };
export type DecisionConflict = {
  id: string; requirement_id: string; title: string; owner: string; status: string; summary: string; source_id: string;
  details: { previous_text?: string; incoming_text?: string; category?: string;
    previous_evidence?: Evidence[]; incoming_evidence?: Evidence[] };
  impact: { component_paths: { id: string; label: string; path: string[] }[]; workflow_ids: string[];
    question_ids: string[]; capability_ids: string[] } | null;
};
type DecisionConflictsResponse = { revision: number; conflicts: DecisionConflict[] };

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isStringArray = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every(item => typeof item === "string");
const isOptionalString = (value: unknown) => value == null || typeof value === "string";

function isDecisionConflict(value: unknown): value is DecisionConflict {
  if (!isRecord(value) || !["id", "requirement_id", "title", "owner", "status", "summary", "source_id"]
    .every(key => typeof value[key] === "string")) return false;
  const details = value.details;
  if (!isRecord(details) || !["previous_text", "incoming_text", "category"]
    .every(key => isOptionalString(details[key]))) return false;
  for (const evidence of [details.previous_evidence, details.incoming_evidence]) {
    if (evidence != null && (!Array.isArray(evidence) || !evidence.every(item =>
      isRecord(item) && typeof item.source_id === "string" && typeof item.quote === "string"))) return false;
  }
  const impact = value.impact;
  return impact === null || (isRecord(impact) && Array.isArray(impact.component_paths) &&
    impact.component_paths.every(path => isRecord(path) && typeof path.id === "string" &&
      typeof path.label === "string" && isStringArray(path.path)) &&
    isStringArray(impact.workflow_ids) && isStringArray(impact.question_ids) && isStringArray(impact.capability_ids));
}

export async function getDecisionConflicts(projectId: string): Promise<DecisionConflictsResponse> {
  const result = await request<unknown>(`/api/v1/projects/${projectId}/decision-conflicts`);
  if (!isRecord(result) || !Number.isInteger(result.revision) || (result.revision as number) < 0 ||
    !Array.isArray(result.conflicts) || !result.conflicts.every(isDecisionConflict)) {
    throw new Error("Unable to load conflicts. Please retry");
  }
  return result as DecisionConflictsResponse;
}
export function reviewDecisionConflict(projectId: string, id: string, revision: number,
  action: "previous" | "incoming" | "revised" | "request_client" | "defer", text = "") {
  return request<{ revision: number; status: string }>(`/api/v1/projects/${projectId}/decision-conflicts/${id}/review`, {
    method: "POST", body: JSON.stringify({ revision, action, text }),
  });
}
export type ProjectChange = {
  id: string;
  revision: number;
  origin: string;
  operation_type: string;
  actor_id: string | null;
  affected_ids: string[];
  summary: string;
  created_at: string;
};
export type MediaLocation = { kind: string; page?: number; start_s?: number; end_s?: number; speaker?: string; uncertain?: boolean; clip_start_s?: number };
export type MediaRef = MediaLocation & { upload_id: string; filename: string; start: number; end: number; edited: boolean };
export type Source = { id: string; source_type: string; original_text: string; content_hash: string; created_at: string; media_refs?: MediaRef[] | null };
export type Excerpt = { upload_id: string; index: number; text: string; verified?: boolean };
export type Upload = { id: string; status: string; error?: string; preview?: boolean; media_type?: string; mime_mismatch?: boolean; codec?: string; parts?: (MediaLocation & { text: string; verified?: boolean })[] };
export type Evidence = { source_id: string; quote: string; start_offset: number; end_offset: number; verified: boolean };
export type Requirement = {
  id: string;
  title: string;
  description: string;
  category: string;
  status: Status;
  kind: "requirement" | "decision";
  applicability: "applicable" | "conditional" | "not_applicable" | "undecided";
  activation_reason: string;
  parent_requirement_ids: string[];
  parent_capability_keys: string[];
  active_parent_capability_keys: string[];
  canonical_value: string | string[] | number | boolean | null;
  parent_goal_id: string | null;
  importance: string;
  decision_owner: string;
  evidence: Evidence[];
  uncertainty_reason: string | null;
  origin: string;
  disposition: "included" | "excluded" | "uncertain" | "conflicting";
  review_state: "clear" | "required";
  conflicts: string[];
};
export type Goal = { id: string; identity_key: string; goal_type: "business" | "user"; description: string; status: Status; evidence: Evidence[]; uncertainty_reason: string | null; origin: string; review_state: string };
export type Workflow = { id: string; identity_key: string; actor: string; goal: string; trigger: string; preconditions: string[]; required_information: string[]; steps: string[]; expected_outcome: string; alternatives: string[]; failure_scenarios: string[]; business_rules: string[]; state_transitions: string[]; recovery_paths: string[]; acceptance_criteria: string[]; related_goal_ids: string[]; related_requirement_ids: string[]; evidence: Evidence[]; origin: string; review_state: string; uncertainty_reason: string | null };
export type WorkflowPatch = Partial<Pick<Workflow, "actor" | "goal" | "trigger" | "preconditions" | "required_information" | "steps" | "expected_outcome" | "alternatives" | "failure_scenarios" | "business_rules" | "state_transitions" | "recovery_paths" | "acceptance_criteria" | "review_state">>;
export type Question = { id: string; text: string; why_it_matters: string; priority: string; related_requirement_ids: string[]; internal_intent: string; question_type: string; options: { value: string; label: string }[]; help_text: string; manually_reviewed: boolean; active?: boolean };
export type ProjectGraph = {
  exploration_graph?: ProjectGraph;
  project_revision?: number;
  blocker_calculation_state?: "evaluated" | "not_analyzed";
  blocker_roots?: { id: string; requirement_id: string | null; root_component_id?: string; title: string; category: string; severity: string; owner: string; state: "active" | "resolved" | "conditional"; explanation: string; resolution_condition: string; evidence: Evidence[]; resolution_evidence: Evidence[]; direct_component_ids: string[]; affected_component_ids: string[]; questions: {id: string; text: string}[] }[];
  // Additional component dimensions are supplied independently of requirement status.
  nodes: { id: string; type: "requirement" | "capability" | "component" | "evidence" | "question" | "blocker"; label: string; status: string; readiness_status?: string; review_status?: string; applicability?: string; entity_role?: string; related_questions?: {id: string; text: string}[]; description: string; category?: string; evidence?: Evidence[]; provenance: string; source_requirement_ids: string[]; historical_requirement_ids?: string[]; decision_proposals?: string[]; review_issues?: { key: string; title: string; reason: string; status: string; blocks_development: boolean }[]; manually_reviewed?: boolean }[];
  edges: { id: string; source: string; target: string; source_type: string; target_type: string; type: string; blocking: boolean; explanation: string; dependency_details?: { kind?: string; rule?: string; applicability?: string; requirement_ids?: string[]; workflow_ids?: string[]; evidence?: { requirement_id: string; evidence: Evidence[] }[]; relationship_evidence?: Evidence[] } }[];
  dependency_view?: { connected_groups: string[][]; independent_component_ids: string[] };
  blockers: { id?: string; root_id?: string; classification?: string; category?: string; severity?: string; state?: string; owner?: string; activity?: string; resolution_condition?: string; evidence?: Evidence[]; component_id: string; requirement_id: string | null; root_component_id?: string | null; explanation: string; dependency_path: string[]; questions?: { id: string; text: string }[] }[];
};
export type Brief = {
  overview: string;
  objective: string;
  project_type: string;
  goals: Goal[];
  workflows: Workflow[];
  deliverables: string[];
  requirements: Requirement[];
  open_questions: Question[];
  completion_note: string;
  project_revision?: number | null;
  edited_text?: string | null;
  draft_revision?: number | null;
  review_items: { title: string; reason: string }[];
  discovery_coverage: {
    records: {
      id: string;
      capability_id: string;
      capability_key: string;
      capability_label: string;
      dimension: string;
      dimension_label: string;
      applicability: string;
      state: string;
      requirement_ids: string[];
      rationale: string;
      impact: string;
      review_state: string;
    }[];
    gaps: {
      id: string;
      capability_id: string;
      capability_key: string;
      capability_label: string;
      dimension: string;
      dimension_label: string;
      state: string;
      reason: string;
      requirement_ids: string[];
      owner: "client" | "developer" | "joint" | "external_stakeholder";
      recommended_action: "ask_client" | "developer_review" | "review_capability";
      impact: string;
    }[];
    summary: Record<string, number>;
  };
};

const API = process.env.NODE_ENV === "production" ? "/api/briefready" :
  (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000");
const GUEST_SESSION_KEY = "briefready_guest_session_v1";
const GUEST_DEVICE_KEY = "briefready_guest_device_v1";
export const AI_CONSENT_VERSION = "2026-12-v1";
let processingConsent = false;
export function setProcessingConsent(value: boolean) { processingConsent = value; }
let guestSessionPromise: Promise<void> | null = null;
let guestReady = false;

function protectedWorkspaceRequest(path: string): boolean {
  return (process.env.NODE_ENV === "production" || process.env.NEXT_PUBLIC_GUEST_SESSIONS === "true")
    && !path.startsWith("/api/v1/public/")
    && path !== "/api/v1/health" && path !== "/api/v1/upload-policy"
    && !path.startsWith("/api/v1/auth/");
}

async function ensureGuestSession(refresh = false): Promise<void> {
  if (typeof window === "undefined") throw new Error("This workspace needs a browser session.");
  if (guestSessionPromise) return guestSessionPromise;
  guestSessionPromise = (async () => {
    let legacyToken = "";
    try {
      const saved = JSON.parse(window.localStorage.getItem(GUEST_SESSION_KEY) ?? "{}") as { access_token?: string };
      legacyToken = saved.access_token ?? "";
    } catch { /* An invalid legacy value cannot recover a workspace. */ }
    const response = await fetch(`${API}/api/v1/auth/guest`, {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json", ...(legacyToken ? { Authorization: `Bearer ${legacyToken}` } : {}) },
      body: JSON.stringify({})
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new ApiError(responseError(payload.detail, response.status), response.status);
    window.localStorage.removeItem(GUEST_SESSION_KEY);
    window.localStorage.removeItem(GUEST_DEVICE_KEY);
  })();
  try { await guestSessionPromise; } finally { guestSessionPromise = null; }
}

function responseError(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (!item || typeof item !== "object") return "";
        const error = item as { loc?: unknown[]; msg?: unknown };
        const field = error.loc?.filter((part) => typeof part === "string").at(-1);
        const message = typeof error.msg === "string" ? error.msg : "";
        return [field, message].filter(Boolean).join(": ");
      })
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  if (status === 429) return "Too many requests. Please wait before retrying.";
  if (status >= 500) return "BriefReady could not complete this request. Please retry shortly.";
  return "The request could not be completed. Please check your input and retry.";
}

export type QuestionnaireLanguage = "en" | "hi" | "mr" | "bn" | "ta" | "te";
export type PublicQuestion = { id: string; text: string; question_type: string; options: { value: string; label: string }[]; help_text: string; required: boolean; translation_status: string };
export type PublicQuestionnaire = { project_name: string; introduction: string; questionnaire_revision: number; language_code: QuestionnaireLanguage; translation_status: string; questions: PublicQuestion[] };
export type QuestionnaireResponse = { id: string; client_name: string; submitted_at: string; shared_questions: { id: string; text: string }[]; question_progress?: { shared: number; answered: number; resolved: number; pending: number; invalid?: number; deferred?: number; needs_clarification: number; follow_up: number }; question_lifecycle?: { id: string; state: string }[]; repeated_question_answers?: { answer_id: string; prior_answer_id: string; reason: string }[]; removed_repetitive_questions?: { id: string; text: string; kept_id: string; kept_text: string; reason: string }[]; answers: { id: string; question_id: string; question_text: string; answer_value: unknown; answer_text: string; validation_result?: { status: string; reason?: string | null } | null; language_code: string; translated_text: string | null; corrected_translation: string | null; translation_status: string; translation_model: string | null; source_id: string }[] };
export type Readiness = { scores?: { overall: number | null; assessed_count: number; module_count: number; modules: { id: string; label: string; status: string; score: number | null; resolved_weight: number; total_weight: number; approved: boolean; reasons: string[] }[] }; project_id: string; project_revision: number; requirement_completeness: number; category_readiness: { category: string; completeness: number; resolved_weight: number; total_weight: number }[]; architecture_readiness: number | null; workflow_coverage: number | null; workflow_count: number; reviewed_workflow_count: number; architecture_component_states: Record<string, number>; development_ready: boolean; confirmed_count: number; unclear_count: number; missing_count: number; critical_blockers: { component_id: string; requirement_id: string | null; explanation: string }[]; unresolved_decisions: { id: string; title: string; status: string; importance: string }[]; current_scope_approval: string };
export type PublicApproval = { project_name: string; project_revision: number; brief_draft_revision: number | null; overview: string; edited_text: string; requirements: { id: string; title: string; description: string; status: string; disposition: string; review_state: string; evidence: { quote: string }[] }[]; deliverables: string[]; proposed_components: { label: string; description: string; status: string }[]; unresolved_decisions: string[] };

export class ApiError extends Error {
  constructor(message: string, public readonly status: number, public readonly code?: string) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const needsSession = protectedWorkspaceRequest(path);
  // Cookie presence is checked by the API; legacy tokens are exchanged once.
  if (needsSession && !guestReady) { await ensureGuestSession(); guestReady = true; }
  let response: Response;
  const send = () => {
    const headers = new Headers(init?.headers);
    if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (processingConsent) headers.set("X-BriefReady-AI-Consent", AI_CONSENT_VERSION);
    return fetch(`${API}${path}`, { ...init, headers, credentials: "include" });
  };
  try {
    response = await send();
    if (needsSession && response.status === 401) {
      await ensureGuestSession(true);
      response = await send();
    }
  } catch (cause) {
    if (cause instanceof ApiError) throw cause;
    throw new Error("The BriefReady API is unreachable. Please retry shortly.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail;
    const code = isRecord(detail) && typeof detail.code === "string" ? detail.code : undefined;
    const message = isRecord(detail) && typeof detail.message === "string"
      ? detail.message : responseError(detail, response.status);
    throw new ApiError(message, response.status, code);
  }
  return data as T;
}

export function listProjects() {
  return request<Project[]>("/api/v1/projects");
}

export function getProjectBrief(projectId: string) {
  return request<Brief>(`/api/v1/projects/${projectId}/brief`);
}

export function createProject(name: string) {
  return request<Project>("/api/v1/projects", { method: "POST", body: JSON.stringify({ name }) });
}

export function uploadPath(project: string) {
  return `/api/v1/projects/${project}/uploads`;
}

export function uploadPolicy() {
  return request<{extensions: string[]; max_bytes: number; max_seconds: number; storage_mode: "backend" | "direct_blob"}>("/api/v1/upload-policy");
}

export function previewUrl(project: string, id: string) {
  return API + uploadPath(project) + "/" + id + "/preview";
}

export function originalUrl(project: string, id: string) {
  return API + uploadPath(project) + "/" + id + "/original";
}

export async function fetchProtectedUpload(url: string): Promise<Blob> {
  const target = new URL(url, window.location.origin);
  if (target.origin !== new URL(API, window.location.origin).origin) throw new Error("Invalid upload URL.");
  if (protectedWorkspaceRequest("/api/v1/projects")) { await ensureGuestSession(); guestReady = true; }
  const response = await fetch(target, { credentials: "include" });
  if (!response.ok) throw new ApiError(responseError((await response.json().catch(() => ({}))).detail, response.status), response.status);
  return response.blob();
}

export function uploadStatus(project: string, id: string) {
  return request<Upload>(uploadPath(project) + "/" + id);
}

export async function sendFile(project: string, file: File, progress: (message: string) => void, storageMode: "backend" | "direct_blob" = "backend") {
  if (storageMode === "direct_blob") {
    const id = crypto.randomUUID().replaceAll("-", "").toLowerCase();
    const extension = file.name.slice(file.name.lastIndexOf(".") + 1).toLowerCase();
    const pathname = `briefready/${project}/${id}/original.${extension}`;
    if (protectedWorkspaceRequest("/api/v1/projects")) { await ensureGuestSession(); guestReady = true; }
    const uploaded = await uploadPresigned(pathname, file, {
      access: "private",
      handleUploadUrl: "/api/uploads/presign",
      clientPayload: JSON.stringify({ project_id: project, id, filename: file.name, size: file.size, content_type: file.type }),
      headers: processingConsent ? { "X-BriefReady-AI-Consent": AI_CONSENT_VERSION } : {},
      contentType: file.type || "application/octet-stream",
      multipart: file.size > 16 * 1024 * 1024,
      onUploadProgress: (event) => progress(`Uploading ${Math.round(event.percentage)}%`),
    });
    return request<Upload>(`${uploadPath(project)}/${id}/complete`, {
      method: "POST",
      body: JSON.stringify({ pathname: uploaded.pathname }),
    });
  }
  return new Promise<Upload>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", API + uploadPath(project) + "?filename=" + encodeURIComponent(file.name));
    xhr.responseType = "json";
    xhr.withCredentials = true;
    if (processingConsent) xhr.setRequestHeader("X-BriefReady-AI-Consent", AI_CONSENT_VERSION);
    xhr.upload.onprogress = event => progress("Uploading " + Math.round(100 * event.loaded / file.size) + "%");
    xhr.onerror = () => reject(new Error("Upload connection failed."));
    xhr.onload = () => xhr.status === 202 ? resolve(xhr.response) : reject(new Error(responseError(xhr.response?.detail, xhr.status)));
    xhr.send(file);
  });
}

export type Reevaluation = {
  previous_readiness: number | null; updated_readiness: number | null;
  modules: {id: string; before: {label: string; score: number | null; reasons: string[]} | null; after: {label: string; score: number | null; reasons: string[]} | null}[];
  requirements: {id: string; before: {title: string; status: string} | null; after: {title: string; status: string} | null}[];
  components: {id: string; before: {label: string} | null; after: {label: string} | null}[];
  relationships: {id: string}[];
  resolved_blockers: {explanation: string}[];
  current_blockers: {explanation: string}[];
  new_blockers: {explanation: string}[];
};

export async function getReevaluation(projectId: string) {
  const report = await request<Reevaluation | null>(`/api/v1/projects/${projectId}/reevaluation`);
  return report && Array.isArray(report.modules) && Array.isArray(report.requirements)
    && Array.isArray(report.components) && Array.isArray(report.resolved_blockers)
    && Array.isArray(report.current_blockers) && Array.isArray(report.new_blockers)
    && Array.isArray(report.relationships) ? report : null;
}

export function analyzeProject(projectId: string, sourceText: string, excerpts: Excerpt[] = []) {
  return request<{ project: Project; source_id: string; cache_hit: boolean; model_id: string; brief: Brief; reevaluation?: Reevaluation | null; gap_investigation: { status: string; error_category?: string } }>(
    `/api/v1/projects/${projectId}/analyses`,
    { method: "POST", body: JSON.stringify({ source_text: sourceText, source_type: "text", ...(excerpts.length ? { excerpts } : {}) }) },
  );
}

export function retrySupplementalDiscovery(projectId: string, sourceId: string) {
  return request<{ project: Project; source_id: string; cache_hit: boolean; model_id: string; brief: Brief; reevaluation?: Reevaluation | null; gap_investigation: { status: string; error_category?: string } }>(
    `/api/v1/projects/${projectId}/sources/${sourceId}/retry-discovery`,
    { method: "POST" },
  );
}

export function getProjectSources(projectId: string) {
  return request<Source[]>(`/api/v1/projects/${projectId}/sources`);
}

export function getProjectChanges(projectId: string) {
  return request<ProjectChange[]>(`/api/v1/projects/${projectId}/changes`);
}

export function getProjectArchitecture(projectId: string) {
  return request<ProjectGraph>(`/api/v1/projects/${projectId}/architecture`);
}

export function refreshProjectArchitecture(projectId: string) {
  return request<ProjectGraph>(`/api/v1/projects/${projectId}/architecture/refresh`, {method: "POST"});
}

export function updateArchitectureComponent(id: string, patch: { status?: "proposed" | "approved" | "rejected"; applicability?: "applicable" | "conditional" | "not_applicable" | "undecided"; label?: string; description?: string; acknowledge_issue_keys?: string[] }) {
  return request<ProjectGraph>(`/api/v1/architecture/components/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export function updateProjectCapability(id: string, review_state: "approved" | "rejected") {
  return request<ProjectGraph>(`/api/v1/capabilities/${id}`, { method: "PATCH", body: JSON.stringify({ review_state }) });
}

export function updateQuestion(id: string, patch: Partial<Pick<Question, "text" | "why_it_matters" | "priority" | "active">> & { position?: number }) {
  return request<{ project_id: string; project_revision: number; revision: number; questions: Question[] }>(
    `/api/v1/questions/${id}`, { method: "PATCH", body: JSON.stringify(patch) },
  );
}

export function updateRequirement(id: string, patch: { title?: string; status?: Status }) {
  return request<Requirement>(`/api/v1/requirements/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export function updateWorkflow(id: string, patch: WorkflowPatch) {
  return request<Workflow>(`/api/v1/workflows/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export function updateBrief(projectId: string, editedText: string) {
  return request<Brief>(`/api/v1/projects/${projectId}/brief`, {
    method: "PATCH",
    body: JSON.stringify({ edited_text: editedText }),
  });
}

export function getProjectReadiness(projectId: string) {
  return request<Readiness>(`/api/v1/projects/${projectId}/readiness`);
}

export function getProjectIntelligence(projectId: string) {
  return request<{project_revision: number; graph: ProjectGraph; readiness: Readiness}>(
    `/api/v1/projects/${projectId}/intelligence`
  );
}

export function createQuestionnaireLink(projectId: string, preferredLanguage: QuestionnaireLanguage = "en") {
  return request<{ id: string; url: string; expires_at: string }>(`/api/v1/projects/${projectId}/questionnaire-links`, { method: "POST", body: JSON.stringify({ expires_in_days: 14, preferred_language: preferredLanguage }) });
}

export function createApprovalLink(projectId: string) {
  return request<{ id: string; url: string; expires_at: string }>(`/api/v1/projects/${projectId}/approval-links`, { method: "POST", body: JSON.stringify({ expires_in_days: 14 }) });
}

export function revokeQuestionnaireLink(projectId: string, shareId: string) {
  return request<void>(`/api/v1/projects/${projectId}/questionnaire-links/${shareId}`, { method: "DELETE" });
}

export function revokeApprovalLink(projectId: string, linkId: string) {
  return request<void>(`/api/v1/projects/${projectId}/approval-links/${linkId}`, { method: "DELETE" });
}

export function getPublicQuestionnaire(token: string, language: QuestionnaireLanguage = "en") {
  return request<PublicQuestionnaire>(`/api/v1/public/questionnaires/${encodeURIComponent(token)}?language_code=${encodeURIComponent(language)}`);
}

export function submitPublicQuestionnaire(token: string, answers: { question_id: string; value: string | string[] | number | null; note: string; display_text?: string | null }[], client_name: string, language: QuestionnaireLanguage, idempotencyKey: string) {
  return request<{ submitted: boolean; response_id: string; project_revision: number; updated_requirement_count: number }>(`/api/v1/public/questionnaires/${encodeURIComponent(token)}/responses`, { method: "POST", headers: { "Idempotency-Key": idempotencyKey }, body: JSON.stringify({ answers, client_name, language_code: language }) });
}

export type AdaptiveAnswer = { question_id: string; value: string | string[] | number | boolean | null; note: string; reference_id?: string | null };
export type AdaptiveQuestion = Omit<PublicQuestion, "options"> & {
  visual_kind?: "style" | "palette" | "typography" | null;
  visual_kinds?: ("style" | "palette" | "typography")[];
  validation_hint?: string;
  options: { value: string; label: string; visual_index?: number | null; visual_swatches?: string[] }[];
  conflict_id?: string;
  clarification?: boolean;
  parent_id?: string | null;
  decision_id: string | null;
  target_requirement_ids: string[];
  depth: number;
  number: string;
  order: number;
  adaptive?: boolean;
  resolved: boolean;
  answer?: AdaptiveAnswer | null;
};
export type AdaptiveSession = Omit<PublicQuestionnaire, "questions"> & {
  revision: number;
  questions: AdaptiveQuestion[];
  answers: Record<string, AdaptiveAnswer>;
  unanswered_ids: string[];
  review_ids: string[];
  correction_ids: string[];
  clarification_check: { status: "unchecked" | "needs_answers" | "ready"; revision: number | null; round: number };
  limit_reached: boolean;
  complete: boolean;
  changes: { activated_ids: string[]; deactivated_ids: string[]; resolved_ids: string[] };
};

const adaptivePath = (token: string) => `/api/v1/public/questionnaires/${encodeURIComponent(token)}/adaptive-session`;
export function uploadAdaptiveReference(token: string, questionId: string, file: File) {
  return request<{ id: string }>(`${adaptivePath(token)}/reference-image?question_id=${encodeURIComponent(questionId)}`, {
    method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file,
  });
}
export function getAdaptiveSession(token: string, language: QuestionnaireLanguage) {
  return request<AdaptiveSession>(`${adaptivePath(token)}?language_code=${language}`);
}
export function saveAdaptiveAnswer(token: string, language: QuestionnaireLanguage, answer: AdaptiveAnswer, revision: number, mutationId: string) {
  return request<AdaptiveSession>(`${adaptivePath(token)}/answers?language_code=${language}`, {
    method: "POST", body: JSON.stringify({ ...answer, revision, mutation_id: mutationId }),
  });
}
export function checkAdaptiveSession(token: string, language: QuestionnaireLanguage, revision: number) {
  return request<AdaptiveSession>(`${adaptivePath(token)}/check`, {
    method: "POST", body: JSON.stringify({ revision, language_code: language }),
  });
}
export function submitAdaptiveSession(token: string, language: QuestionnaireLanguage, clientName: string, revision: number, idempotencyKey: string) {
  return request<{ submitted: boolean }>(`${adaptivePath(token)}/submit`, {
    method: "POST", headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ revision, client_name: clientName, language_code: language }),
  });
}

export function deduplicateResponseQuestions(projectId: string, responseId: string) {
  return request<{ removed: { id: string; text: string; kept_id: string; kept_text: string; reason: string }[] }>(
    `/api/v1/projects/${projectId}/questionnaire-responses/${responseId}/deduplicate`, { method: "POST" }
  );
}

export function getQuestionnaireResponses(projectId: string) {
  return request<QuestionnaireResponse[]>(`/api/v1/projects/${projectId}/questionnaire-responses`);
}

export function correctQuestionnaireTranslation(projectId: string, answerId: string, translatedText: string) {
  return request<QuestionnaireResponse>(`/api/v1/projects/${projectId}/questionnaire-answers/${answerId}/translation`, { method: "PATCH", body: JSON.stringify({ translated_text: translatedText }) });
}

export function getPublicApproval(token: string) {
  return request<PublicApproval>(`/api/v1/public/approvals/${encodeURIComponent(token)}`);
}

export function submitPublicApproval(token: string, body: { client_name: string; decision: "approved" | "changes_requested"; comment: string }, idempotencyKey: string) {
  return request<{ recorded: boolean; approval_id: string; decision: string }>(`/api/v1/public/approvals/${encodeURIComponent(token)}`, { method: "POST", headers: { "Idempotency-Key": idempotencyKey }, body: JSON.stringify(body) });
}
