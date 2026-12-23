// Both clients keep read-only inspections only within this exact authority
// boundary. Pending questions, terminal fights and automatic turns invalidate it.
export function menuInspectionKey(state) {
  const menu = state?.menu;
  if (!menu?.manual || state.pending_action || state.presentation?.terminal) return null;
  return JSON.stringify([state.presentation?.match_id, menu.decision_id, menu.state_version,
    menu.actor_id, menu.control_mode, menu.turn_mode]);
}

// The options of an ability that was opened survive an unchanged poll.
export function retainMenuInspection(previous, next) {
  const key = menuInspectionKey(next);
  if (!key || key !== menuInspectionKey(previous)) return;
  for (const row of next.menu.actions || []) {
    const expanded = previous.menu.actions?.find(old => old.source_definition_id === row.source_definition_id && old.expanded_from_lazy);
    if (row.lazy && expanded) Object.assign(row, expanded);
  }
}

export async function expandSource(menu, group, load, current) {
  const query = new URLSearchParams({source: group.source_definition_id,
    decision_id: menu.decision_id, state_version: menu.state_version});
  const result = await load(`/action-options?${query}`);
  if (!current()) return null;
  const expanded = result.actions.find(g => g.source_definition_id === group.source_definition_id);
  Object.assign(group, expanded || {options: []}, {lazy: false, expanded_from_lazy: true});
  return group;
}
