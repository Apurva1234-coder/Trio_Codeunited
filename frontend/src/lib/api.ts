export type Status = "confirmed" | "unclear" | "missing";
export type Project = { id: string; name: string; created_at: string; state_revision: number };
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
export type Source = { id: string; source_type: string; original_text: string; content_hash: string; created_at: string };
export type Evidence = { source_id: string; quote: string; start_offset: number; end_offset: number; verified: boolean };
export type Requirement = {
  id: string;
  title: string;
  description: string;
  category: string;
  status: Status;
  importance: string;
  decision_owner: string;
  evidence: Evidence[];
  uncertainty_reason: string | null;
  origin: string;
  disposition: "included" | "excluded" | "uncertain" | "conflicting";
  review_state: "clear" | "required";
  conflicts: string[];
};
export type Question = { id: string; text: string; why_it_matters: string; priority: string; related_requirement_ids: string[]; internal_intent: string; question_type: string; options: { value: string; label: string }[]; help_text: string; manually_reviewed: boolean; active?: boolean };
export type ProjectGraph = {
  nodes: { id: string; type: "requirement" | "capability" | "component"; label: string; status: string; review_status?: string; description: string; provenance: string; source_requirement_ids: string[]; manually_reviewed?: boolean }[];
  edges: { id: string; source: string; target: string; source_type: string; target_type: string; type: string; blocking: boolean; explanation: string }[];
  blockers: { component_id: string; requirement_id: string; explanation: string }[];
};
export type Brief = {
  overview: string;
  objective: string;
  project_type: string;
  deliverables: string[];
  requirements: Requirement[];
  open_questions: Question[];
  completion_note: string;
  project_revision?: number | null;
  edited_text?: string | null;
  draft_revision?: number | null;
  review_items: { title: string; reason: string }[];
};

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  } catch {
    throw new Error("The BriefReady API is unreachable. Start the backend at http://localhost:8000.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${response.status}).`);
  }
  return data as T;
}

export function listProjects() {
  return request<Project[]>("/api/v1/projects");
}

export function createProject(name: string) {
  return request<Project>("/api/v1/projects", { method: "POST", body: JSON.stringify({ name }) });
}

export function analyzeProject(projectId: string, sourceText: string) {
  return request<{ project: Project; source_id: string; cache_hit: boolean; model_id: string; brief: Brief }>(
    `/api/v1/projects/${projectId}/analyses`,
    { method: "POST", body: JSON.stringify({ source_text: sourceText, source_type: "text" }) },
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

export function updateArchitectureComponent(id: string, patch: { status?: "proposed" | "approved" | "rejected"; label?: string; description?: string }) {
  return request<ProjectGraph>(`/api/v1/architecture/components/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export function updateQuestion(id: string, patch: Partial<Pick<Question, "text" | "why_it_matters" | "priority" | "active">> & { position?: number }) {
  return request<{ project_id: string; project_revision: number; revision: number; questions: Question[] }>(
    `/api/v1/questions/${id}`, { method: "PATCH", body: JSON.stringify(patch) },
  );
}

export function updateRequirement(id: string, patch: { title?: string; status?: Status }) {
  return request<Requirement>(`/api/v1/requirements/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export function updateBrief(projectId: string, editedText: string) {
  return request<Brief>(`/api/v1/projects/${projectId}/brief`, {
    method: "PATCH",
    body: JSON.stringify({ edited_text: editedText }),
  });
}
