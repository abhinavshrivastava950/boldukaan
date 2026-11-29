const cards = new Map();
const views = new Map();
const panels = new Map();

export function registerCard(type, render) {
  cards.set(type, render);
}

export function registerView(view) {
  views.set(view.id, view);
}

export function registerPanel(panel) {
  panels.set(panel.id, panel);
}

export function renderCard(card, ctx) {
  return cards.get(card?.type)?.(card, ctx) ?? null;
}

function byOrder(a, b) {
  return (a.order ?? 100) - (b.order ?? 100);
}

export function listViews(defaults) {
  // A registered view replaces its fallback and may inherit its navigation metadata.
  const ordered = new Map(defaults.map((view) => [view.id, view]));
  for (const [id, view] of views) ordered.set(id, { ...ordered.get(id), ...view });
  return [...ordered.values()].sort(byOrder);
}

export function listPanels(slot) {
  return [...panels.values()].filter((panel) => panel.slot === slot).sort(byOrder);
}
