import { expect, test } from "@playwright/test";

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
  await page.route("**/api/v1/public/questionnaires/**", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: {
          project_name: "Sticker creator",
          introduction: "Please answer the questions below.",
          questionnaire_revision: 2,
          questions: [{
            id: "platform-question",
            text: "Which phones should the first version support?",
            question_type: "single_choice",
            options: [
              { value: "android", label: "Android phones" },
              { value: "ios", label: "iPhones" },
              { value: "undecided", label: "I'm not sure" },
            ],
            help_text: "Choose the devices you want to support first.",
            required: false,
          }],
        },
      });
      return;
    }
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(route.request().postDataJSON().answers[0].value).toBe("android");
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
  await expect(page.getByRole("heading", { name: "Sticker creator" })).toBeVisible();
  await page.getByLabel("Android phones").check();
  await page.getByLabel("Your name (optional)").fill("Alex");
  await page.getByRole("button", { name: "Submit answers" }).click();
  await expect(page.getByRole("heading", { name: "Thank you, your answers are saved" })).toBeVisible();

  await page.goto("/client/approval/approval-token");
  await expect(page.getByRole("heading", { name: "Reviewed project brief" })).toBeVisible();
  await expect(page.getByText(/Android phones/).first()).toBeVisible();
  await page.getByLabel("Your name").fill("Alex");
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByRole("heading", { name: "Scope approval recorded" })).toBeVisible();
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
  await page.getByRole("button", { name: "Edit steps" }).click();
  await page.getByLabel("Workflow steps").fill("Choose a photo\nEdit it\nShare it");
  await page.getByRole("button", { name: "Save workflow" }).click();
  await expect(page.getByText("Edit it", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Approved", { exact: true })).toBeVisible();
});
