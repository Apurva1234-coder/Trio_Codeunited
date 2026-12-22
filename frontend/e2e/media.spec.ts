import { expect, test } from "@playwright/test";

test("voice notes use both pickers, preserve corrections and gate uncertain speech", async ({ page }) => {
  const project = { id: "voice", name: "Voice notes", state_revision: 0 };
  await page.route("**/api/v1/upload-policy", route => route.fulfill({
    json: {extensions: ["ogg", "opus", "png"], max_bytes: 1048576, max_seconds: 120},
  }));
  await page.route("**/api/v1/projects", route =>
    route.fulfill({ json: route.request().method() === "GET" ? [] : project }));
  await page.route("**/api/v1/projects/voice/**", route => {
    const path = new URL(route.request().url());
    if (path.pathname.endsWith("/uploads")) {
      return route.fulfill({status: 202, json: {id: path.searchParams.get("filename"), status: "Queued"}});
    }
    if (path.pathname.includes("/uploads/")) {
      const id = path.pathname.split("/").pop();
      const part = id === "screen.png" ? {kind: "ocr", text: "View orders"} :
        {kind: "speech", text: "Payments accepted", start_s: 1.2, end_s: 3, uncertain: id === "note.ogg"};
      return route.fulfill({json: {id, status: "ready", parts: [part]}});
    }
    return route.fulfill({status: 422, json: {detail: "Mock analysis"}});
  });
  await page.goto("/");
  await page.locator("#project-name").fill(project.name);
  const picker = page.locator("input[type=file]");
  await expect(picker).toHaveAttribute("accept", ".ogg,.opus,.png");
  await picker.setInputFiles(["note.ogg", "screen.png"].map(name => ({
    name, mimeType: "application/octet-stream", buffer: Buffer.from("test"),
  })));
  const transfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["voice"], "second.opus", {type: "audio/ogg"}));
    return data;
  });
  await page.locator(".media-input > label").dispatchEvent("drop", {dataTransfer: transfer});
  await expect(page.locator(".media-input article")).toHaveCount(3);
  await page.getByRole("button", {name: "Extract and review"}).click();
  const speech = page.getByRole("textbox", {name: /SPEECH/});
  await expect(speech).toHaveCount(2, {timeout: 12000});
  await speech.first().fill("Support card payments");
  await expect(page.getByText("Corrected · show original extraction")).toBeVisible();
  await page.locator(".media-input input[type=checkbox]").check();
  const sent = page.waitForRequest("**/projects/voice/analyses");
  await page.getByRole("button", {name: "Analyze request"}).click();
  expect((await sent).postDataJSON().excerpts).toEqual([
    {upload_id: "note.ogg", index: 0, text: "Support card payments", verified: true},
    {upload_id: "screen.png", index: 0, text: "View orders"},
    {upload_id: "second.opus", index: 0, text: "Payments accepted"},
  ]);
});

test("mixed sources require review and exclude visual guesses", async ({ page }) => {
  const project = { id: "shop", name: "Shop", state_revision: 0 };
  await page.route("**/api/v1/projects", route =>
    route.fulfill({ json: route.request().method() === "GET" ? [] : project }));
  await page.route("**/api/v1/projects/shop/**", route => {
    const path = new URL(route.request().url());
    if (path.pathname.endsWith("/uploads")) {
      return route.fulfill({ status: 202, json: { id: path.searchParams.get("filename"), status: "Queued" } });
    }
    if (path.pathname.includes("/uploads/")) {
      return route.fulfill({ json: { id: path.pathname.split("/").pop(), status: "ready", parts: [
        {kind: "ocr", text: "Pay 0nline"},
        {kind: "interpretation", text: "Possibly a shopping cart"},
      ] } });
    }
    return route.fulfill({ status: 422, json: {detail: "Mock analysis"} });
  });
  await page.goto("/");
  await page.locator("#project-name").fill("Shop");
  await page.locator("#source-text").fill("Build a store");
  const upload = page.locator("input[type=file]");
  await upload.setInputFiles(["one.pdf", "two.png"].map(name => ({
    name, mimeType: "application/octet-stream", buffer: Buffer.from("sample"),
  })));
  await page.getByRole("button", {name: "Extract and review"}).click();
  await expect(page.getByText("Possibly a shopping cart", {exact: false})).toHaveCount(2);
  await page.getByRole("button", {name: "Remove"}).last().click();
  await page.getByRole("textbox", {name: "OCR"}).fill("Pay online");
  const sent = page.waitForRequest("**/projects/shop/analyses");
  await page.getByRole("button", {name: "Analyze request"}).click();
  expect((await sent).postDataJSON().excerpts).toEqual([{upload_id: "one.pdf", index: 0, text: "Pay online"}]);
});
