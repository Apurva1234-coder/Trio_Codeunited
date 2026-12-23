import { expect, test, type Page } from "@playwright/test";
import { mockIntelligence } from "./intelligence-mock";

test("refresh proposals and review component applicability", async ({page}) => {
  await workspace(page);
  const refresh = page.waitForRequest(request => request.url().endsWith("/architecture/refresh"));
  await page.getByRole("button", {name:"Refresh architecture proposals"}).click();
  expect((await refresh).method()).toBe("POST");
  await page.locator('.react-flow__node[data-id="module-0"]').click();
  const update = page.waitForRequest(request => request.url().includes("/architecture/components/"));
  await page.getByLabel("Applicability").selectOption("conditional");
  expect((await update).postDataJSON()).toEqual({applicability:"conditional"});
  await expect(page.getByLabel("Applicability")).toHaveValue("conditional");
});

async function workspace(page: Page, count = 4, parallel = false, impact = false, evidence = false, workflow = false, dependency = false) {
  let status = "unassessed";
  let reviewStatus = "proposed";
  let applicability = "applicable";
  await page.route("**/api/v1/**", route => {
    const path = new URL(route.request().url()).pathname;
    const project = path.includes("/beta/") ? "beta" : "alpha";
    const nodes = Array.from({length: count}, (_, index) => ({
      id: "module-" + index, type: "component", label: project + " " + index,
      status, review_status: index === 0 ? reviewStatus : "proposed", applicability: index === 0 ? applicability : "applicable", category: index % 2 ? "data" : "processing",
      provenance: "registry", description: "Module number " + index, source_requirement_ids: evidence && index === 1 ? ["req"] : [],
    }));
    const edges = nodes.slice(1).map((node, index) => ({
      id: "link-" + index, source: nodes[Math.floor(index / 3)].id, target: node.id,
      source_type: "component", target_type: "component", type: "depends_on",
      blocking: false, explanation: "Needed for stage " + index,
    }));
    if (dependency) {
      edges.pop();
      edges[0].type = "reads_from";
      Object.assign(edges[0], {dependency_details: {kind:"data", applicability:"applicable",
        evidence:[{requirement_id:"req", evidence:[{quote:"Verified data access", verified:true}]}]}});
    }
    if (parallel) edges.push({...edges[0], id:"optional", type:"optional_depends_on", explanation:"Optional integration"});
    if (impact) edges.push({...edges[0], id:"cycle", source:"module-4", target:"module-0"});
    const blockers = impact ? [1,4].map(number => ({
      component_id:"module-" + number, root_component_id:"module-0", requirement_id:null,
      explanation:"Pending prerequisite review", dependency_path:number === 1 ? ["module-0","module-1"] : ["module-0","module-1","module-4"],
    })) : [];
    const quote = "Pay online";
    const refs = ["scan.pdf","note.ogg","screen.png","video.mp4"].map((filename, index) => ({
      filename, upload_id: "file-" + index, start:2, end:12, kind:["ocr","speech","ocr","ocr"][index],
      page:index===0 ? 2 : undefined, start_s:index%2 ? 3.2 : undefined,
    }));
    if (path.includes("/architecture/components/")) {
      const patch = route.request().postDataJSON();
      if (patch.status) nodes[0].review_status = reviewStatus = patch.status;
      if (patch.applicability) nodes[0].applicability = applicability = patch.applicability;
      return route.fulfill({json:{nodes,edges,blockers}});
    }
    if (path.endsWith("/architecture/refresh")) return route.fulfill({json:{nodes,edges,blockers}});
    if (path.endsWith("/workflows/wf")) {
      status = "ready_to_develop";
      return route.fulfill({json:route.request().postDataJSON()});
    }
    const responses: Record<string, unknown> = {
      "upload-policy": {extensions:["pdf"], max_bytes:104857600, max_seconds:1800},
      projects: ["alpha", "beta"].map(id => ({id, name: "Project " + id, state_revision: 1})),
      sources: [{id:"source", original_text:"🌍 " + quote, media_refs:refs}],
      brief: {project_type:"general", objective:"Fixture", completion_note:"Test", overview: "Test", goals: [], workflows: workflow ? [{id:"wf",identity_key:"flow",actor:"User",goal:"Review",trigger:"Open",preconditions:[],steps:["Start"],expected_outcome:"Viewed",alternatives:[],failure_scenarios:[],related_goal_ids:[],related_requirement_ids:[],evidence:[],origin:"ai",review_state:status === "unassessed" ? "required" : "accepted"}] : [], requirements: evidence ? [{id:"req",title:"Payment",status:"confirmed", evidence:[{quote,source_id:"source",start_offset:2,end_offset:12}]}] : [], deliverables: [], open_questions: [], review_items: []},
      readiness: {current_scope_approval:"pending", workflow_coverage:null, architecture_readiness:null, requirement_completeness:0, architecture_component_states: {}, category_readiness: [], critical_blockers: [], unresolved_decisions: []},
      architecture: {nodes, edges, blockers, dependency_view: dependency ? {
        connected_groups: [nodes.slice(0, -1).map(node => node.id)],
        independent_component_ids: [nodes[nodes.length - 1].id],
      } : undefined},
    };
    return route.fulfill({json: responses[path.split("/").pop()!] ?? []});
  });
  await mockIntelligence(page);
  await page.goto("/");
  const open = page.locator('button[aria-label="Open navigation"]');
  if ((page.viewportSize()?.width ?? 1280) <= 900 && await open.isVisible()) await open.tap();
  await page.getByRole("button", {name: "Project alpha"}).click();
  await page.evaluate(() => performance.mark("open-graph"));
  await page.getByRole("tab", {name: /Architecture/}).click();
  await expect(page.locator(".react-flow__node")).toHaveCount(count, {timeout: 15000});
  return async () => {
    status = "ready_to_develop";
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  };
}

test("overview, dependencies and traceability have distinct focused views", async ({page}) => {
  await workspace(page, 5);
  await expect(page.getByLabel("Architecture overview")).toContainText("Component responsibilities");
  await expect(page.locator(".architecture-node-description")).toHaveCount(5);
  await expect(page.locator(".react-flow__edge")).toHaveCount(0);
  await page.getByRole("button", {name:"Show connections"}).click();
  await expect(page.locator(".react-flow__edge")).toHaveCount(4);
  await page.getByRole("tab", {name:"Dependencies", exact:true}).click();
  await expect(page.getByLabel("Dependency overview")).toContainText("1 connected groups");
  await expect(page.locator(".react-flow__edge")).toHaveCount(4);
  await page.getByRole("tab", {name:"Traceability", exact:true}).click();
  await page.getByLabel("Trace from").selectOption("module-3");
  await expect(page.locator(".react-flow__node")).toHaveCount(2);
  await page.locator('.react-flow__node[data-id="module-0"]').click();
  await page.getByRole("button", {name:"Expand connections"}).click();
  await expect(page.locator(".react-flow__node")).toHaveCount(4);
  await page.getByRole("button", {name:"Focus trace here"}).click();
  await expect(page.getByLabel("Trace from")).toHaveValue("module-0");
  await expect(page.locator(".react-flow__node")).toHaveCount(4);
});

test("dependency groups separate independent components and expose evidence", async ({page}) => {
  await workspace(page, 4, false, false, false, false, true);
  await page.getByRole("tab", {name:"Dependencies"}).click();
  await expect(page.locator('.react-flow__edge[data-id="link-0"]')).toHaveAttribute("aria-label", /Reads from/);
  await page.locator('.react-flow__edge[data-id="link-0"]').focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".relation-info")).toContainText("Verified data access");
  await page.getByLabel("Dependency groups").selectOption("independent");
  await expect(page.locator(".react-flow__node")).toHaveCount(1);
  await expect(page.locator(".react-flow__node")).toContainText("alpha 3");
  await expect(page.locator(".react-flow__edge")).toHaveCount(0);
});

test("blocker view shows the canonical root and its scoped impact", async ({page}) => {
  const refresh = await workspace(page);
  const node = (id: string, type: string, label: string) => ({
    id, type, label, status: "active", description: label, provenance: "registry", source_requirement_ids: [],
  });
  const root = {id: "blocker-1", requirement_id: "decision-1", title: "Access policy",
    category: "client_decision", severity: "high", owner: "client", state: "active",
    explanation: "Access policy is required for enforcement.", resolution_condition: "Confirm access policy.",
    evidence: [], resolution_evidence: [], direct_component_ids: ["module-0"],
    affected_component_ids: ["module-0"], questions: [{id: "question-1", text: "Who has access?"}]};
  await page.route("**/projects/alpha/intelligence", route => route.fulfill({json: {
    project_revision: 2, readiness: {project_revision: 2, current_scope_approval: "pending",
      workflow_coverage: null, architecture_readiness: null, requirement_completeness: 0,
      architecture_component_states: {}, category_readiness: [], critical_blockers: [], unresolved_decisions: []},
    graph: {project_revision: 2, blocker_calculation_state: "evaluated",
      nodes: [node("module-0", "component", "Enforcement"), node("decision-1", "requirement", "Access policy"),
        node("blocker-1", "blocker", "Access policy")],
      edges: [], blocker_roots: [root], blockers: [{id: "blocker-1", root_id: "blocker-1",
        requirement_id: "decision-1", component_id: "module-0", dependency_path: ["module-0"],
        explanation: root.explanation, questions: root.questions}]},
  }}));
  await refresh();
  await page.getByRole("tab", {name: "Blockers"}).click();
  await expect(page.getByLabel("Blocker summary")).toContainText("1 active root blockers · 1 affected components");
  await page.getByRole("button", {name: /Access policy · high/}).click();
  await expect(page.locator(".architecture-details")).toContainText("Confirm access policy.");
  await expect(page.locator(".architecture-details")).toContainText("Who has access?");
  await page.getByLabel("Blocker resolution status").selectOption("resolved");
  await expect(page.getByRole("button", {name: /Access policy · high/})).toHaveCount(0);
});

test("architecture and dependencies use the earlier projection while other tabs retain the canonical graph", async ({page}) => {
  const refresh = await workspace(page);
  const component = {id: "module-0", type: "component", label: "Canonical component", status: "blocked",
    description: "Component", provenance: "registry", source_requirement_ids: []};
  const root = {id: "blocker-1", requirement_id: "decision-1", title: "Decision", category: "client_decision",
    severity: "high", owner: "client", state: "active", explanation: "Decision required",
    resolution_condition: "Confirm decision", evidence: [], resolution_evidence: [],
    direct_component_ids: ["module-0"], affected_component_ids: ["module-0"], questions: []};
  const graph = {nodes: [component, {...component, id: "decision-1", type: "requirement", label: "Decision"},
    {...component, id: "blocker-1", type: "blocker", label: "Decision blocker"}], edges: [],
    blocker_roots: [root], blockers: [{root_id: root.id, requirement_id: "decision-1", component_id: "module-0",
      dependency_path: ["module-0"], explanation: "Decision required"}],
    exploration_graph: {nodes: [{...component, label: "Earlier component", status: "awaiting_developer_review"}],
      edges: [], blockers: []}};
  await page.route("**/projects/alpha/intelligence", route => route.fulfill({json: {
    project_revision: 2, graph, readiness: {project_revision: 2, current_scope_approval: "pending",
      workflow_coverage: null, architecture_readiness: null, requirement_completeness: 0,
      architecture_component_states: {}, category_readiness: [], critical_blockers: [], unresolved_decisions: []},
  }}));
  await refresh();
  const node = page.locator('.react-flow__node[data-id="module-0"]');
  await expect(node).toContainText("Earlier component");
  await page.getByRole("tab", {name: "Dependencies", exact: true}).click();
  await page.getByLabel("Dependency groups").selectOption("independent");
  await expect(node).toContainText("Earlier component");
  await page.getByRole("tab", {name: "Blockers", exact: true}).click();
  await expect(node).toContainText("Canonical component");
  await page.getByRole("tab", {name: "Traceability", exact: true}).click();
  await page.getByLabel("Trace from").selectOption("blocker-1");
  await expect(page.locator('.react-flow__node[data-id="blocker-1"]')).toContainText("Decision blocker");
});

test("drag, refresh, fit and reset keep the project graph separate", async ({page}) => {
  const refresh = await workspace(page);
  const node = page.locator('.react-flow__node[data-id="module-0"]');
  await expect(node).toBeVisible();
  const position = () => node.evaluate(element => element.style.transform);
  await node.hover();
  const original = await position();
  const box = (await node.boundingBox())!;
  const left = box.x + box.width / 2;
  const top = box.y + box.height / 2;
  await page.mouse.move(left,top);
  await page.mouse.down();
  await page.mouse.move(left + 40, top + 65, {steps: 10});
  await page.mouse.up();
  await expect.poll(position).not.toBe(original);
  const moved = await position();
  await node.click();
  await refresh();
  await expect(node).toContainText("ready to develop");
  await expect(page.locator(".architecture-details h3")).toHaveText("alpha 0");
  await page.getByText("Fit view", {exact:true}).click();
  expect(await position()).toBe(moved);
  await page.getByRole("tab", {name:"Dependencies"}).click();
  await expect(node).toBeVisible();
  await expect.poll(position).not.toBe(moved);
  await page.getByRole("tab", {name:"Architecture", exact:true}).click();
  await expect.poll(position).toBe(moved);
  await page.getByText("Layout", {exact:true}).click();
  await page.getByText("Reset layout").click();
  await expect.poll(position).toBe(original);
  await page.getByRole("button", {name:"Project beta"}).click();
  await page.getByRole("tab", {name:/^Architecture\s+\d/}).click();
  await expect(node).toContainText("beta 0");
});

test("relationship direction, styles and keyboard inspector", async ({page}) => {
  await workspace(page, 4, true);
  await page.getByRole("button", {name:"Show connections"}).click();
  const mandatory = page.locator('.react-flow__edge[data-id="link-0"]');
  const optional = page.locator('.react-flow__edge[data-id="optional"]');
  await expect(mandatory).toHaveAttribute("aria-label", /alpha 0 Required by alpha 1/);
  await expect(optional.locator(".react-flow__edge-path")).toHaveCSS("stroke-dasharray", /8.*5/);
  expect(await mandatory.locator("path").first().getAttribute("d")).not.toEqual(await optional.locator("path").first().getAttribute("d"));
  await optional.locator("text").click();
  await expect(page.locator(".relation-info")).toContainText("Optional integration");
  await mandatory.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".relation-info")).toContainText("Needed for stage 0");
});

test("direct and transitive paths stop on cycles and honor blocker roots", async ({page}) => {
  await workspace(page, 5, false, true);
  await page.getByRole("button", {name:"Show connections"}).click();
  await page.locator('[data-id="module-1"].react-flow__node').click();
  await expect(page.locator(".path-upstream")).toContainText("alpha 0");
  await expect(page.locator(".path-downstream")).toContainText("alpha 4");
  await page.getByText("Upstream",{exact:true}).click();
  await expect(page.locator(".path-upstream")).toHaveCount(2);
  await page.getByText("Downstream",{exact:true}).click();
  await expect(page.locator(".path-downstream")).toHaveCount(4);
  await page.getByText("Connected",{exact:true}).click();
  await expect(page.locator(".path-muted")).toHaveCount(0);
  await page.getByText("Show impact (2)").click();
  await expect(page.locator(".path-impact")).toHaveCount(2);
  await expect(page.locator(".architecture-blockers")).toContainText("Indirect");
  await expect(page.locator(".react-flow__edge")).toHaveCount(2);
  await page.keyboard.press("Escape");
  await expect(page.locator(".path-impact")).toHaveCount(0);
});

test("module inspector links neighbors, reviewed sources and media locations", async ({page}) => {
  await workspace(page,4,false,false,true);
  await page.locator('.react-flow__node[data-id="module-1"]').click();
  const panel = page.locator(".module-trace");
  await expect(panel).toContainText("Depends on (1)");
  await expect(panel).toContainText("scan.pdf · OCR · page 2");
  await expect(panel).toContainText("note.ogg · SPEECH · 3.2 s");
  await expect(panel).toContainText("video.mp4 · OCR · 3.2 s");
  await expect(panel.getByText(/screen.png/)).toHaveAttribute("href", /projects\/alpha\/uploads\/file-2\/original$/);
  await panel.getByText("alpha 0", {exact:true}).click();
  await expect(panel).toContainText("Required by (3)");
  await panel.getByText("alpha 1", {exact:true}).click();
  await panel.getByText("View excerpt").click();
  await expect(page.locator(".source-highlight")).toHaveText("Pay online");
});

test("filters, group projection, original endpoints and restore", async ({page}) => {
  await workspace(page,4,true);
  await page.getByRole("button", {name:"Show connections"}).click();
  const nodes = page.locator(".react-flow__node");
  await page.getByText("Advanced filters").click();
  await page.getByLabel("Filter relationship").selectOption("optional_depends_on");
  await expect(nodes).toHaveCount(2);
  await page.getByRole("button", {name:"Clear filters"}).click();
  await page.getByText("Groups", {exact:true}).click();
  await page.getByText("Collapse groups").click();
  await expect(nodes).toHaveCount(2);
  await page.locator('.react-flow__edge[data-id="optional"] text').click();
  await expect(page.locator(".relation-info")).toContainText("alpha 1");
  await nodes.filter({hasText:"data (2)"}).click();
  await expect(nodes).toHaveCount(3);
  await page.getByText("Expand all").click();
  await expect(nodes).toHaveCount(4);
  await page.getByRole("tab",{name:"Traceability"}).click();
  await page.getByLabel("Trace from").selectOption("module-0");
  await page.getByLabel("Filter status").selectOption("unassessed");
  await page.getByLabel("Filter review").selectOption("proposed");
  await page.getByLabel("Filter entity").selectOption("component");
  await page.getByLabel("Filter component group").selectOption("data");
  await expect(nodes).toHaveCount(2);
  await page.getByPlaceholder("Find modules or entities").fill("missing term");
  await expect(page.getByText(/No matches/)).toBeVisible();
  await page.getByRole("button", {name:"Clear filters"}).click();
  await expect(nodes).toHaveCount(4);
});

test("zoom, pan, center, minimap and fullscreen", async ({page}) => {
  await workspace(page);
  await page.getByRole("button", {name:"Fullscreen", exact:true}).click();
  await expect(page.locator(".explorer-full")).toBeVisible();
  const zoom = page.getByLabel("Reset zoom to 100%");
  await zoom.click();
  await expect(zoom).toHaveText("100%");
  await page.getByLabel("Zoom out", {exact:true}).click();
  await expect(zoom).not.toHaveText("100%");
  await page.getByLabel("Zoom in", {exact:true}).click();
  const view = page.locator(".react-flow__viewport");
  const previous = await view.getAttribute("style");
  await page.getByLabel("Pan left").click();
  await expect(view).not.toHaveAttribute("style",previous!);
  await page.getByText("Fit view", {exact:true}).click();
  await page.locator('.react-flow__node[data-id="module-0"]').click();
  await page.getByText("Center selected").click();
  await page.getByText("Minimap", {exact:true}).click();
  const map = page.locator(".react-flow__minimap");
  await expect(map).toBeVisible();
  const centered = await view.getAttribute("style");
  await map.click({position:{x:20,y:20}});
  await expect(view).not.toHaveAttribute("style",centered!);
  await page.getByRole("button", {name:"Exit fullscreen"}).click();
  await expect(page.locator(".explorer-full")).toHaveCount(0);
});

for (const count of [5,15,30,55,100,200]) {
  test("measured layout " + count, async ({page}) => {
    test.setTimeout(60000);
    await workspace(page,count);
    await page.getByRole("button", {name:"Show connections"}).click();
    await expect(page.getByRole("button", {name:"Hide connections"})).toBeVisible();
    const measurements = await page.locator(".react-flow__node").evaluateAll(nodes => {
      const boxes = nodes.map(node => node.getBoundingClientRect());
      const overlaps = boxes.some((box,index) => boxes.slice(index+1).some(other =>
        box.left < other.right && box.right > other.left && box.top < other.bottom && box.bottom > other.top));
      const duration = performance.getEntriesByName("BriefReady layout " + nodes.length).at(-1)?.duration;
      return {overlaps, layout:Math.round(duration ?? -1), open:Math.round(performance.now()-performance.getEntriesByName("open-graph")[0].startTime)};
    });
    console.log("MEASURE",count,measurements);
    expect(measurements.layout).toBeGreaterThanOrEqual(0);
    expect(measurements.overlaps).toBe(false);
    await expect(page.locator(".react-flow__edge")).toHaveCount(count-1);
    await page.getByText("Fit view",{exact:true}).click();
    if (count >= 15) await expect(page.locator(".react-flow__minimap")).toBeVisible();
  });
}

test("keyboard selection, list, legend and escape", async ({page}) => {
  await workspace(page);
  await page.getByRole("button", {name:"Show connections"}).click();
  const node = page.locator('.react-flow__node[data-id="module-0"]');
  await node.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".architecture-details h3")).toHaveText("alpha 0");
  await page.keyboard.press("Escape");
  await expect(page.locator(".architecture-details h3")).toHaveText("Project structure");
  await page.getByText("Legend & direction").click();
  await expect(page.locator(".diagram-key")).toContainText("Required by");
  await page.getByRole("button", {name:"Browse as list"}).click();
  await page.locator(".explorer-directory button").filter({hasText:"Needed for stage 0"}).click();
  await expect(page.locator(".relation-info")).toBeVisible();
  await page.getByRole("tab",{name:"Architecture",exact:true}).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab",{name:"Dependencies"})).toHaveAttribute("aria-selected","true");
});

for (const width of [390,820]) {
  test("touch inspector width " + width, async ({browser}) => {
    const page = await browser.newPage({viewport:{width,height:900},hasTouch:true,reducedMotion:"reduce"});
    try {
      await page.route("**/api/v1/auth/me", route => route.fulfill({json:{id:"local"}}));
      await workspace(page);
      await page.getByRole("button", {name:"Browse as list"}).tap();
      await page.locator(".explorer-directory button").first().tap();
      await expect(page.locator(".architecture-details h3")).toHaveText("alpha 0");
      const box = (await page.locator(".architecture-canvas").boundingBox())!;
      expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
      await page.getByText("Close details").tap();
    } finally {
      await page.close();
    }
  });
}

for (const review of ["Approve", "Reject"]) {
  test("component review " + review, async ({page}) => {
    await workspace(page);
    await page.locator('.react-flow__node[data-id="module-0"]').click();
    const patch = page.waitForRequest("**/architecture/components/module-0");
    await page.getByRole("button",{name:review + " component"}).click();
    expect((await patch).method()).toBe("PATCH");
    const value = review === "Approve" ? "approved" : "rejected";
    expect((await patch).postDataJSON()).toEqual({status:value});
    await expect(page.locator(".architecture-details")).toContainText("review: " + value);
  });
}

test("unavailable refresh preserves graph, then empty response clears it", async ({page}) => {
  const refresh = await workspace(page);
  await page.route("**/projects/alpha/architecture", route => route.fulfill({status:503,json:{detail:"Unavailable"}}));
  await refresh();
  await expect(page.getByText(/Refresh failed/)).toBeVisible();
  await expect(page.locator(".react-flow__node")).toHaveCount(4);
  await page.route("**/projects/alpha/architecture", route => route.fulfill({json:{nodes:[],edges:[],blockers:[]}}));
  await refresh();
  await expect(page.getByText(/Architecture proposals will appear/)).toBeVisible();
});

test("auto layout restores the baseline after keyboard movement", async ({page}) => {
  await workspace(page);
  const node = page.locator('.react-flow__node[data-id="module-0"]');
  await node.focus();
  const original = await node.evaluate(item => item.style.transform);
  await page.keyboard.press("Enter");
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => node.evaluate(item => item.style.transform)).not.toBe(original);
  await page.getByRole("button",{name:"Auto layout"}).click();
  await expect.poll(() => node.evaluate(item => item.style.transform)).toBe(original);
});

test("announce layout and refresh the architecture after workflow approval", async ({page}) => {
  await page.addInitScript(() => {
    const observer = new MutationObserver(() => {
      if (document.querySelector(".graph-empty[role=status]")?.textContent?.includes("Arranging modules")) {
        document.documentElement.dataset.arranging = "seen";
        observer.disconnect();
      }
    });
    observer.observe(document, {childList:true,subtree:true});
  });
  await workspace(page,4,false,false,false,true);
  await expect(page.locator("html")).toHaveAttribute("data-arranging","seen");
  await page.getByRole("tab",{name:/Workflows/}).click();
  const refreshed = page.waitForResponse("**/projects/alpha/architecture");
  await page.getByRole("button",{name:"Approve",exact:true}).click();
  await refreshed;
  await expect(page.getByText("Approved",{exact:true})).toBeVisible();
  await page.getByRole("tab",{name:/Architecture/}).click();
  await expect(page.locator(".architecture-node-status").first()).toHaveText("ready to develop");
});

test("capability rejection submits the existing review contract", async ({page}) => {
  const refresh = await workspace(page);
  const capability = {id:"cap", type:"capability", label:"Reviewable scope", status:"proposed",
    review_status:"required", description:"Optional scope", provenance:"ai_inferred", source_requirement_ids:[]};
  const graph = {nodes:[capability], edges:[], blockers:[]};
  await page.route("**/projects/alpha/architecture", route => route.fulfill({json:graph}));
  await page.route("**/capabilities/cap", route => {
    expect(route.request().method()).toBe("PATCH");
    expect(route.request().postDataJSON()).toEqual({review_state:"rejected"});
    capability.review_status = "rejected";
    return route.fulfill({json:graph});
  });
  await refresh();
  await page.getByRole("tab",{name:"Traceability"}).click();
  await page.locator('.react-flow__node[data-id="cap"]').click();
  await page.getByRole("button",{name:"Reject capability"}).click();
  await expect(page.getByText(/Capability rejected and excluded/)).toBeVisible();
  await expect(page.getByRole("button",{name:"Reject capability"})).toHaveCount(0);
});

test("readiness summary shows module reasons and unassessed coverage", async ({page}) => {
  const refresh = await workspace(page);
  await page.route("**/projects/alpha/readiness", route => route.fulfill({json:{
    current_scope_approval:"pending", requirement_completeness:50, workflow_coverage:null,
    category_readiness:[], critical_blockers:[], unresolved_decisions:[],
    scores:{overall:50, assessed_count:1, module_count:2, modules:[
      {id:"a", label:"Payment", status:"awaiting_developer_review", score:50,
        resolved_weight:2,total_weight:2,approved:false,reasons:["Developer approval is pending."]},
      {id:"b",label:"Reports",status:"unassessed",score:null,resolved_weight:0,total_weight:0,
        approved:false,reasons:["No assessed supporting requirements are available."]}
    ]}
  }}));
  const response = page.waitForResponse("**/projects/alpha/readiness");
  await refresh();
  await response;
  const summary = page.getByRole("region",{name:"Project readiness"});
  await expect(summary.getByText("Overall module readiness").locator("..").getByText("50%",{exact:true})).toBeVisible();
  await summary.getByText("Score details").click();
  await expect(summary.getByText("Payment · 50%")).toBeVisible();
  await expect(summary.getByText("Reports · Unassessed")).toBeVisible();
  await expect(summary.getByText("Developer approval is pending.")).toBeVisible();
});
