import type { Page } from "@playwright/test";

// Compose the snapshot from each test's existing graph and readiness fixtures.
export async function mockIntelligence(page: Page) {
  await page.route("**/api/v1/projects/*/intelligence", async route => {
    try {
      const base = route.request().url().replace(/\/intelligence$/, "");
      const result = await page.evaluate(async url => {
        const [graph, readiness] = await Promise.all([
          fetch(url + "/architecture"), fetch(url + "/readiness"),
        ]);
        if (!graph.ok || !readiness.ok) return { failed: true as const };
        return { failed: false as const, graph: await graph.json(), readiness: await readiness.json() };
      }, base);
      if (result.failed) await route.fulfill({status: 503, json: {detail: "Unavailable"}});
      else await route.fulfill({json: {project_revision: result.readiness.project_revision ?? 0,
        graph: result.graph, readiness: result.readiness}});
    } catch (error) {
      if (!page.isClosed() && !String(error).includes("Test ended")) throw error;
    }
  });
}
