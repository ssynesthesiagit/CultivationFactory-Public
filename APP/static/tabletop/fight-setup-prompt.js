// Show the native setup transaction before ordinary turn controls.
export function renderFightSetup(bar, owners, menu, actorById, useGroup, busy, pendingAction) {
  const group = menu?.actions?.find(row => row.source_definition_id === "system:combat.fight_setup");
  if (!owners?.length || !group) return false;
  const doc = bar.ownerDocument;
  const who = doc.createElement("div");
  who.className = "tt-ab-who";
  const title = doc.createElement("strong");
  title.textContent = "Finish fight setup";
  const detail = doc.createElement("span");
  detail.className = "tt-muted";
  detail.textContent = `Still to choose: ${owners.map(id => actorById(id)?.display_name || "a fighter").join(", ")}`;
  const button = doc.createElement("button");
  button.type = "button";
  button.className = "tt-tool tt-primary";
  button.textContent = "Choose fight setup";
  button.disabled = !!busy || Boolean(pendingAction);
  button.addEventListener("click", () => useGroup(group));
  who.append(title, detail);
  bar.replaceChildren(who, button);
  return true;
}
