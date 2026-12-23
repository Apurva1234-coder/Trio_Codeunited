import { expect, test } from "@playwright/test";

test("reduced motion uses the static background and keeps intake interactive", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/v1/projects", route => route.fulfill({ json: [] }));
  await page.goto("/");
  const background = page.locator(".interactive-fluid");
  await expect(background).toHaveAttribute("data-mode", "fallback");
  await expect(background.locator("canvas")).toBeHidden();
  await page.getByLabel("Project name").fill("Fluid test");
  await page.getByLabel("Client request").fill("Customers can browse the product catalogue.");
  await expect(page.getByRole("button", { name: "Analyze request" })).toBeEnabled();
});
