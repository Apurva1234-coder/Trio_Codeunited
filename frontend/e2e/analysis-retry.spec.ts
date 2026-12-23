import { expect, test } from "@playwright/test";
import { mockIntelligence } from "./intelligence-mock";

test.beforeEach(async ({page}) => { await mockIntelligence(page); });

const project = {
  id: "partial-analysis",
  name: "Furniture workshop",
  created_at: "2026-12-23T00:00:00Z",
  state_revision: 1,
};

function analysis(gapStatus: "failed" | "completed", questions: string[], revision: number) {
  return {
    project: { ...project, state_revision: revision },
    source_id: "source-furniture",
    cache_hit: false,
    model_id: "gemini-3.5-flash-lite",
    gap_investigation: { status: gapStatus },
    reevaluation: null,
    brief: {
      overview: "A website for a custom furniture workshop.",
      objective: "Help customers request furniture quotes and track orders.",
      project_type: "website",
      goals: [],
      workflows: [],
      deliverables: [],
      requirements: [{
        id: "requirement-quotes", title: "Furniture quote requests",
        status: "confirmed", description: "Customers request furniture quotes.",
        evidence: [{ source_id: "source-furniture", quote: "quote and order website", verified: true }],
      }],
      open_questions: questions.map((text, index) => ({
        id: `question-${index + 1}`,
        text,
        why_it_matters: "The answer changes the requested business workflow.",
        priority: "high",
        related_requirement_ids: [`decision-${index + 1}`],
        internal_intent: "Clarify the customer order workflow.",
        question_type: "short_text",
        options: [],
        help_text: "",
        manually_reviewed: false,
      })),
      completion_note: "Review unresolved decisions before development.",
      review_items: [],
      discovery_coverage: { records: [], gaps: [], summary: {} },
    },
  };
}

test("failed deeper discovery is explained and can be retried", async ({ page }) => {
  let retryCount = 0;
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "local-user", email: "local@test" } }));
  await page.route("**/api/v1/projects", (route) => route.fulfill({
    json: route.request().method() === "GET" ? [] : project,
  }));
  await page.route("**/api/v1/projects/partial-analysis/analyses", (route) => route.fulfill({
    json: analysis("failed", ["Who will maintain project photos?"], 1),
  }));
  await page.route("**/api/v1/projects/partial-analysis/sources/source-furniture/retry-discovery", (route) => {
    retryCount += 1;
    return route.fulfill({
      json: analysis("completed", [
        "Who will maintain project photos?",
        "What should happen when a requested material is unavailable?",
      ], 2),
    });
  });
  await page.route("**/api/v1/projects/partial-analysis/sources", (route) => route.fulfill({ json: [{
    id: "source-furniture",
    source_type: "text",
    original_text: "A custom furniture workshop needs a quote and order website.",
    content_hash: "test-hash",
    created_at: "2026-12-23T00:00:00Z",
  }] }));
  await page.route("**/api/v1/projects/partial-analysis/architecture", (route) => route.fulfill({
    json: { nodes: [], edges: [], blockers: [] },
  }));
  await page.route("**/api/v1/projects/partial-analysis/readiness", (route) => route.fulfill({
    json: {
      project_id: "partial-analysis", project_revision: 1, requirement_completeness: 0,
      category_readiness: [], architecture_readiness: null, workflow_coverage: null,
      workflow_count: 0, reviewed_workflow_count: 0, architecture_component_states: {},
      development_ready: false, confirmed_count: 0, unclear_count: 0, missing_count: 1,
      critical_blockers: [], unresolved_decisions: [], current_scope_approval: "unapproved",
    },
  }));

  await page.goto("/");
  await page.locator("#project-name").fill(project.name);
  await page.locator("#source-text").fill("A custom furniture workshop needs a quote and order website.");
  await page.getByRole("button", { name: "Analyze request" }).click();

  await expect(page.getByText(/deeper question discovery could not finish/i)).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry deeper discovery" })).toBeVisible();
  await page.getByRole("button", { name: "Retry deeper discovery" }).click();
  await expect(page.getByText("Deeper discovery completed. Review the updated questions and brief.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry deeper discovery" })).toHaveCount(0);
  expect(retryCount).toBe(1);
});
