import { expect, test, type Page } from "@playwright/test";
import { mockIntelligence } from "./intelligence-mock";

async function openProject(page: Page, conflictResponse: () => unknown = () => ({revision: 2, conflicts: []})) {
  const requirement = {id: "r1", title: "Payment methods", description: "Accept card payments", category: "payments",
    status: "unclear", kind: "decision", applicability: "applicable", activation_reason: "", parent_requirement_ids: [],
    parent_capability_keys: [], active_parent_capability_keys: [], canonical_value: null, parent_goal_id: null,
    importance: "high", decision_owner: "client", evidence: [{source_id: "s1", quote: "Accept cards", start_offset: 0, end_offset: 12, verified: true}],
    uncertainty_reason: null, origin: "client", disposition: "uncertain", review_state: "clear", conflicts: []};
  const brief = {project_type: "website", overview: "Store", objective: "Sell", goals: [], workflows: [], requirements: [requirement],
    deliverables: ["Storefront"], review_items: [], open_questions: [{id: "q1", text: "Which cards?", priority: "high",
      related_requirement_ids: ["r1"], options: [], why_it_matters: "", help_text: "", internal_intent: "", manually_reviewed: false}],
    completion_note: "", project_revision: 2, edited_text: null,
    discovery_coverage: {summary: {assessed_dimensions: 2, understood: 1, open_gaps: 1}, records: [],
      gaps: [{id: "g1", capability_label: "Payments", dimension_label: "Refunds", owner: "client", reason: "Review refund policy", requirement_ids: ["r1"]}]}};
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/decision-conflicts")) return route.fulfill({json: conflictResponse()});
    if (path.endsWith("/upload-policy")) return route.fulfill({json: {extensions: ["pdf", "png"], max_bytes: 104857600, max_seconds: 1800}});
    if (path.endsWith("/projects")) return route.fulfill({json: [{id: "project", name: "Studio", state_revision: 2}]});
    if (path.endsWith("/brief")) return route.fulfill({json: {...brief, ...(route.request().method() === "PATCH" ? {edited_text: route.request().postDataJSON().edited_text} : {})}});
    if (path.endsWith("/questionnaire-responses")) return route.fulfill({json: []});
    if (path.endsWith("/sources")) return route.fulfill({json: [
      {id: "s1", source_type: "text", original_text: "Accept cards for orders.", content_hash: "a", created_at: "2026-01-01T00:00:00Z"},
      {id: "s2", source_type: "text", original_text: "Additional client information.", content_hash: "b", created_at: "2026-01-02T00:00:00Z"}]});
    if (path.endsWith("/architecture")) return route.fulfill({json: {nodes: [{id: "m1", type: "component", label: "Checkout", status: "blocked",
      description: "", provenance: "", source_requirement_ids: ["r1"], review_status: "pending", applicability: "applicable"}], edges: [], blockers: []}});
    if (path.endsWith("/readiness")) return route.fulfill({json: {project_revision: 2, requirement_completeness: 0, category_readiness: [],
      workflow_coverage: null, workflow_count: 0, reviewed_workflow_count: 0, current_scope_approval: "pending",
      critical_blockers: [{component_id: "m1", requirement_id: "r1", explanation: "Choose payment methods"}],
      unresolved_decisions: [{id: "r1", title: "Payment methods", status: "unclear", importance: "high"}],
      scores: {overall: 0, assessed_count: 1, module_count: 1, modules: [{id: "m1", label: "Checkout", status: "blocked", score: 0,
        resolved_weight: 0, total_weight: 3, approved: false, reasons: ["Choose payment methods"]}]}}});
    if (path.endsWith("/reevaluation")) return route.fulfill({json: {previous_readiness: 42.9, updated_readiness: 41.7,
      modules: [], requirements: [{id: "r1", before: null, after: {title: "Payment methods", status: "missing"}}],
      components: [], relationships: [], resolved_blockers: [], current_blockers: [], new_blockers: []}});
    return route.fulfill({json: {}});
  });
  await mockIntelligence(page);
  await page.goto("/");
  if ((page.viewportSize()?.width ?? 1280) <= 700) await page.getByRole("button", {name: "Open navigation"}).click();
  await page.getByRole("button", {name: "Studio"}).click();
}

test("invalid conflict responses show a retry and recover to the empty state", async ({page}) => {
  const responses: unknown[] = [
    {revision: 2}, {revision: 2, conflicts: null}, {revision: 2, conflicts: {}},
    {revision: 2, conflicts: "invalid"}, {revision: 2, conflicts: [null]},
    {revision: 2, conflicts: [{id: "broken"}]}, {revision: 2, conflicts: []},
  ];
  let response = responses[0];
  await openProject(page, () => response);
  await page.getByRole("tab", {name: /Conflicts & Reviews/}).click();
  const review = page.getByRole("region", {name: "Conflict review"});
  for (let i = 0; i < 6; i++) {
    await expect(review.getByRole("alert")).toHaveText("Unable to load conflicts. Please retry");
    response = responses[i + 1];
    await review.getByRole("button", {name: "Retry"}).click();
  }
  await expect(review.getByText("No open conflicts to review.")).toBeVisible();
});

test("project information preserves sources and evidence navigation", async ({page}) => {
  await openProject(page);
  await expect(page.getByRole("tab")).toHaveCount(6);
  await page.getByRole("button", {name: "Project information"}).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Accept cards for orders.")).toBeVisible();
  await dialog.getByLabel("Source history").selectOption("s2");
  await expect(dialog.getByText("Additional client information.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await page.getByRole("tab", {name: /Requirements/}).click();
  await page.getByRole("button", {name: "View in original request"}).click();
  await expect(dialog.locator("mark")).toHaveText("Accept cards");
});

test("readiness and reevaluation use existing values and link to reviews", async ({page}) => {
  await openProject(page);
  const readiness = page.getByRole("region", {name: "Project readiness"});
  await expect(readiness.getByText("1/1")).toBeVisible();
  await readiness.getByText("Detailed readiness").click();
  await readiness.getByText("Checkout", {exact: true}).click();
  await expect(readiness.getByText("Resolved weight · 0/3")).toBeVisible();
  await readiness.getByText("Inspect coverage gaps").click();
  await expect(readiness.getByText("Review refund policy")).toBeVisible();
  await readiness.getByRole("button", {name: "Which cards?"}).click();
  await expect(page.getByRole("heading", {name: "Clarification questions"})).toBeVisible();
  const report = page.getByRole("region", {name: "Latest reevaluation"});
  await expect(report.getByText("−1.2 percentage points")).toBeVisible();
  await report.getByText("Assessment changes").click();
  await expect(report.getByText("Newly discovered missing")).toBeVisible();
  await report.getByRole("button", {name: "Payment methods"}).click();
  await expect(page.getByRole("heading", {name: "Requirement review"})).toBeVisible();
});


test("brief editing, copying and downloading use the current text", async ({page}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {value: {writeText: async (value: string) => {
      document.documentElement.dataset.copied = value;
    }}});
  });
  await openProject(page);
  const editor = page.getByLabel("Edit generated project brief");
  await expect(editor).toBeVisible();
  await editor.fill("# Studio\n\nUpdated scope");
  await page.getByRole("button", {name: "Copy brief"}).click();
  await expect(page.locator("html")).toHaveAttribute("data-copied", /Updated scope/);
  const download = page.waitForEvent("download");
  await page.getByRole("button", {name: "Download Markdown"}).click();
  expect((await download).suggestedFilename()).toBe("studio.md");
  const saved = page.waitForRequest(request => request.url().endsWith("/brief") && request.method() === "PATCH");
  await page.getByRole("button", {name: "Save edits"}).click();
  expect((await saved).postDataJSON().edited_text).toContain("Updated scope");
});
