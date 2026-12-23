import { expect, test } from "@playwright/test";

test("analysis activity is explorable and clears on failure", async ({page}) => {
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/v1/upload-policy", route => route.fulfill({
    json: {extensions: ["pdf"], max_bytes: 1048576, max_seconds: 60},
  }));
  await page.route("**/api/v1/projects", route => route.fulfill({
    json: route.request().method() === "GET" ? [] : {id: "studio", name: "Studio"},
  }));
  await page.route("**/api/v1/projects/studio/analyses", async route => {
    await pending;
    await route.fulfill({status: 503, json: {detail: "Gemini is temporarily unavailable."}});
  });
  await page.goto("/");
  await page.getByLabel("Project name").fill("Studio");
  await page.getByLabel("Client request").fill("Customers can book photography sessions online.");
  await page.getByRole("button", {name: "Analyze request"}).click();
  try {
    const activity = page.getByRole("region", {name: "Analysis activity"});
    await expect(activity.getByRole("status")).toHaveText("Gemini is analyzing your request");
    await expect(activity).toContainText("Customers can book photography sessions");
    await activity.getByRole("button", {name: "Evidence"}).click();
    await expect(activity).toContainText("Quoted claims are checked");
    await activity.getByRole("button", {name: "Brief"}).click();
    await expect(activity).toContainText("clarification questions");
    await activity.getByRole("button", {name: "Pause animation"}).click();
    await expect(activity.getByRole("button", {name: "Resume animation"})).toBeVisible();
  } finally {
    release();
  }
  await expect(page.getByRole("alert").filter({hasText: "Gemini is temporarily unavailable"})).toBeVisible();
  await expect(page.getByRole("region", {name: "Analysis activity"})).toHaveCount(0);
  await expect(page.getByLabel("Client request")).toHaveValue("Customers can book photography sessions online.");
});
