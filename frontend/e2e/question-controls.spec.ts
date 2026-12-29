import { expect, test } from "@playwright/test";
import { mockIntelligence } from "./intelligence-mock";

test("question controls and previews remain available", async ({ page }) => {
  let questions = ["First question?", "Second question?"].map((text, index) => ({
    id: "q" + index, text, priority: index ? "low" : "high", related_requirement_ids: ["r1"],
    options: [{value: "yes", label: "Yes, please"}], why_it_matters: "Defines scope.",
    help_text: "", internal_intent: "Confirm scope.", manually_reviewed: false,
  }));
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {value: {writeText: async (text: string) => {
      document.documentElement.dataset.copied = text;
    }}});
  });
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/decision-conflicts")) return route.fulfill({json: {revision: 1, conflicts: []}});
    if (path.endsWith("/upload-policy")) return route.fulfill({json: {extensions: ["pdf"], max_bytes: 100, max_seconds: 1800}});
    if (path.endsWith("/projects")) return route.fulfill({json: [{id: "p", name: "Studio", state_revision: 1}]});
    if (path.endsWith("/brief")) return route.fulfill({json: {overview: "", objective: "", project_type: "website", goals: [],
      workflows: [], requirements: [], deliverables: [], review_items: [], open_questions: questions, edited_text: null}});
    if (path.endsWith("/sources") || path.endsWith("/questionnaire-responses")) return route.fulfill({json: []});
    if (path.endsWith("/architecture")) return route.fulfill({json: {nodes: [], edges: [], blockers: []}});
    if (path.endsWith("/readiness")) return route.fulfill({json: {requirement_completeness: 0, category_readiness: [],
      current_scope_approval: "pending", critical_blockers: [], unresolved_decisions: []}});
    if (path.includes("/questions/")) {
      const id = path.split("/").at(-1);
      const patch = route.request().postDataJSON();
      const question = questions.find(item => item.id === id)!;
      if (patch.active === false) questions = questions.filter(item => item.id !== id);
      else if (patch.position !== undefined) {
        questions = questions.filter(item => item.id !== id);
        questions.splice(patch.position, 0, question);
      } else questions = questions.map(item => item.id === id ? {...item, ...patch} : item);
      return route.fulfill({json: {project_revision: 1, questions}});
    }
    return route.fulfill({json: {}});
  });
  await mockIntelligence(page);
  await page.goto("/");
  if ((page.viewportSize()?.width ?? 1280) <= 700) await page.getByRole("button", {name: "Open navigation"}).click();
  await page.getByRole("button", {name: "Studio"}).click();
  await page.getByRole("tab", {name: /Questions/}).click();
  const first = page.locator("#question-q0");
  await expect(first.getByText("Yes, please")).toBeVisible();
  await first.getByText("Internal intent").click();
  await expect(first.getByText("Confirm scope.")).toBeVisible();
  await first.getByRole("button", {name: "Copy question"}).click();
  await expect(page.locator("html")).toHaveAttribute("data-copied", "First question?");
  await first.getByRole("button", {name: "Edit question"}).click();
  await first.getByLabel("Client-facing question").fill("Updated question?");
  await first.getByRole("button", {name: "Save question"}).click();
  await expect(first.getByRole("heading", {name: "Updated question?"})).toBeVisible();
  await first.getByRole("button", {name: "Move question down"}).click();
  await page.locator("#question-q1").getByRole("button", {name: "Move question down"}).waitFor();
  await first.getByRole("button", {name: "Move question up"}).click();
  await first.getByRole("button", {name: "Remove question"}).click();
  await expect(first).toHaveCount(0);
});
