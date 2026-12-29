import { expect, test } from "@playwright/test";

test("client acknowledges processing before loading a localized adaptive questionnaire", async ({ page }) => {
  const requestedLanguages: string[] = [];
  await page.route("**/api/v1/public/questionnaires/consent-token/adaptive-session**", async route => {
    const language = new URL(route.request().url()).searchParams.get("language_code") ?? "en";
    if (route.request().method() === "GET") requestedLanguages.push(language);
    const hindi = language === "hi";
    await route.fulfill({ json: {
      project_name: "Sticker creator", introduction: "Please answer the questions below.",
      questionnaire_revision: 2, language_code: language, translation_status: "translated", revision: 2,
      answers: {}, unanswered_ids: ["platform-choice"], review_ids: [], correction_ids: [],
      clarification_check: { status: "unchecked", revision: null, round: 0 },
      limit_reached: false, complete: false,
      changes: { activated_ids: [], deactivated_ids: [], resolved_ids: [] },
      questions: [{
        id: "platform-choice", text: hindi ? "ऐप किन फ़ोन पर चलेगा?" : "Which phones should the app support?",
        question_type: "single_choice", options: [
          { value: "android", label: hindi ? "एंड्रॉइड फ़ोन" : "Android phones" },
          { value: "ios", label: hindi ? "आईफ़ोन" : "iPhones" },
        ], help_text: "Choose the devices you want to support first.", required: false,
        decision_id: "platforms", target_requirement_ids: [], depth: 0, number: "1", order: 1, resolved: false,
      }],
    } });
  });
  await page.goto("/client/consent-token");
  await expect(page.getByRole("heading", { name: "Before you begin" })).toBeVisible();
  expect(requestedLanguages).toEqual([]);
  await page.getByLabel("Choose language").selectOption("hi");
  await page.getByRole("checkbox").check();

  await expect(page.getByText("ऐप किन फ़ोन पर चलेगा?")).toBeVisible();
  expect(requestedLanguages).toEqual(["hi"]);
  await page.getByLabel("एंड्रॉइड फ़ोन").check();
  await page.getByLabel("भाषा चुनें").selectOption("en");
  await expect(page.getByText("Which phones should the app support?")).toBeVisible();
  await expect(page.getByLabel("Android phones")).toBeChecked();
  expect(requestedLanguages).toEqual(["hi", "en"]);
});
