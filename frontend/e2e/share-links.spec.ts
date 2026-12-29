import { expect, test, type Page } from "@playwright/test";
import { mockIntelligence } from "./intelligence-mock";

async function openSharingWorkspace(page: Page) {
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/decision-conflicts")) return route.fulfill({json: {revision: 1, conflicts: []}});
    if (path.endsWith("/upload-policy")) return route.fulfill({json: {extensions: ["pdf", "png"], max_bytes: 104857600, max_seconds: 1800}});
    if (path.endsWith("/questionnaire-responses")) return route.fulfill({json: []});
    if (path.endsWith("/questionnaire-links") || path.endsWith("/approval-links")) {
      const kind = path.endsWith("/questionnaire-links") ? "questionnaire" : "approval";
      return route.fulfill({status: 201, json: {id: kind, url: `https://briefready.test/client/${kind}-token`}});
    }
    if (route.request().method() === "DELETE") return route.fulfill({status: 204});
    if (path.endsWith("/projects")) return route.fulfill({json: [{id: "project", name: "Studio", state_revision: 1}]});
    if (path.endsWith("/brief")) return route.fulfill({json: {
      project_type: "website", overview: "A studio website", objective: "Book sessions",
      goals: [], workflows: [], requirements: [], deliverables: [], review_items: [],
      open_questions: [{id: "q1", text: "When can customers book?", question_type: "short_text",
        related_requirement_ids: ["r1"], options: [], priority: "medium", why_it_matters: "Defines availability.",
        internal_intent: "availability", help_text: "", manually_reviewed: false}],
      completion_note: "Review scope", project_revision: 1, edited_text: null,
    }});
    if (path.endsWith("/sources")) return route.fulfill({json: []});
    if (path.endsWith("/architecture")) return route.fulfill({json: {nodes: [], edges: [], blockers: []}});
    if (path.endsWith("/readiness")) return route.fulfill({json: {
      project_revision: 1, requirement_completeness: 0, category_readiness: [],
      current_scope_approval: "pending", critical_blockers: [], unresolved_decisions: [],
    }});
    return route.fulfill({json: {}});
  });
  await mockIntelligence(page);
  await page.goto("/");
  const navigation = page.getByRole("button", {name: "Open navigation"});
  if ((page.viewportSize()?.width ?? 1280) <= 700) await navigation.click();
  await page.getByRole("button", {name: "Studio"}).click();
}

test("questionnaire and approval links can be copied, emailed and revoked", async ({page}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {value: {
      writeText: async (value: string) => { document.documentElement.dataset.copied = value; },
    }});
  });
  await openSharingWorkspace(page);
  await page.getByRole("tab", {name: /Questions/}).click();
  await page.getByRole("button", {name: "Create client link"}).click();
  const panel = page.getByRole("region", {name: "Client questionnaire link"});
  await expect(panel.getByLabel("Client questionnaire link")).toHaveValue(/questionnaire-token/);
  await expect(panel.getByRole("link", {name: "Email link"})).toHaveAttribute("href", /mailto:.*questionnaire-token/);
  await panel.getByRole("button", {name: "Copy link"}).click();
  await expect(panel.getByRole("status")).toHaveText("Link copied to clipboard.");
  await expect(page.locator("html")).toHaveAttribute("data-copied", /questionnaire-token/);
  await panel.getByRole("button", {name: "Revoke link"}).click();
  await expect(panel).toHaveCount(0);

  await page.getByRole("tab", {name: "Project brief"}).click();
  await page.getByRole("button", {name: "Create review link"}).click();
  const approval = page.getByRole("region", {name: "Client approval link"});
  await expect(approval.getByLabel("Client approval link")).toHaveValue(/approval-token/);
  await approval.getByRole("button", {name: "Copy link"}).click();
  await expect(page.locator("html")).toHaveAttribute("data-copied", /approval-token/);
  await approval.getByRole("button", {name: "Revoke link"}).click();
  await expect(approval).toHaveCount(0);
});

test("link sharing remains usable on narrow screens when clipboard is denied", async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {value: {writeText: async () => { throw new Error("Denied"); }}});
    document.execCommand = () => false;
  });
  await openSharingWorkspace(page);
  await page.getByRole("tab", {name: /Questions/}).click();
  await page.getByRole("button", {name: "Create client link"}).click();
  const panel = page.getByRole("region", {name: "Client questionnaire link"});
  await panel.getByRole("button", {name: "Copy link"}).click();
  await expect(panel.getByRole("status")).toHaveText(/Select and copy/);
  await expect(panel.getByLabel("Client questionnaire link")).toBeFocused();
  await expect(panel.getByRole("link", {name: "Email link"})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
