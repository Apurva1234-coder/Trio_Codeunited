import { expect, test } from "@playwright/test";
import { mockIntelligence } from "./intelligence-mock";

test.beforeEach(async ({page}) => { await mockIntelligence(page); });

test("workspace route renders without Next instant validation errors", async ({ page }) => {
  const runtimeErrors: string[] = [];
  page.on("pageerror", (error) => runtimeErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && /validate `instant`|validate instant UI/i.test(message.text())) {
      runtimeErrors.push(message.text());
    }
  });
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "local-user", email: "local@briefready.test" } }));
  await page.route("**/api/v1/projects", (route) => route.fulfill({ json: [] }));

  await page.goto("/");
  await expect(page.getByRole("button", { name: /New project brief/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Welcome back|Create your workspace/ })).toHaveCount(0);
  expect(runtimeErrors).toEqual([]);
});

test("client can answer questions and explicitly approve the reviewed brief", async ({ page }) => {
  const savedAnswer: { current: Record<string, unknown> | null } = { current: null };
  const adaptiveSession = () => ({
    project_name: "Sticker creator", introduction: "Please answer the questions below.",
    questionnaire_revision: 2, language_code: "en", translation_status: "source",
    revision: 2, answers: savedAnswer.current ? { "platform-question": savedAnswer.current } : {},
    unanswered_ids: savedAnswer.current ? [] : ["platform-question"], review_ids: [], correction_ids: [],
    clarification_check: { status: "unchecked", revision: null, round: 0 },
    limit_reached: false, complete: false, changes: { activated_ids: [], deactivated_ids: [], resolved_ids: [] },
    questions: [{
      id: "platform-question", text: "Which phones should the first version support?",
      question_type: "single_choice", options: [
        { value: "android", label: "Android phones" }, { value: "ios", label: "iPhones" },
        { value: "undecided", label: "I'm not sure" },
      ], help_text: "Choose the devices you want to support first.", required: false,
      decision_id: "platforms", target_requirement_ids: [], depth: 0, number: "1", order: 1, resolved: false,
    }],
  });
  await page.route("**/api/v1/public/questionnaires/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/adaptive-session") && route.request().method() === "GET") {
      await route.fulfill({ json: adaptiveSession() });
      return;
    }
    if (path.endsWith("/answers")) {
      savedAnswer.current = route.request().postDataJSON();
      await route.fulfill({ json: adaptiveSession() });
      return;
    }
    if (path.endsWith("/check")) {
      await route.fulfill({ json: { ...adaptiveSession(), clarification_check: { status: "ready", revision: 2, round: 1 } } });
      return;
    }
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(savedAnswer.current?.value).toBe("android");
    await route.fulfill({
      json: { submitted: true, response_id: "response-1", project_revision: 7, updated_requirement_count: 1 },
    });
  });

  await page.route("**/api/v1/public/approvals/**", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: {
          project_name: "Sticker creator",
          project_revision: 8,
          brief_draft_revision: 3,
          overview: "A mobile app for creating and sharing stickers.",
          edited_text: "# Sticker creator\n\nAndroid app for sticker creation and sharing.",
          requirements: [{
            id: "req-1", title: "Supported mobile platforms", description: "Supported platforms: Android phones.",
            status: "confirmed", disposition: "included", review_state: "clear", evidence: [{ quote: "Android phones" }],
          }],
          deliverables: ["Mobile app"],
          proposed_components: [{ label: "Mobile application", description: "Runs on Android phones.", status: "proposed" }],
          unresolved_decisions: [],
        },
      });
      return;
    }
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(route.request().postDataJSON().decision).toBe("approved");
    await route.fulfill({ json: { recorded: true, approval_id: "approval-1", decision: "approved" }, status: 201 });
  });

  await page.goto("/client/questionnaire-token");
  await expect(page.getByRole("heading", { name: "Before you begin" })).toBeVisible();
  await page.getByRole("checkbox").check();
  await expect(page.getByRole("heading", { name: "Sticker creator" })).toBeVisible();
  await page.getByLabel("Android phones").check();
  await page.getByLabel("Your name (optional)").fill("Alex");
  await page.getByRole("button", { name: "Check remaining details" }).click();
  await expect(page.getByRole("button", { name: "Submit completed answers" })).toBeVisible();
  await page.getByRole("button", { name: "Submit completed answers" }).click();
  await expect(page.getByRole("heading", { name: "Thank you, your answers are saved" })).toBeVisible();

  await page.goto("/client/approval/approval-token");
  await expect(page.getByRole("heading", { name: "Reviewed project brief" })).toBeVisible();
  await expect(page.getByText(/Android phones/).first()).toBeVisible();
  await page.getByLabel("Your name").fill("Alex");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("heading", { name: "Scope approval recorded" })).toBeVisible();
});

test("client switches language without losing answers and submits canonical option identity", async ({ page }) => {
  const languages = new Set<string>();
  const submittedPayload: { language_code?: string } = {};
  const savedAnswer: { current: Record<string, unknown> | null } = { current: null };
  const sessionResponse = (language: string) => {
    const hindi = language === "hi";
    return {
      project_name: "Sticker creator", introduction: "Please answer the questions below.",
      questionnaire_revision: 3, language_code: language, translation_status: "translated", revision: 3,
      answers: savedAnswer.current ? { "platform-choice": savedAnswer.current } : {},
      unanswered_ids: savedAnswer.current ? [] : ["platform-choice"], review_ids: [], correction_ids: [],
      clarification_check: { status: "unchecked", revision: null, round: 0 },
      limit_reached: false, complete: false, changes: { activated_ids: [], deactivated_ids: [], resolved_ids: [] },
      questions: [{
        id: "platform-choice", text: hindi ? "ऐप किन फ़ोन पर चलेगा?" : "Which phones should the app support?",
        question_type: "single_choice",
        options: [
          { value: "android", label: hindi ? "एंड्रॉइड फ़ोन" : "Android phones" },
          { value: "ios", label: hindi ? "आईफ़ोन" : "iPhones" },
        ],
        help_text: "Choose the first supported platform.", required: false,
        translation_status: "translated", decision_id: "platforms", target_requirement_ids: [],
        depth: 0, number: "1", order: 1, resolved: false,
      }],
    };
  };
  await page.route("**/api/v1/public/questionnaires/language-token**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/adaptive-session")) {
      const language = new URL(route.request().url()).searchParams.get("language_code") ?? "en";
      if (route.request().method() === "GET") languages.add(language);
      await route.fulfill({ json: sessionResponse(language) });
      return;
    }
    if (path.endsWith("/answers")) {
      savedAnswer.current = route.request().postDataJSON();
      const language = new URL(route.request().url()).searchParams.get("language_code") ?? "en";
      await route.fulfill({ json: sessionResponse(language) });
      return;
    }
    if (path.endsWith("/check")) {
      const language = new URL(route.request().url()).searchParams.get("language_code") ?? "en";
      await route.fulfill({ json: { ...sessionResponse(language), clarification_check: { status: "ready", revision: 3, round: 1 } } });
      return;
    }
    Object.assign(submittedPayload, route.request().postDataJSON());
    await route.fulfill({ json: { submitted: true, response_id: "response-language", project_revision: 4, updated_requirement_count: 1 } });
  });

  await page.goto("/client/language-token");
  await expect(page.getByRole("heading", { name: "Before you begin" })).toBeVisible();
  await page.getByRole("checkbox").check();
  await expect(page.getByText("Which phones should the app support?")).toBeVisible();
  await page.getByLabel("Android phones").check();
  await page.getByLabel("Your name (optional)").fill("Asha");
  await page.getByLabel("Choose language").selectOption("hi");
  await expect(page.getByText("ऐप किन फ़ोन पर चलेगा?")).toBeVisible();
  await expect(page.getByLabel("एंड्रॉइड फ़ोन")).toBeChecked();
  await page.reload();
  await expect(page.getByRole("heading", { name: "भाषा चुनें" })).toBeVisible();
  await page.getByRole("checkbox").check();
  await expect(page.getByLabel("भाषा चुनें")).toHaveValue("hi");
  await expect(page.getByLabel("एंड्रॉइड फ़ोन")).toBeChecked();
  await page.getByLabel("आपका नाम (वैकल्पिक)").fill("Asha");
  await page.getByRole("button", { name: "बाकी विवरण जाँचें" }).click();
  await expect(page.getByRole("button", { name: "उत्तर सबमिट करें" })).toBeVisible();
  await page.getByRole("button", { name: "उत्तर सबमिट करें" }).click();
  await expect(page.getByRole("heading", { name: "धन्यवाद, आपके उत्तर सहेज लिए गए हैं" })).toBeVisible();
  expect([...languages]).toEqual(expect.arrayContaining(["en", "hi"]));
  expect(submittedPayload?.language_code).toBe("hi");
  expect(savedAnswer.current?.value).toBe("android");
});

test("developer can edit and approve an evidence-backed workflow", async ({ page }) => {
  const projectId = "workflow-project";
  const workflowId = "workflow-1";
  const workflow = {
    id: workflowId,
    identity_key: "app user create and share sticker",
    actor: "App user",
    goal: "Create and share a sticker",
    trigger: "The user opens the editor.",
    preconditions: [],
    steps: ["Choose a photo", "Preview the sticker", "Share it"],
    expected_outcome: "The sticker is shared.",
    alternatives: [],
    failure_scenarios: ["The chosen photo cannot be opened."],
    related_goal_ids: [],
    related_requirement_ids: ["requirement-1"],
    evidence: [{ source_id: "source-1", quote: "create and share stickers", start_offset: 0, end_offset: 25, verified: true }],
    origin: "ai",
    review_state: "required",
    uncertainty_reason: null,
  };
  const brief = () => ({
    overview: "A sticker app.", objective: "Create stickers.", project_type: "mobile_application",
    goals: [], workflows: [workflow], deliverables: [], requirements: [], open_questions: [],
    completion_note: "Review inferred workflows.", project_revision: 2, edited_text: null,
    draft_revision: null, review_items: [],
  });
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "local-user", email: "local@briefready.test" } }));
  await page.route("**/api/v1/projects", (route) => route.fulfill({ json: [{ id: projectId, name: "Sticker creator", created_at: "2026-12-17T00:00:00Z", state_revision: 2 }] }));
  await page.route(`**/api/v1/projects/${projectId}/brief`, (route) => route.fulfill({ json: brief() }));
  await page.route(`**/api/v1/projects/${projectId}/sources`, (route) => route.fulfill({ json: [{ id: "source-1", source_type: "text", original_text: "We need an app to create and share stickers.", content_hash: "hash", created_at: "2026-12-17T00:00:00Z" }] }));
  await page.route(`**/api/v1/projects/${projectId}/architecture`, (route) => route.fulfill({ json: { nodes: [], edges: [], blockers: [] } }));
  await page.route(`**/api/v1/projects/${projectId}/readiness`, (route) => route.fulfill({ json: {
    project_id: projectId, project_revision: 2, requirement_completeness: 0, category_readiness: [],
    architecture_readiness: 0, development_ready: false, confirmed_count: 0, unclear_count: 0,
    missing_count: 0, critical_blockers: [], unresolved_decisions: [], current_scope_approval: "Pending client review",
  } }));
  await page.route(`**/api/v1/workflows/${workflowId}`, async (route) => {
    const patchData = route.request().postDataJSON();
    Object.assign(workflow, patchData);
    await route.fulfill({ json: workflow });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Sticker creator" }).click();
  await page.getByRole("tab", { name: /Workflows/ }).click();
  await expect(page.getByText("Review required")).toBeVisible();
  await expect(page.getByRole("button", { name: "Diagram", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("list", { name: "Journey steps" }).getByText("Choose a photo")).toBeVisible();
  await page.getByRole("button", { name: "Details", exact: true }).click();
  await expect(page.getByText("The chosen photo cannot be opened.")).toBeVisible();
  await expect(page.getByRole("button", { name: "View source" })).toBeVisible();
  await page.getByRole("button", { name: "Diagram", exact: true }).click();
  await page.getByRole("button", { name: "Edit steps" }).click();
  await page.getByLabel("Workflow steps").fill("Choose a photo\nEdit it\nShare it");
  await page.getByRole("button", { name: "Save workflow" }).click();
  await expect(page.getByText("Edit it", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
});

test("architecture graph switches between a compact overview and requirement traceability", async ({ page }) => {
  const projectId = "architecture-project";
  let capabilityReviewed = false;
  const graph = {
    nodes: [
      { id: "req-sightings", type: "requirement", label: "Record sightings", status: "confirmed", description: "Rangers record sightings.", provenance: "client_stated", source_requirement_ids: ["req-sightings"] },
      { id: "req-sync", type: "requirement", label: "When to sync records", status: "missing", description: "Sync timing is undecided.", provenance: "rule_derived", source_requirement_ids: ["req-sync"] },
      { id: "component-offline", type: "component", label: "Offline record capture", status: "blocked", readiness_status: "blocked", review_status: "proposed", description: "Stores field records while offline.", category: "data", provenance: "ai", source_requirement_ids: ["req-sightings"] },
      { id: "cap-workspaces", type: "capability", label: "Workspace membership", status: "proposed", review_status: "required", description: "Owners invite and remove members.", provenance: "ai_inferred", source_requirement_ids: ["req-sightings"], decision_proposals: ["Who can invite members?"] },
    ],
    edges: [{ id: "edge-requirement-component", source: "req-sightings", target: "component-offline", source_type: "requirement", target_type: "component", type: "enables", blocking: false, explanation: "The request needs field recording." }],
    blockers: [{ component_id: "component-offline", requirement_id: "req-sync", explanation: "Clarify the sync behavior.", dependency_path: ["component-offline"], questions: [{ id: "question-sync", text: "When should saved records upload?" }] }],
  };
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "local-user", email: "local@briefready.test" } }));
  await page.route("**/api/v1/projects", (route) => route.fulfill({ json: [{ id: projectId, name: "Field mapper", created_at: "2026-12-18T00:00:00Z", state_revision: 4 }] }));
  await page.route(`**/api/v1/projects/${projectId}/brief`, (route) => route.fulfill({ json: {
    overview: "An offline field mapping tool.", objective: "Record plant sightings.", project_type: "mobile_application",
    goals: [], workflows: [], deliverables: [], requirements: [], open_questions: [],
    completion_note: "Review proposed architecture.", project_revision: 4, edited_text: null, draft_revision: null, review_items: [],
  } }));
  await page.route(`**/api/v1/projects/${projectId}/sources`, (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/v1/projects/${projectId}/readiness`, (route) => route.fulfill({ json: {
    project_id: projectId, project_revision: 4, requirement_completeness: 50, category_readiness: [],
    architecture_readiness: 0, development_ready: false, confirmed_count: 1, unclear_count: 0,
    missing_count: 1, critical_blockers: [], unresolved_decisions: [], current_scope_approval: "Pending client review",
  } }));
  await page.route(`**/api/v1/projects/${projectId}/architecture`, (route) => route.fulfill({ json: graph }));
  await page.route("**/api/v1/capabilities/cap-workspaces", async (route) => {
    expect(route.request().method()).toBe("PATCH");
    expect(route.request().postDataJSON()).toEqual({ review_state: "approved" });
    capabilityReviewed = true;
    await route.fulfill({ json: graph });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Field mapper" }).click();
  await page.getByRole("tab", { name: /Architecture/ }).click();
  await expect(page.getByRole("tab", { name: "Architecture", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Offline record capture")).toBeVisible();
  await page.getByRole("tab", { name: "Traceability" }).click();
  await expect(page.locator('.react-flow__node[data-id="req-sightings"]')).toBeVisible();
  await page.locator('.react-flow__node[data-id="component-offline"]').click();
  await expect(page.getByText("When should saved records upload?")).toBeVisible();
  await page.getByRole("tab", { name: "Traceability" }).click();
  await page.getByLabel("Trace from").selectOption("cap-workspaces");
  await page.locator('.react-flow__node[data-id="cap-workspaces"]').click();
  await expect(page.getByText("Who can invite members?")).toBeVisible();
  await page.getByRole("button", { name: "Approve capability" }).click();
  await expect(page.getByText("Capability approved; its relevant decisions are now available for clarification.")).toBeVisible();
  expect(capabilityReviewed).toBe(true);
});

test("ELK keeps branching architecture layouts distinct from 5 through 55 components", async ({ page }) => {
  const projectId = "large-architecture-project";
  const nodeCounts = [5, 15, 30, 55];
  let activeCount = nodeCounts[0];
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "local-user", email: "local@briefready.test" } }));
  await page.route("**/api/v1/projects", (route) => route.fulfill({ json: [{ id: projectId, name: "Branching system", created_at: "2026-12-18T00:00:00Z", state_revision: 1 }] }));
  await page.route(`**/api/v1/projects/${projectId}/brief`, (route) => route.fulfill({ json: {
    overview: "A synthetic branching project graph.", objective: "Stress layout behavior.", project_type: "general",
    goals: [], workflows: [], deliverables: [], requirements: [], open_questions: [],
    completion_note: "Synthetic layout fixture.", project_revision: 1, edited_text: null, draft_revision: null, review_items: [],
  } }));
  await page.route(`**/api/v1/projects/${projectId}/sources`, (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/v1/projects/${projectId}/readiness`, (route) => route.fulfill({ json: {
    project_id: projectId, project_revision: 1, requirement_completeness: 0, category_readiness: [],
    architecture_readiness: 0, workflow_coverage: null, workflow_count: 0, reviewed_workflow_count: 0,
    architecture_component_states: { unassessed: activeCount }, development_ready: false,
    confirmed_count: 0, unclear_count: 0, missing_count: 0, critical_blockers: [], unresolved_decisions: [],
    current_scope_approval: "pending",
  } }));
  await page.route(`**/api/v1/projects/${projectId}/architecture`, (route) => {
    const nodes = Array.from({ length: activeCount }, (_, index) => ({
      id: `component-${index}`,
      type: "component",
      component_key: `component_${index}`,
      label: `Subsystem ${index}`,
      status: "unassessed",
      readiness_status: "unassessed",
      review_status: "proposed",
      description: `Synthetic subsystem ${index} for ELK layout stress testing.`,
      category: ["application_service", "data", "processing", "integration"][index % 4],
      provenance: "registry",
      source_requirement_ids: [],
      review_issues: [],
      manually_reviewed: false,
    }));
    const edges = nodes.flatMap((node, index) => index === 0 ? [] : [{
      id: `edge-${Math.floor((index - 1) / 3)}-${index}`,
      source: `component-${Math.floor((index - 1) / 3)}`,
      target: node.id,
      source_type: "component",
      target_type: "component",
      type: "depends_on",
      blocking: false,
      explanation: "Branching synthetic dependency.",
    }]);
    return route.fulfill({ json: { nodes, edges, blockers: [] } });
  });

  for (const count of nodeCounts) {
    activeCount = count;
    await page.goto("/");
    await page.getByRole("button", { name: "Branching system" }).click();
    await page.getByRole("tab", { name: /Architecture/ }).click();
    const graphNodes = page.locator(".react-flow__node");
    await expect(graphNodes).toHaveCount(count, { timeout: 15_000 });
    const boxes = await graphNodes.evaluateAll((elements) => elements.map((element) => {
      const rect = element.getBoundingClientRect();
      return { left: rect.left, top: rect.top, right: rect.right, bottom: rect.bottom };
    }));
    for (let first = 0; first < boxes.length; first += 1) {
      for (let second = first + 1; second < boxes.length; second += 1) {
        const a = boxes[first];
        const b = boxes[second];
        const overlaps = a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
        expect(overlaps, `nodes ${first} and ${second} overlap in the ${count}-node graph`).toBe(false);
      }
    }
  }
});
