import { expect, test } from "@playwright/test";

test("unfinished projects return to intake and retain source on failed retry", async ({ page }) => {
  const project = { id: "unfinished", name: "Northstar Storefront", created_at: "2026-12-18T00:00:00Z", state_revision: 1 };
  const source = "Customers should be able to browse the product catalogue.";
  await page.route("**/api/v1/auth/me", (route) => route.fulfill({ json: { id: "user", email: "local@example.com" } }));
  await page.route("**/api/v1/projects", (route) => route.fulfill({ json: [project] }));
  await page.route("**/api/v1/projects/unfinished/brief", (route) => route.fulfill({
    status: 409, json: { detail: "This project has no completed analysis with requirements yet." },
  }));
  await page.route("**/api/v1/projects/unfinished/sources", (route) => route.fulfill({
    json: [{ id: "source", original_text: source, source_type: "text" }],
  }));
  await page.route("**/api/v1/projects/unfinished/analyses", (route) => route.fulfill({
    status: 502, json: { detail: "Gemini did not return any requirements with verifiable source evidence. Your source was preserved. Please retry the analysis." },
  }));
  await page.goto("/");
  await page.getByRole("button", { name: project.name }).click();
  await expect(page.getByLabel("Client request")).toHaveValue(source);
  await expect(page.locator(".alert-error")).toContainText("no completed analysis");
  await expect(page.getByText("requirements found")).toHaveCount(0);
  await page.getByRole("button", { name: "Analyze request" }).click();
  await expect(page.locator(".alert-error")).toContainText("verifiable source evidence");
  await expect(page.getByLabel("Client request")).toHaveValue(source);
  await expect(page.getByText("requirements found")).toHaveCount(0);
});
