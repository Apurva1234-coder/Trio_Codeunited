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
