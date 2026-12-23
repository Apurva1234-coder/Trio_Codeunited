# Architecture Visualization

Baseline before edits: 313 backend tests passed, one opt-in PostgreSQL test skipped.
Eight browser tests passed. TypeScript and targeted lint passed.

- [x] 1. Stable layout and refresh
- [x] 2. Directional relationships
- [x] 3. Dependencies and blocker impact
- [x] 4. Inspector and evidence
- [x] 5. Filters and dynamic grouping
- [x] 6. Navigation and scale
- [x] 7. Accessibility and responsive layout
- [x] 8. Full regression and documentation

## What changed

The old canvas lacked durable drag handling during refresh, clear edge semantics, path exploration and convenient evidence navigation. Workflow edits could leave stale architecture on screen. React Flow still renders the four views. ELK still calculates automatic positions. The existing project architecture response supplies nodes, typed links and blockers. Brief and source records supply the evidence. No new dependencies, storage, migrations, endpoints or model calls are required.

## Audit follow-up

| # | Capability | Result |
|---|---|---|
|1|Requirement-driven generation|Retained existing backend resolution and generation.|
|2|Interactive diagrams|Enhanced all four views and added a list alternative.|
|3|Connections|Edges track dragged nodes. Forward parallel links use separate lanes.|
|4|Direction and labels|Typed arrows, hover descriptions and keyboard inspection.|
|5|Layout|Cached ELK positions with grid fallback on failure.|
|6|Navigation|Fit, zoom, percentage, pan, center, minimap, fullscreen and reset.|
|7|Dragging|Controlled movement with per-view in-memory overrides.|
|8|Module information|Navigable inspector with status, review, purpose and context when supplied.|
|9|Dependency highlighting|Indexed traversal with visited nodes to terminate cycles.|
|10|Status and legends|Text badges, accents and a legend based on current data.|
|11|Blockers|Backend paths, root, count, direct and indirect impact, reasons and available questions.|
|12|Search and grouping|Search, filters, collapse and expansion by backend category.|
|13|Evidence|Linked requirements, quotes and existing media references with fallback.|
|14|Scale|Measured branching layouts through 200 nodes. Dense networks remain a separate case.|
|15|Updates|Workflow and review refreshes plus focus refresh. No server push.|
|16|Future readiness and reevaluation|Consumes existing status and graph data. No new calculations or decision rules.|
|17|Responsive accessibility|Keyboard and touch interaction, responsive inspector, reduced motion and list. Formal accessibility certification remains outstanding.|

## Explorer workflow

1. Choose an analyzed project and open Architecture to see component responsibilities. Show connections enables component links. Dependencies shows connected groups and offers a separate list of independent components. Its links include development, runtime, data and integration relationships. Blockers projects reported paths. Traceability starts with one item using Trace from.
2. Search by name, description or category. Combine category, status, review, blocking, entity and relationship filters. Collapse a category to count matching members and expose external links. Internal links return on expansion. Inspecting a grouped relationship shows original endpoints. Clear filters to restore context.
3. Select a module. Direct highlights immediate neighbors. Connected follows relationships in either direction. Upstream and Downstream follow hard dependencies only. Focus chain isolates the selection and traced nodes within the view. In Traceability, select an item and use Expand connections or Focus trace here to explore further. Show more connections increases the per-item limit when needed.
4. Read each arrow from source to target. A → B for depends_on means A is **Required by** B. Optional links read **Optionally used by**, conditional links **Condition for**, integration **Integrates with**, blocks **Blocks**, enables **Enables**, requires **Required for** and conflicts **Conflicts with**. Patterns and colors supplement wording. Select an edge to inspect its explanation, blocking flag and endpoints.
5. Use Show impact to focus on a reported root and its affected modules. Counts use distinct affected component IDs. A path through intervening components is indirect. Follow a path entry or linked clarification. Optional or conditional edges alone never create a blocker.
6. Follow a requirement or evidence quote. Character ranges are checked against the text using Unicode code points. A unique exact quote can recover an offset. Ambiguous matches fall back to the source without guessed coordinates. Existing media references provide page or time information and authorized access to originals when available. A file reference does not guarantee an exact viewer seek.
7. Dragging edits local coordinates only. Fit view changes the camera. Auto layout clears position overrides and reruns layout. Reset layout also clears selection and filters. Use the zoom percentage for 100%, or Center selected, pan arrows and the minimap. The minimap starts enabled at 15 or more nodes. Fullscreen expands the workspace within the page.
8. Status-only refreshes reuse layout when topology is unchanged. Async work is guarded against obsolete results. A failed refresh can retain the previous graph with a warning. Changes to visible topology can trigger layout and refitting. Positions are scoped to the mounted explorer and view. Reloading or leaving the workspace can discard them. Dragging can introduce overlap. Use Auto layout to recover.

## Validation

Baseline and final backend runs each passed 313 tests with zero failures and one opt-in PostgreSQL skip. Isolated SQLite and mock providers covered architecture, API, V4, readiness, reconciliation and media. Ruff passed. A Starlette deprecation warning remains. The eight existing browser tests passed before and after changes. TypeScript, ESLint and the production webpack build passed.

| Nodes | ELK elapsed ms | Open to sampled DOM ms | Overlapping node boxes |
|---:|---:|---:|---:|
|5|172|1056|0|
|15|221|1047|0|
|30|270|1084|0|
|55|342|1413|0|
|100|361|1749|0|
|200|838|2216|0|

One local Chrome development run with two Playwright workers and deterministic branching graphs of N−1 links. The second timer starts before the Architecture tab click and includes test polling until the expected nodes appear. These are samples, not production latency or frame-rate guarantees. The test checks node boxes and edge counts. Edge crossings, label collisions and heavily cyclic or dense graphs may still require zoom, filtering or list navigation. No live Gemini, real device, screen reader or PostgreSQL verification was performed.

The full browser run passed 28 tests in 52.6 seconds. A final separate capability rejection test passed after the build, with lint and TypeScript rerun. Combined coverage is 29 distinct passes, zero failures and zero skips. Existing tests were retained. New tests use mocked API responses. Run pnpm exec playwright test --workers=2 in frontend with PLAYWRIGHT_CHANNEL set to chrome to repeat the suite.

## Local startup

Use the original inner project directory in two PowerShell windows. If already running, refresh the browser first. For a restart, stop only the respective development process with Ctrl+C in its terminal. The backend is unchanged. Use the existing local-only test setup and leave the private environment file untouched.

Backend if needed

```powershell
Set-Location 'C:\Users\hemla\Downloads\Trio_Codeunited-main\Trio_Codeunited-main\backend'
$env:APP_ENV = 'development'
$env:LOCAL_AUTH_BYPASS = 'true'
$env:DATABASE_URL = 'sqlite:///./var/manual-media-test.db'
$env:UPLOAD_ROOT = 'var/manual-media-uploads'
$env:BACKEND_URL = 'http://127.0.0.1:8010'
$env:FRONTEND_URL = 'http://localhost:3000'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

Frontend

```powershell
Set-Location 'C:\Users\hemla\Downloads\Trio_Codeunited-main\Trio_Codeunited-main\frontend'
$env:NEXT_PUBLIC_API_URL = 'http://127.0.0.1:8010'
pnpm dev --hostname 127.0.0.1 --port 3000
```

Open [BriefReady](http://localhost:3000). No migration or new installation is necessary in this workspace.

## Manual testing checklist

Use existing analyzed projects for read-only checks. Review actions change project data, so reserve them for a disposable test project. No fresh analysis is needed.

- [ ] Switch between two projects and verify labels, selections and positions stay isolated.
- [ ] Compare all four views with the project data. Check loading, an empty graph and no search matches.
- [ ] Drag a node, track its arrows, change selection, switch graph views and return. Refocus the window and check position retention.
- [ ] Compare Fit view, Auto layout and Reset layout. Try zoom, percentage reset, pan, centering, minimap and fullscreen.
- [ ] Inspect source, target, label, line pattern, explanation and blocking flag for each available relationship. Compare parallel links.
- [ ] Walk Direct, Upstream, Downstream and Connected from a middle node. Try Focus chain and Escape. Check a cycle if available.
- [ ] Follow Show impact to a known root. Compare counts, direct and indirect paths, reasons and question links with the reported blockers.
- [ ] Check description, status, review issues, requirements, capabilities and neighbor links. Verify optional edges alone do not mark a module blocked.
- [ ] Follow a text quote and check highlighting. Compare scanned and digital PDF pages, screenshots, images, voice notes and video times with originals. Check fallback when references are incomplete.
- [ ] Search names and descriptions. Combine each filter, collapse and expand groups, inspect original endpoints and clear filters.
- [ ] Try a large project. Check long titles, crowded edges and the list alternative. Confirm status text stays readable during highlighting.
- [ ] Use Tab, arrow keys, Enter and Escape with visible focus. Check reduced motion, phone and tablet layouts and touch selection.
- [ ] On disposable data only, approve and reject separate components and capabilities. Save a workflow change and reopen Architecture to verify refresh.
- [ ] In an isolated browser session, briefly simulate offline mode during a focus refresh. Check the warning and previous graph. Reconnect and refocus to recover.
# Architecture and dependency view projection

The Architecture and Dependencies tabs use the exploration projection from
the version before the blocker intelligence upgrade. This restores the earlier
component readiness labels and relationship presentation. Blockers and
Traceability continue to use the canonical intelligence graph.

Both projections are calculated from the same saved project revision. The
earlier view can therefore show a component awaiting developer review while
the Blockers tab shows an unresolved decision affecting that component.
