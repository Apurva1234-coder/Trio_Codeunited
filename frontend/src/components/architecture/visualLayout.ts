import type { ProjectGraph } from "@/lib/api";

type GraphNode = ProjectGraph["nodes"][number];
export const CARD_WIDTH = 280;
export const CARD_HEIGHT = 168;

const layers = [
  { key: "people", label: "Users & stakeholders" },
  { key: "interfaces", label: "Application interfaces" },
  { key: "services", label: "Core services & modules" },
  { key: "support", label: "Supporting infrastructure" },
  { key: "integrations", label: "External integrations" },
  { key: "storage", label: "Database & storage" },
  { key: "other", label: "Other components" },
] as const;
type LayerKey = typeof layers[number]["key"];

// Presentation categories only. These do not create or change graph entities.
export function visualLayer(node: Pick<GraphNode, "category" | "label" | "type">): LayerKey {
  const category = (node.category ?? "").toLowerCase().replace(/[ -]+/g, "_");
  if (["user", "users", "actor", "stakeholder", "stakeholders", "user_role"].includes(category)
    || /^(users?|customers?|patients?|staff|stakeholders?|administrators?|admins?)$/i.test(node.label.trim())) return "people";
  if (["client_interface", "interface", "mobile", "frontend", "ui"].includes(category)) return "interfaces";
  if (["application_service", "processing", "security", "payments", "service", "module"].includes(category)) return "services";
  if (["infrastructure", "hosting", "runtime"].includes(category)) return "support";
  if (["integration", "external", "external_service"].includes(category)) return "integrations";
  if (["data", "storage", "database", "data_store"].includes(category)) return "storage";
  return "other";
}

export type VisualBand = { key: LayerKey; label: string; x: number; y: number; width: number; height: number };

export function arrangeArchitecture(
  entries: { id: string; layer: LayerKey }[],
  links: [string, string, string][],
  availableColumns = 3,
) {
  const positions = new Map<string, {x: number; y: number}>();
  const bands: VisualBand[] = [];
  const horizontalGap = 40;
  const verticalGap = 64;
  const maxColumns = Math.min(3, availableColumns, Math.max(1, Math.ceil(Math.sqrt(entries.length))));
  const entryById = new Map(entries.map(entry => [entry.id, entry]));
  const sidecars = new Map<string, string[]>();
  const attached = new Set<string>();
  // Place supporting components beside a directly connected functional component
  // when the canvas has room. No relationship is added for unconnected items.
  if (maxColumns > 1) {
    for (const entry of entries) {
      if (!["support", "integrations"].includes(entry.layer)) continue;
      const neighbors = links.flatMap(([, source, target]) =>
        source === entry.id ? [target] : target === entry.id ? [source] : []);
      const anchor = neighbors.filter(id => ["services", "interfaces"].includes(entryById.get(id)?.layer ?? ""))
        .sort((a, b) => Number(entryById.get(b)?.layer === "services") - Number(entryById.get(a)?.layer === "services")
          || a.localeCompare(b))[0];
      if (anchor) {
        sidecars.set(anchor, [...(sidecars.get(anchor) ?? []), entry.id]);
        attached.add(entry.id);
      }
    }
  }
  const mainColumns = maxColumns - (attached.size ? 1 : 0);
  const groups = layers.map(layer => ({
    ...layer,
    ids: entries.filter(entry => entry.layer === layer.key && !attached.has(entry.id)).map(entry => entry.id).sort(),
  })).filter(group => group.ids.length);

  // Order cards by the average position of their existing neighbors.
  const neighbors = new Map(entries.map(entry => [entry.id, new Set<string>()]));
  for (const [, source, target] of links) {
    neighbors.get(source)?.add(target);
    neighbors.get(target)?.add(source);
  }
  const order = new Map<string, number>();
  for (let pass = 0; pass < 3; pass++) {
    for (const group of groups) {
      group.ids.sort((a, b) => {
        const score = (id: string) => {
          const known = [...(neighbors.get(id) ?? [])].flatMap(other =>
            order.has(other) ? [order.get(other)!] : []);
          return known.length ? known.reduce((sum, n) => sum + n, 0) / known.length : (order.get(id) ?? 0);
        };
        return score(a) - score(b) || a.localeCompare(b);
      });
      group.ids.forEach((id, index) => order.set(id, index % mainColumns));
    }
  }

  const columns = Math.min(mainColumns, Math.max(1, ...groups.map(group => group.ids.length))) + (attached.size ? 1 : 0);
  const width = columns * CARD_WIDTH + (columns - 1) * horizontalGap + 40;
  let y = 0;
  for (const group of groups) {
    // Within a visual layer, place prerequisites before their dependents.
    // Cyclic or independent components remain together without adding edges.
    const members = new Set(group.ids);
    const incoming = new Map(group.ids.map(id => [id, 0]));
    const outgoing = new Map(group.ids.map(id => [id, [] as string[]]));
    for (const [, source, target] of links) {
      if (!members.has(source) || !members.has(target) || source === target) continue;
      incoming.set(target, incoming.get(target)! + 1);
      outgoing.get(source)!.push(target);
    }
    const queue = group.ids.filter(id => incoming.get(id) === 0);
    const depth = new Map<string, number>(queue.map(id => [id, 0]));
    for (let index = 0; index < queue.length; index++) {
      const source = queue[index];
      for (const target of outgoing.get(source)!) {
        depth.set(target, Math.max(depth.get(target) ?? 0, (depth.get(source) ?? 0) + 1));
        incoming.set(target, incoming.get(target)! - 1);
        if (incoming.get(target) === 0) queue.push(target);
      }
    }
    const levels = new Map<number, string[]>();
    for (const id of group.ids) {
      const level = incoming.get(id) === 0 ? depth.get(id) ?? 0 : 0;
      if (!levels.has(level)) levels.set(level, []);
      levels.get(level)!.push(id);
    }
    const rows = [...levels.entries()].sort(([a], [b]) => a - b)
      .flatMap(([, ids]) => Array.from({length: Math.ceil(ids.length / mainColumns)},
        (_, index) => ids.slice(index * mainColumns, (index + 1) * mainColumns)));
    const rowHeights = rows.map(ids => Math.max(1, ids.flatMap(id => sidecars.get(id) ?? []).length)
      * (CARD_HEIGHT + verticalGap) - verticalGap);
    const height = 48 + rowHeights.reduce((sum, h) => sum + h, 0) + (rows.length - 1) * verticalGap + 20;
    bands.push({ key: group.key, label: group.label, x: 0, y, width, height });
    let rowY = y + 48;
    rows.forEach((ids, row) => {
      const rowWidth = ids.length * CARD_WIDTH + (ids.length - 1) * horizontalGap;
      const left = attached.size ? 20 : (width - rowWidth) / 2;
      ids.forEach((id, col) => positions.set(id, {
        x: left + col * (CARD_WIDTH + horizontalGap),
        y: rowY,
      }));
      const beside = ids.flatMap(id => sidecars.get(id) ?? []);
      beside.forEach((id, index) => positions.set(id, {
        x: width - CARD_WIDTH - 20,
        y: rowY + index * (CARD_HEIGHT + verticalGap),
      }));
      rowY += rowHeights[row] + verticalGap;
    });
    y += height + 44;
  }
  return { positions, bands };
}
