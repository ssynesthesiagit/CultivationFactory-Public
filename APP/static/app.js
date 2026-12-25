let token = null;
let selectedProject = null;
let lastPackValidation = null;
const pretty = value => JSON.stringify(value, null, 2);

function clearNode(node) {
  node.replaceChildren();
}

function appendTextCell(row, value, useCode = false) {
  const cell = document.createElement("td");
  const target = useCode ? document.createElement("code") : cell;
  target.textContent = value === null || value === undefined ? "" : String(value);
  if (useCode) cell.appendChild(target);
  row.appendChild(cell);
}

async function api(path, options = {}, tokenRefreshed = false) {
  const headers = {...(options.headers || {})};
  const bodyIsBinary = options.body instanceof Blob || options.body instanceof ArrayBuffer;
  if (options.body !== undefined && !bodyIsBinary && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  if (options.method && options.method !== "GET") headers["X-Foundry-Token"] = token;
  const response = await fetch(path, {...options, headers});
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : {}; }
  catch (_error) { data = {error: {message: text || `Local service returned HTTP ${response.status}.`}}; }
  if (response.status === 403 && data?.error?.code === "CSRF_TOKEN_REQUIRED" && !tokenRefreshed) {
    // The local service was restarted after this page loaded, so its session
    // token changed.  Fetch the current token once and repeat the request
    // instead of stranding the page behind "a valid local session token is
    // required for mutations" until a manual reload.
    token = (await api("/api/session")).token;
    return api(path, options, true);
  }
  if (!response.ok) throw new Error(pretty(data));
  return data;
}

function closeAdvancedProductMenu() {
  const menu = document.getElementById("advancedProductMenu");
  if (menu) menu.open = false;
}

function showScreen(name) {
  document.querySelectorAll(".screen").forEach(x => x.classList.toggle("active", x.id === `screen-${name}`));
  document.querySelectorAll("button[data-screen]").forEach(x => x.classList.toggle("active", x.dataset.screen === name));
  // On a phone the menu is a strip that scrolls sideways.
  document.querySelector?.(".product-nav button.active")?.scrollIntoView?.({block: "nearest", inline: "center"});
}

document.querySelectorAll("button[data-screen]").forEach(btn => btn.addEventListener("click", async () => {
  if (btn.closest("#advancedProductMenu")) closeAdvancedProductMenu();
  showScreen(btn.dataset.screen);
  if (btn.dataset.screen === "projects") await renderCharacterLibrary().catch(() => {});
  if (btn.dataset.screen === "catalog") await loadCatalog().catch(() => {});
  if (btn.dataset.screen === "items") await loadItemsScreen().catch(error => itemsStatus(plainAPIError(error, "Items could not load."), true));
}));

// Items (owner 2026-09-24): make treasures and give them to characters.
let itemsCatalog = null;
const itemsDraft = {kind: "weapon", chassis_id: "", grade: "", material_id: "", chosen: [], item_name: "", name: "", source: "catalog", custom_id: ""};
let itemsChoices = null;
let itemsCustom = null;  // the owner's custom item library (Your items)

function itemsStatus(text, isError = false) {
  const node = document.getElementById("itemsStatus");
  if (!node) return;
  node.textContent = text;
  node.classList.toggle("error", Boolean(isError));
}

function itemsEl(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  for (const child of children) if (child) node.append(child);
  return node;
}

function itemsSelect(label, options, value, onChange, {blank = null} = {}) {
  const select = itemsEl("select");
  if (blank !== null) select.append(new Option(blank, ""));
  for (const [optionValue, text] of options) select.append(new Option(text, optionValue));
  select.value = value || "";
  select.addEventListener("change", () => onChange(select.value));
  return itemsEl("label", {}, [document.createTextNode(label), select]);
}

function itemsSpec() {
  const draft = itemsDraft;
  if (draft.kind === "weapon") return {kind: "weapon", chassis_id: draft.chassis_id, grade: draft.grade, material_id: draft.material_id, enchantment_ids: draft.chosen, name: draft.name || null};
  if (draft.kind === "armour") return {kind: "armour", chassis_id: draft.chassis_id, grade: draft.grade, material_id: draft.material_id, enhancement_ids: draft.chosen, name: draft.name || null};
  if (draft.source === "custom") return {kind: draft.kind, custom_id: draft.custom_id};
  return {kind: draft.kind, item_name: draft.item_name};
}

async function itemsRefreshChoices() {
  const draft = itemsDraft;
  if (!["weapon", "armour"].includes(draft.kind) || !draft.chassis_id || !draft.grade) { itemsChoices = null; return; }
  itemsChoices = await api("/api/items/choices", {method: "POST", body: JSON.stringify({kind: draft.kind, chassis_id: draft.chassis_id, grade: draft.grade, material_id: draft.material_id || null, chosen_ids: draft.chosen})});
  draft.material_id = itemsChoices.material_id || "";
}

async function itemsRenderForm() {
  const host = document.getElementById("itemsForm");
  const draft = itemsDraft;
  const kindRules = draft.kind === "weapon" ? itemsCatalog.weapon : draft.kind === "armour" ? itemsCatalog.armour : null;
  clearNode(host);
  if (kindRules) {
    if (!draft.chassis_id || !kindRules.chassis.some(row => row.item_id === draft.chassis_id)) draft.chassis_id = kindRules.chassis[0].item_id;
    if (!draft.grade) draft.grade = kindRules.grades[0].grade;
    await itemsRefreshChoices();
    const extras = draft.kind === "weapon" ? row => row.damage : row => row.armor_class;
    host.append(itemsSelect(draft.kind === "weapon" ? "Weapon" : "Armour",
      kindRules.chassis.map(row => [row.item_id, `${row.name} — ${extras(row)}`]), draft.chassis_id,
      async value => { draft.chassis_id = value; draft.chosen = []; await itemsRenderForm(); }));
    host.append(itemsSelect("Grade (+N)",
      kindRules.grades.map(row => [row.grade, `+${row.refinement_bonus} ${row.grade} — ${row.enchantment_capacity} ${draft.kind === "weapon" ? "enchantment" : "enhancement"} slot${row.enchantment_capacity === 1 ? "" : "s"}`]),
      draft.grade, async value => { draft.grade = value; draft.chosen = []; await itemsRenderForm(); }));
    host.append(itemsSelect("Material", (itemsChoices?.materials || []).map(row => [row.material_id, `${row.name}${row.property_name ? ` — ${row.property_name}` : ""}`]),
      draft.material_id, async value => { draft.material_id = value; draft.chosen = []; await itemsRenderForm(); }));
    const all = draft.kind === "weapon" ? kindRules.enchantments : kindRules.enhancements;
    const idKey = draft.kind === "weapon" ? "enchantment_id" : "enhancement_id";
    const byId = new Map(all.map(row => [row[idKey], row]));
    const chips = itemsEl("div", {className: "items-chips"});
    for (const id of draft.chosen) {
      const remove = itemsEl("button", {type: "button", textContent: "×", title: "Remove"});
      remove.addEventListener("click", async () => { draft.chosen = draft.chosen.filter(value => value !== id); await itemsRenderForm(); });
      chips.append(itemsEl("span", {className: "items-chip"}, [document.createTextNode(byId.get(id)?.name || id), remove]));
    }
    const legal = (draft.kind === "weapon" ? itemsChoices?.enchantments : itemsChoices?.enhancements) || [];
    const noun = draft.kind === "weapon" ? "enchantment" : "enhancement";
    host.append(itemsEl("label", {}, [document.createTextNode(`${noun[0].toUpperCase()}${noun.slice(1)}s`), chips]));
    if (legal.length) {
      host.append(itemsSelect(`Add an ${noun}`, legal.map(row => [row[idKey], `${row.name} (${row.family}${row.equivalent_bonus > 1 ? `, uses ${row.equivalent_bonus} slots` : ""})`]), "",
        async value => { if (value) { draft.chosen = [...draft.chosen, value]; await itemsRenderForm(); } }, {blank: `— choose an ${noun} —`}));
    } else {
      host.append(itemsEl("p", {className: "field-help", textContent: draft.chosen.length ? `No slots left at this grade.` : `No ${noun}s suit this item at this grade.`}));
    }
    const name = itemsEl("input", {value: draft.name, placeholder: "Leave blank for an automatic name"});
    name.addEventListener("change", async () => { draft.name = name.value.trim(); await itemsRenderPreview(); });
    host.append(itemsEl("label", {}, [document.createTextNode("Name (optional)"), name]));
  } else {
    // Wondrous items and consumables: the Tianxia catalog, your own library, or a new custom item.
    const sources = itemsEl("div", {className: "items-source", role: "radiogroup"});
    for (const [value, label] of [["catalog", "Tianxia catalog"], ["custom", "Your items"], ["new", "New custom item"]]) {
      const radio = itemsEl("input", {type: "radio", name: "itemsSource", value, checked: draft.source === value});
      radio.addEventListener("change", async () => { draft.source = value; await itemsRenderForm(); });
      sources.append(itemsEl("label", {}, [radio, document.createTextNode(label)]));
    }
    host.append(sources);
    if (draft.source === "custom") {
      const mine = (itemsCustom || []).filter(row => row.kind === draft.kind);
      if (!mine.length) {
        host.append(itemsEl("p", {className: "field-help", textContent: "No custom items of this kind yet. Make one with New custom item, or import some below."}));
      } else {
        if (!mine.some(row => row.custom_id === draft.custom_id)) draft.custom_id = mine[0].custom_id;
        host.append(itemsSelect("Your items", mine.map(row => [row.custom_id, `${row.name} — ${row.grade}${row.source === "import" ? " (imported)" : ""}`]), draft.custom_id,
          async value => { draft.custom_id = value; await itemsRenderPreview(); }));
        const remove = itemsEl("button", {type: "button", textContent: "Delete from your items"});
        remove.addEventListener("click", async () => {
          ({items: itemsCustom} = await api(`/api/items/custom/${encodeURIComponent(draft.custom_id)}`, {method: "DELETE"}));
          draft.custom_id = ""; await itemsRenderForm(); itemsRenderBrowse();
        });
        host.append(itemsEl("div", {className: "button-row"}, [remove]));
      }
      await itemsRenderPreview();
      return;
    }
    if (draft.source === "new") {
      const fields = {};
      const field = (key, label, props = {}) => {
        const input = itemsEl(props.multiline ? "textarea" : "input", {placeholder: props.placeholder || "", rows: props.multiline ? 6 : undefined});
        if (props.value !== undefined) input.value = props.value;
        fields[key] = input;
        host.append(itemsEl("label", {}, [document.createTextNode(label), input]));
      };
      field("name", "Name", {placeholder: "Cloud-Step Anklet"});
      field("item_type", "Type", {placeholder: draft.kind === "wondrous" ? "Ring, Amulet, Talisman, Robe…" : "Pill, Elixir, Incense…"});
      const grade = itemsEl("select");
      for (const value of ["Mortal", "Spiritual", "Saint", "Sovereign", "Imperial"]) grade.append(new Option(value, value));
      grade.value = "Spiritual";
      host.append(itemsEl("label", {}, [document.createTextNode("Grade"), grade]));
      field("attunement_slots", "Attunement slots (0-3)", {value: draft.kind === "wondrous" ? "1" : "0"});
      field("activation", "Activation", {placeholder: "Action, Bonus Action, Reaction, Passive…"});
      field("family", "Theme (optional)", {placeholder: "Movement, Healing, Spatial Storage…"});
      field("text", "Rules text", {multiline: true, placeholder: "Exact rules: numbers, uses per rest, ranges, durations."});
      const save = itemsEl("button", {type: "button", className: "primary-action", textContent: "Save to your items"});
      save.addEventListener("click", async () => {
        try {
          const entry = {kind: draft.kind, grade: grade.value, aspect_influences: []};
          for (const [key, input] of Object.entries(fields)) entry[key] = key === "attunement_slots" ? Number(input.value || 0) : input.value;
          const result = await api("/api/items/custom", {method: "POST", body: JSON.stringify({items: [entry], source: "owner"})});
          itemsCustom = result.items;
          draft.source = "custom"; draft.custom_id = result.added[0].custom_id;
          itemsStatus(`Saved ${result.added[0].name} to your items. Choose a character and press Give item.`);
          await itemsRenderForm(); itemsRenderBrowse();
        } catch (error) {
          itemsStatus(plainAPIError(error, "The custom item could not be saved."), true);
        }
      });
      host.append(itemsEl("div", {className: "button-row"}, [save]));
      clearNode(document.getElementById("itemsPreview"));
      return;
    }
    const rows = draft.kind === "wondrous" ? itemsCatalog.wondrous : itemsCatalog.consumables;
    if (!draft.item_name || !rows.some(row => row.name === draft.item_name)) draft.item_name = rows[0]?.name || "";
    const search = itemsEl("input", {type: "search", placeholder: "Filter by name or family"});
    const holder = itemsEl("div");
    const renderSelect = () => {
      clearNode(holder);
      const term = search.value.trim().toLowerCase();
      const shown = rows.filter(row => !term || `${row.name} ${row.family} ${row.item_type || ""}`.toLowerCase().includes(term));
      holder.append(itemsSelect(draft.kind === "wondrous" ? "Wondrous item" : "Consumable",
        shown.map(row => [row.name, `${row.name} — ${row.grade}${row.family ? `, ${row.family}` : ""}`]), draft.item_name,
        async value => { draft.item_name = value; await itemsRenderPreview(); }));
    };
    search.addEventListener("input", renderSelect);
    host.append(itemsEl("label", {}, [document.createTextNode("Search"), search]), holder);
    renderSelect();
  }
  await itemsRenderPreview();
}

function itemsDescribe(item) {
  const record = item.record || {};
  const lines = [];
  if (item.kind === "weapon") {
    const chassis = record.chassis || {};
    lines.push(`${chassis.name || ""} · ${chassis.damage || ""} · +${record.refinement_bonus} to hit and damage${chassis.properties ? ` · ${chassis.properties}` : ""}`);
  } else if (item.kind === "armour") {
    const chassis = record.chassis || {};
    lines.push(`${chassis.name || ""} · AC ${chassis.armor_class || ""} +${record.refinement_bonus} · ${chassis.armor_category || ""}`);
  } else {
    lines.push([record.item_type, record.family, record.grade, record.activation].filter(Boolean).join(" · "));
  }
  if (record.material?.name) lines.push(`Material: ${record.material.name}${record.material.property_name ? ` (${record.material.property_name})` : ""}`);
  for (const row of record.enchantments || record.enhancements || []) lines.push(`${row.name}: ${String(row.text || "").replace(/\s+/g, " ").slice(0, 400)}`);
  if (!["weapon", "armour"].includes(item.kind) && record.text) lines.push(String(record.text).replace(/\*\*/g, "").slice(0, 600));
  return lines.filter(Boolean).join("\n");
}

async function itemsRenderPreview() {
  const host = document.getElementById("itemsPreview");
  clearNode(host);
  try {
    const item = await api("/api/items/preview", {method: "POST", body: JSON.stringify(itemsSpec())});
    host.append(itemsEl("strong", {textContent: item.name}), itemsEl("span", {textContent: itemsDescribe(item)}));
  } catch (error) {
    host.append(itemsEl("span", {className: "error", textContent: plainAPIError(error, "This item cannot be made as chosen.")}));
  }
}

async function itemsRenderOwned() {
  const host = document.getElementById("itemsOwnedList");
  const select = document.getElementById("itemsCharacter");
  clearNode(host);
  if (!select.value) { host.append(itemsEl("p", {textContent: "Choose a character."})); return; }
  const {items = []} = await api(`/api/items/owned/${encodeURIComponent(select.value)}`);
  document.getElementById("itemsOwnedHeading").textContent = `Given to ${select.selectedOptions[0]?.textContent || "this character"}`;
  if (!items.length) host.append(itemsEl("p", {textContent: "Nothing given yet."}));
  for (const item of items) {
    const card = itemsEl("article", {className: "items-owned-card"});
    card.append(itemsEl("strong", {textContent: `${item.name}${item.kind === "armour" ? (item.equipped ? " (worn)" : " (not worn)") : ""}`}),
      itemsEl("span", {className: "field-help", textContent: itemsDescribe(item)}));
    const actions = itemsEl("div", {className: "button-row"});
    if (item.kind === "armour" && !item.equipped) {
      const wear = itemsEl("button", {type: "button", textContent: "Wear this armour"});
      wear.addEventListener("click", async () => { await api(`/api/items/owned/${encodeURIComponent(select.value)}/${encodeURIComponent(item.item_uid)}/equip`, {method: "POST", body: "{}"}); await itemsRenderOwned(); });
      actions.append(wear);
    }
    const remove = itemsEl("button", {type: "button", textContent: "Remove"});
    remove.addEventListener("click", async () => { await api(`/api/items/owned/${encodeURIComponent(select.value)}/${encodeURIComponent(item.item_uid)}`, {method: "DELETE"}); await itemsRenderOwned(); });
    actions.append(remove);
    card.append(actions);
    host.append(card);
  }
}

function itemsRenderBrowse() {
  const host = document.getElementById("itemsBrowseList");
  const term = document.getElementById("itemsBrowseSearch").value.trim().toLowerCase();
  clearNode(host);
  const groups = [
    ["Weapons", itemsCatalog.weapon.chassis, row => `${row.damage} · ${row.properties || ""} · ${row.weapon_family || ""}`],
    ["Weapon enchantments", itemsCatalog.weapon.enchantments, row => `${row.family} · from ${row.minimum_grade} · ${row.equivalent_bonus} slot(s)\n${row.text}`],
    ["Weapon materials", itemsCatalog.weapon.materials, row => `${row.grade} (up to ${row.normal_ceiling}) · ${row.property_name || ""}\n${row.property_text || ""}`],
    ["Armour", itemsCatalog.armour.chassis, row => `AC ${row.armor_class} · ${row.armor_category} · Stealth ${row.stealth}`],
    ["Armour enhancements", itemsCatalog.armour.enhancements, row => `${row.family} · ${row.compatibility_text || ""} · from ${row.minimum_grade}\n${row.text}`],
    ["Armour materials", itemsCatalog.armour.materials, row => `${row.grade} (up to ${row.normal_ceiling}) · ${row.property_name || ""}\n${row.property_text || ""}`],
    ["Wondrous items", itemsCatalog.wondrous, row => `${row.item_type || ""} · ${row.family} · ${row.grade} · ${row.attunement_slots || 0} attunement\n${row.text}`],
    ["Consumables", itemsCatalog.consumables, row => `${row.family} · ${row.grade} · ${row.activation || ""} · ${row.batch_quantity || ""} ${row.batch_unit || ""}\n${row.text || ""}`],
    ["Your items", itemsCustom || [], row => `${row.kind} · ${row.item_type || ""} · ${row.grade} · ${row.attunement_slots} attunement · ${row.activation || ""}${row.source === "import" ? " · imported" : ""}\n${row.text}`],
  ];
  let shown = 0;
  for (const [title, rows, describe] of groups) {
    const matches = rows.filter(row => !term || `${row.name} ${describe(row)}`.toLowerCase().includes(term));
    if (!matches.length) continue;
    host.append(itemsEl("h4", {textContent: `${title} (${matches.length})`}));
    for (const row of matches.slice(0, term ? 200 : 60)) {
      const text = String(describe(row)).replace(/\*\*/g, "");
      host.append(itemsEl("details", {}, [itemsEl("summary", {textContent: row.name}), itemsEl("p", {textContent: text})]));
      shown += 1;
    }
  }
  if (!shown) host.append(itemsEl("p", {textContent: "Nothing matches."}));
}

async function loadItemsScreen() {
  if (!itemsCatalog) itemsCatalog = await api("/api/items/catalog");
  const custom = await api("/api/items/custom");
  itemsCustom = custom.items;
  itemsInstructions = `${custom.instructions}\n\nExample:\n${JSON.stringify(custom.example, null, 1)}`;
  const select = document.getElementById("itemsCharacter");
  const previous = select.value;
  const {finished = [], building = []} = await api("/api/items/characters");
  clearNode(select);
  const done = itemsEl("optgroup", {label: "Finished characters"});
  for (const row of finished) done.append(new Option(`${row.display_name}${row.cultivation_level ? ` (CL ${row.cultivation_level})` : ""}`, row.project_id));
  const inProgress = itemsEl("optgroup", {label: "Being built"});
  for (const row of building) inProgress.append(new Option(`${row.display_name} · ${String(row.created_at || "").slice(0, 10)}`, row.project_id));
  select.append(done, inProgress);
  if (previous && [...select.options].some(option => option.value === previous)) select.value = previous;
  await itemsRenderForm();
  await itemsRenderOwned();
  itemsRenderBrowse();
}

document.querySelectorAll('input[name="itemsKind"]').forEach(input => input.addEventListener("change", async () => {
  itemsDraft.kind = input.value; itemsDraft.chosen = []; itemsDraft.chassis_id = ""; itemsDraft.grade = ""; itemsDraft.material_id = ""; itemsDraft.name = ""; itemsDraft.source = "catalog";
  await itemsRenderForm().catch(error => itemsStatus(plainAPIError(error, "The item form could not load."), true));
}));
document.getElementById("itemsCharacter")?.addEventListener("change", () => itemsRenderOwned().catch(error => itemsStatus(plainAPIError(error, "Given items could not load."), true)));
document.getElementById("itemsBrowseSearch")?.addEventListener("input", () => itemsRenderBrowse());
let itemsInstructions = "";
function itemsImportStatus(text, isError = false) {
  const node = document.getElementById("itemsImportStatus");
  node.textContent = text; node.classList.toggle("error", Boolean(isError));
}
document.getElementById("itemsCopyInstructions")?.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(itemsInstructions); itemsImportStatus("AI instructions copied. Paste them into the AI's chat, then paste its JSON reply above."); }
  catch (error) { document.getElementById("itemsImportText").value = itemsInstructions; itemsImportStatus("The clipboard is blocked here, so the instructions are in the box instead; copy them from there."); }
});
document.getElementById("itemsImport")?.addEventListener("click", async () => {
  const raw = document.getElementById("itemsImportText").value.trim();
  let payload;
  try {
    const fenced = raw.match(/```(?:json)?\s*([\s\S]*?)```/);  // AI replies often wrap JSON in a code fence
    payload = JSON.parse(fenced ? fenced[1] : raw);
  } catch (error) { itemsImportStatus("That is not valid JSON. Paste the AI's JSON reply (a code block is fine).", true); return; }
  const items = Array.isArray(payload) ? payload : Array.isArray(payload?.items) ? payload.items : payload && typeof payload === "object" ? [payload] : [];
  if (!items.length) { itemsImportStatus("No items found in that JSON.", true); return; }
  try {
    const result = await api("/api/items/custom", {method: "POST", body: JSON.stringify({items, source: "import"})});
    itemsCustom = result.items;
    itemsImportStatus(`Imported ${result.added.length} item${result.added.length === 1 ? "" : "s"}: ${result.added.map(row => row.name).join(", ")}. Find them under Your items.`);
    document.getElementById("itemsImportText").value = "";
    itemsRenderBrowse();
    if (["wondrous", "consumable"].includes(itemsDraft.kind) && itemsDraft.source === "custom") await itemsRenderForm();
  } catch (error) {
    itemsImportStatus(plainAPIError(error, "The items could not be imported."), true);
  }
});
document.getElementById("itemsGive")?.addEventListener("click", async () => {
  const select = document.getElementById("itemsCharacter");
  if (!select.value) { itemsStatus("Choose a character first.", true); return; }
  try {
    const result = await api(`/api/items/owned/${encodeURIComponent(select.value)}`, {method: "POST", body: JSON.stringify(itemsSpec())});
    itemsStatus(`Gave ${result.item.name} to ${select.selectedOptions[0]?.textContent || "the character"}.`);
    await itemsRenderOwned();
  } catch (error) {
    itemsStatus(plainAPIError(error, "The item could not be given."), true);
  }
});

function parseAPIError(error) {
  const raw = error?.message || String(error || "");
  try {
    const parsed = JSON.parse(raw);
    const detail = parsed?.error || parsed;
    return {raw: parsed, code: detail?.code || "LOCAL_ERROR", message: detail?.message || raw, details: detail?.details ?? null};
  } catch (_ignored) {
    return {raw, code: "LOCAL_ERROR", message: raw, details: null};
  }
}

function plainAPIError(error, fallback) {
  return parseAPIError(error).message || fallback;
}

function setScreenState(elementId, state, message, retry = null, error = null) {
  const host = document.getElementById(elementId);
  if (!host) return;
  clearNode(host);
  host.dataset.state = state;
  const text = document.createElement("span");
  text.textContent = message;
  host.appendChild(text);
  if (retry) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Retry";
    button.addEventListener("click", retry);
    host.appendChild(button);
  }
  if (error) {
    const details = document.createElement("details");
    const summary = document.createElement("summary"); summary.textContent = "Advanced details";
    const pre = document.createElement("pre"); pre.textContent = error.message || String(error);
    details.append(summary, pre); host.appendChild(details);
  }
}

function recoveryActionButton(label, handler, primary = false) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  if (primary) button.className = "primary-action";
  button.addEventListener("click", event => { event.stopPropagation(); void handler(); });
  return button;
}
async function loadStatus() {
  setScreenState("statusScreenState", "loading", "Loading application health and data locations…");
  try {
    const data = await api("/api/system/status");
    const entries = [
      ["Application / process health", data.health],
      ["Build and version", data.build || data.packaging],
      ["Writable data root", {data_root: data.readiness?.data_root, directories: data.directories}],
      ["Project store / database", data.project_store || data.readiness?.project_store],
      ["Rules source", data.producer_corpus || data.readiness?.producer_corpus],
      ["Core catalog", data.catalog],
      ["Rules catalogue", data.canonical_catalog_authority || data.readiness?.canonical_catalog_authority],
      ["Native Windows acceptance", data.native_windows || {status: "NATIVE_WINDOWS_OWNER_ACCEPTANCE_DEFERRED"}],
      ["Optional AI provider", data.ai_provider]
    ];
    const cards = document.getElementById("statusCards"); clearNode(cards);
    for (const [title, value] of entries) {
      const article = document.createElement("article"); article.className = "card";
      const heading = document.createElement("h3"); heading.textContent = title;
      const pre = document.createElement("pre"); pre.textContent = pretty(value);
      article.append(heading, pre); cards.appendChild(article);
    }
    document.getElementById("recentErrors").textContent = data.recent_errors?.length ? pretty(data.recent_errors) : "None";
    setScreenState("statusScreenState", "loaded", "Advanced status loaded.");
    return data;
  } catch (error) {
    setScreenState("statusScreenState", "error", "Advanced Status could not be loaded. Other tabs remain available.", loadStatus, error);
    throw error;
  }
}

function catalogRulesText(record) {
  const candidates = [
    record?.full_exact_source_text,
    record?.player_rules_text,
    record?.description,
    record?.short_description,
    record?.text,
  ];
  return candidates.find(value => typeof value === "string" && value.trim())?.trim() || "";
}

// The rules text marks **bold** and *italic* words.
function appendRulesInline(host, text) {
  for (const part of text.split(/(\*\*(?:[^*]|\*[^*]+\*)+\*\*|\*[^*\s][^*]*\*)/)) {
    const mark = part.match(/^(\*\*?)(.+?)\1$/);
    if (!mark) { host.append(part); continue; }
    const node = document.createElement(mark[1] === "**" ? "strong" : "em"); appendRulesInline(node, mark[2]); host.appendChild(node);
  }
}

function renderCatalogRulesText(text) {
  const host = document.createElement("div"); host.className = "catalog-readable-rules";
  let list = null, table = null;
  for (const sourceLine of text.split(/\r?\n/)) {
    const line = sourceLine.replace(/<br\s*\/?>/gi, " ").replace(/<[^>]+>/g, "").replace(/&nbsp;/gi, " ").trim();
    if (!line || /^-{3,}$/.test(line)) { list = null; table = null; continue; }
    if (line.startsWith("|")) {
      const cells = line.replace(/^\||\|$/g, "").split("|").map(cell => cell.trim());
      if (cells.every(cell => /^:?-+:?$/.test(cell))) continue;
      list = null;
      if (!table) { table = document.createElement("table"); host.appendChild(table); }
      const row = table.insertRow(); cells.forEach(cell => appendRulesInline(row.insertCell(), cell)); continue;
    }
    table = null;
    const headingMatch = line.match(/^(#{1,6})\s+(.+)$/);
    if (headingMatch) {
      list = null;
      const heading = document.createElement(headingMatch[1].length <= 2 ? "h4" : "h5");
      appendRulesInline(heading, headingMatch[2]); host.appendChild(heading); continue;
    }
    const bulletMatch = line.match(/^[-*]\s+(.+)$/);
    if (bulletMatch) {
      if (!list) { list = document.createElement("ul"); host.appendChild(list); }
      const item = document.createElement("li"); appendRulesInline(item, bulletMatch[1]); list.appendChild(item); continue;
    }
    list = null;
    const paragraph = document.createElement(/^[“\"]/.test(line) ? "blockquote" : "p");
    appendRulesInline(paragraph, line); host.appendChild(paragraph);
  }
  return host;
}

function renderCatalogDetail(row, record) {
  const host = document.getElementById("catalogDetail");
  const raw = document.getElementById("catalogRawDetail");
  const developer = document.getElementById("catalogDeveloperDetail");
  clearNode(host);
  const heading = document.createElement("h3");
  heading.id = "catalogDetailHeading";
  heading.textContent = record?.display_name || row.display_name || friendlyLabel(row.record_id);
  const meta = document.createElement("div"); meta.className = "catalog-detail-meta";
  for (const value of [row.content_type, row.authority !== "canonical" ? row.authority : null].filter(Boolean)) {
    const badge = document.createElement("span"); badge.textContent = friendlyLabel(value); meta.appendChild(badge);
  }
  host.append(heading, meta);
  const shortDescription = [record?.short_description, record?.prerequisite_summary]
    .find(value => typeof value === "string" && value.trim());
  if (shortDescription) {
    const intro = document.createElement("p"); intro.className = "catalog-detail-intro"; intro.textContent = shortDescription.trim(); host.appendChild(intro);
  }
  const rulesText = catalogRulesText(record);
  if (rulesText) {
    host.appendChild(renderCatalogRulesText(rulesText));
  } else {
    const empty = document.createElement("p"); empty.className = "muted"; empty.textContent = "This rule does not include a readable description yet."; host.appendChild(empty);
  }
  raw.textContent = pretty({record_id: row.record_id, content_type: row.content_type, authority: row.authority, record});
  developer.open = false;
}

async function loadCatalog(event) {
  if (event) event.preventDefault();
  setScreenState("catalogScreenState", "loading", "Loading rules…");
  try {
    const params = new URLSearchParams();
    const q = document.getElementById("catalogQuery").value.trim();
    const type = document.getElementById("catalogType").value.trim();
    const authority = document.getElementById("catalogAuthority").value;
    if (q) params.set("q", q); if (type) params.set("content_type", type); if (authority) params.set("authority", authority);
    if (document.getElementById("includeTest").checked) params.set("include_test", "true");
    const data = await api(`/api/catalog/records?${params}`);
    const records = data.records || [];
    const body = document.getElementById("catalogRows"); clearNode(body);
    const summary = document.getElementById("catalogResultSummary");
    summary.textContent = `${records.length} ${records.length === 1 ? "rule" : "rules"}`;
    for (const row of records) {
      const item = document.createElement("article"); item.setAttribute("role", "listitem");
      const button = document.createElement("button"); button.type = "button"; button.className = "catalog-result-card";
      const name = document.createElement("strong"); name.textContent = row.display_name || friendlyLabel(row.record_id);
      const type = document.createElement("span"); type.textContent = friendlyLabel(row.content_type || "rule");
      button.append(name, type);
      button.onclick = async () => {
        body.querySelectorAll(".catalog-result-card").forEach(candidate => candidate.classList.toggle("is-selected", candidate === button));
        const detail = document.getElementById("catalogDetail"); clearNode(detail);
        const loading = document.createElement("p"); loading.textContent = `Opening ${name.textContent}…`; detail.appendChild(loading);
        try { renderCatalogDetail(row, await api(`/api/catalog/records/${encodeURIComponent(row.record_id)}?all_versions=true`)); }
        catch (error) {
          clearNode(detail);
          const failure = document.createElement("p"); failure.className = "friendly-error"; failure.textContent = plainAPIError(error, "That rule could not be opened."); detail.appendChild(failure);
        }
      };
      item.appendChild(button); body.appendChild(item);
    }
    if (!records.length) setScreenState("catalogScreenState", "empty", q || type || authority ? "No rules match this search." : "No rules are available yet. Try Refresh after setup finishes.", loadCatalog);
    else setScreenState("catalogScreenState", "loaded", `${records.length} rules loaded.`);
    return data;
  } catch (error) {
    setScreenState("catalogScreenState", "error", "Browse Rules could not reach the local catalog. Character creation and Character Sheets remain available.", loadCatalog, error);
    throw error;
  }
}

async function loadPacks() {
  setScreenState("packsScreenState", "loading", "Loading required and optional content packs…");
  try {
    const rows = await api("/api/content-packs");
    const body = document.getElementById("packRows"); clearNode(body);
    for (const row of rows) {
      const tr = document.createElement("tr");
      appendTextCell(tr, row.pack_id, true); appendTextCell(tr, row.version); appendTextCell(tr, friendlyLabel(row.lifecycle_state)); appendTextCell(tr, row.authority === "canonical" ? "Main rules" : friendlyLabel(row.authority));
      appendTextCell(tr, row.trust_state === "trusted_core" ? "Built in" : friendlyLabel(row.trust_state || "none")); appendTextCell(tr, row.selectable === true ? "yes" : "no"); appendTextCell(tr, row.record_count);
      tr.onclick = async () => {
        try { document.getElementById("packResult").textContent = pretty(await api(`/api/content-packs/${encodeURIComponent(row.pack_id)}/${encodeURIComponent(row.version)}`)); }
        catch (error) { document.getElementById("packResult").textContent = plainAPIError(error, "That content pack could not be opened."); }
      };
      body.appendChild(tr);
    }
    const optional = rows.filter(row => row.authority !== "canonical");
    if (!optional.length) setScreenState("packsScreenState", "empty", rows.length ? "The required core content is installed. No additional content packs are installed." : "No content packs are registered yet. First-run initialization may still be completing.", loadPacks);
    else setScreenState("packsScreenState", "loaded", `${rows.length} content packs loaded.`);
    return rows;
  } catch (error) {
    setScreenState("packsScreenState", "error", "Manage Content could not load the local pack registry. Other tabs remain available.", loadPacks, error);
    throw error;
  }
}

async function packOperation(action) {
  const filename = document.getElementById("packFilename").value.trim();
  if (action === "install" && (
    !lastPackValidation
    || lastPackValidation.filename !== filename
    || lastPackValidation.result.trust_state !== "trusted_signed"
  )) {
    document.getElementById("packResult").textContent = "Check a signed pack first, then install it here. For a pack without a signature, use the trust option below.";
    return;
  }
  try {
    const result = await api(`/api/content-packs/${action}`, {method: "POST", body: JSON.stringify({package_name: filename})});
    if (action === "validate") {
      lastPackValidation = {filename, result};
      document.getElementById("installPack").disabled = !(result.valid && result.trust_state === "trusted_signed");
      document.getElementById("installTrustedPack").disabled = !(result.valid && result.package_identity && result.package_identity.archive_sha256);
    }
    document.getElementById("packResult").textContent = pretty(result); await loadPacks(); await loadCatalog();
  } catch (e) { document.getElementById("packResult").textContent = e.message; }
}

async function installExactTrustedPack() {
  const filename = document.getElementById("packFilename").value.trim();
  const actor = document.getElementById("packApprover").value.trim();
  if (!lastPackValidation || lastPackValidation.filename !== filename || !lastPackValidation.result.valid) {
    document.getElementById("packResult").textContent = "Check this file first, then trust it.";
    return;
  }
  if (!actor) {
    document.getElementById("packResult").textContent = "A named local approver is required.";
    return;
  }
  const digest = lastPackValidation.result.package_identity.archive_sha256;
  try {
    const challengeResult = await api("/api/content-packs/exact-trust-challenge", {
      method: "POST", body: JSON.stringify({package_name: filename})
    });
    const challenge = challengeResult.challenge;
    const result = await api("/api/content-packs/install", {
      method: "POST",
      body: JSON.stringify({
        package_name: filename,
        human_trust: {
          archive_sha256: digest,
          approved_by: actor,
          confirmation: `TRUST_LOCAL_CONTENT_PACK:${digest}`
        },
        challenge_id: challenge.challenge_id,
        nonce: challenge.nonce
      })
    });
    document.getElementById("packResult").textContent = pretty(result);
    lastPackValidation = null;
    document.getElementById("installTrustedPack").disabled = true;
    await loadPacks(); await loadCatalog();
  } catch (e) { document.getElementById("packResult").textContent = e.message; }
}

document.getElementById("catalogSearch").addEventListener("submit", loadCatalog);
document.getElementById("validatePack").onclick = () => packOperation("validate");
document.getElementById("installPack").onclick = () => packOperation("install");
document.getElementById("installTrustedPack").onclick = installExactTrustedPack;
document.getElementById("packFilename").addEventListener("input", () => {
  lastPackValidation = null;
  document.getElementById("installPack").disabled = true;
  document.getElementById("installTrustedPack").disabled = true;
});
document.getElementById("foundationHandoffAction").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    const result = await api("/api/foundation-packs/prepare", {
      method: "POST",
      body: JSON.stringify({
        package_name: document.getElementById("foundationHandoffFilename").value.trim(),
        output_name: document.getElementById("foundationPackOutput").value.trim(),
        authorize_stage_repairs: document.getElementById("authorizeFoundationRepairs").checked
      })
    });
    document.getElementById("packFilename").value = result.output_name;
    lastPackValidation = null;
    document.getElementById("installTrustedPack").disabled = true;
    document.getElementById("packResult").textContent = pretty(result);
  } catch (e) { document.getElementById("packResult").textContent = e.message; }
});
document.getElementById("refreshAll").onclick = async () => {
  closeAdvancedProductMenu();
  await Promise.allSettled([loadStatus(), loadCatalog(), loadPacks(), renderCharacterLibrary()]);
};

function friendlyLabel(value) {
  return String(value || "").replaceAll("_", " ").replace(/\b\w/g, letter => letter.toUpperCase());
}

function gmEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

let characterLibraryRequest = 0;

// A character's own sheet, the page the combat table opens (/tabletop/sheet).
function showCharacterSheet(host, projectId, name) {
  const address = `/tabletop/sheet?project=${encodeURIComponent(projectId)}`;
  const own = gmEl("a", "button-link", "Open in its own window");
  own.href = address;
  own.target = `tt-sheet-${projectId}`;
  const frame = gmEl("iframe", "character-sheet-frame");
  frame.title = `Character sheet of ${name}`;
  frame.loading = "lazy";
  frame.src = address;
  host.replaceChildren(own, frame);
}

function showUnfinishedCharacter(host, row) {
  const box = gmEl("section", "gm-attention");
  box.append(gmEl("h3", null, row.name), gmEl("p", null, "This character was never finished, so there is no sheet to show."));
  const anew = gmEl("a", "button-link", "Create a character");
  anew.href = "/create";
  box.append(anew);
  host.replaceChildren(box);
}

function openCharacterCard(character) {
  if (character.deletion_status) return;
  selectedProject = character.project_id;
  document.querySelectorAll(".character-library-card").forEach(card => card.classList.toggle("selected", card.dataset.characterProjectId === selectedProject));
  const host = document.getElementById("ownerCharacterSheet");
  if (character.has_sheet) showCharacterSheet(host, character.project_id, character.name);
  else showUnfinishedCharacter(host, character);
  // Below 860px the sheet sits under the list.
  if (window.matchMedia?.("(max-width: 860px)").matches) host.scrollIntoView?.({block: "start"});
}

function characterCardDetail(character) {
  if (character.deletion_status) return character.deletion_reason || "Gone when the game next restarts; until then you can undo this. A copy stays in the backups folder.";
  const changed = character.updated_at && new Date(character.updated_at).toLocaleString(undefined, {year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"});
  return [character.path, character.level ? `CL ${character.level}` : null, changed ? `Last changed ${changed}` : null].filter(Boolean).join(" · ");
}

function characterCardActions(character) {
  const changed = async (action, failure) => {
    try {
      await api(`/api/character-library/${encodeURIComponent(character.project_id)}/${action.path}`, {method: "POST", ...action.options});
      if (selectedProject === character.project_id && action.path === "delete-permanently") {
        selectedProject = null;
        clearNode(document.getElementById("ownerCharacterSheet"));
      }
      await renderCharacterLibrary();
    } catch (error) { window.alert(parseAPIError(error).message || failure); }
  };
  if (character.deletion_status) return [recoveryActionButton("Undo delete", () => changed({path: "undo-delete"}, "Delete could not be undone."))];
  const remove = recoveryActionButton("Delete", async () => {
    if (!window.confirm(`Delete “${character.name}”? It disappears now and is removed when the game next restarts. Until then “Show deleted characters” can bring it back.`)) return;
    await changed({path: "delete-permanently", options: {body: JSON.stringify({confirm_project_id: character.project_id})}}, "The character could not be deleted.");
  });
  if (!character.has_sheet) return [remove];
  const save = gmEl("a", "button-link", "Save a copy");
  save.href = `/api/characters/${encodeURIComponent(character.project_id)}/file`;
  save.setAttribute("download", "");
  return [save, remove];
}

function renderCharacterCard(character) {
  const card = gmEl("article", `character-library-card${selectedProject === character.project_id ? " selected" : ""}`);
  card.dataset.characterProjectId = character.project_id;
  const main = gmEl("div", "card-main");
  main.append(
    gmEl("strong", "character-card-name", character.name),
    gmEl("span", "character-card-status", character.deletion_status === "queued" ? "Will be deleted when the Factory next restarts"
      : character.deletion_status === "failed" ? "Deletion could not finish"
      : character.archived_at ? "Archived character" : character.has_sheet ? "Ready to play" : "Not finished"),
    gmEl("small", "character-card-detail", characterCardDetail(character)),
  );
  if (!character.deletion_status) {
    main.tabIndex = 0;
    main.setAttribute("role", "button");
    main.setAttribute("aria-label", `Open Character Sheet for ${character.name}`);
    main.onclick = () => openCharacterCard(character);
    main.onkeydown = event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openCharacterCard(character); } };
  }
  const actions = gmEl("div", "recovery-actions character-card-actions");
  actions.append(...characterCardActions(character));
  card.append(main, actions);
  return card;
}

function renderCharacterCards(characters) {
  const host = document.getElementById("characterCardList");
  if (characters.length) host.replaceChildren(...characters.map(renderCharacterCard));
  else {
    const empty = document.createElement("div");
    const button = recoveryActionButton("Create a Character", () => { location.href = "/create"; });
    button.className = "empty-library-actions";
    empty.append(gmEl("p", null, "No saved characters yet. Create one, or import one from a file."), button);
    host.replaceChildren(empty);
  }
  applyCharacterLibrarySearch();
}

function renderCharacterLibraryError(error) {
  const box = gmEl("section", "gm-error gm-library-error");
  const retry = recoveryActionButton("Try again", () => { void renderCharacterLibrary().catch(() => {}); }, true);
  retry.className = `${retry.className} gm-library-retry`;
  box.append(gmEl("strong", null, "Saved characters could not be loaded."),
    gmEl("p", null, plainAPIError(error, "The character library could not be loaded.")), retry);
  document.getElementById("characterCardList").replaceChildren(box);
}

function applyCharacterLibrarySearch() {
  const input = document.getElementById("characterSearchInput");
  const host = document.getElementById("characterCardList");
  const count = document.getElementById("characterSearchCount");
  const clear = document.getElementById("clearCharacterSearch");
  if (!input || !host || !count) return;
  const query = input.value;
  const cards = [...host.querySelectorAll("[data-character-project-id]")];
  let visible = 0;
  for (const card of cards) {
    const fields = [".character-card-name", ".character-card-detail", ".character-card-status"]
      .map(selector => card.querySelector(selector)?.textContent || "");
    const matches = globalThis.CharacterSearch?.matches(query, fields) ?? fields.some(value => !query.trim() || value.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
    card.hidden = !matches;
    if (matches) visible += 1;
  }
  count.textContent = `${visible} of ${cards.length} ${cards.length === 1 ? "character" : "characters"}`;
  if (clear) clear.hidden = !query;
  let empty = host.querySelector(".character-search-empty");
  if (query && visible === 0) {
    if (!empty) { empty = document.createElement("p"); empty.className = "character-search-empty"; host.appendChild(empty); }
    empty.textContent = `No characters match '${query}'`;
  } else if (empty) empty.remove();
}

document.getElementById("characterSearchInput")?.addEventListener("input", applyCharacterLibrarySearch);
document.getElementById("clearCharacterSearch")?.addEventListener("click", () => {
  const input = document.getElementById("characterSearchInput");
  input.value = "";
  applyCharacterLibrarySearch();
  input.focus();
});
document.addEventListener("keydown", event => {
  const screen = document.getElementById("screen-projects");
  if (!screen?.classList.contains("active")) return;
  const input = document.getElementById("characterSearchInput");
  if (event.key === "/" && !event.target?.closest?.("input, textarea, select, [contenteditable='true']")) {
    event.preventDefault(); input?.focus(); return;
  }
  if (event.key === "Escape" && input?.value) {
    input.value = ""; applyCharacterLibrarySearch();
  }
});
let showArchivedLibraryCharacters = false;
document.getElementById("showArchivedCharacters").onclick = async () => {
  showArchivedLibraryCharacters = !showArchivedLibraryCharacters;
  const button = document.getElementById("showArchivedCharacters");
  button.textContent = showArchivedLibraryCharacters ? "Hide deleted characters" : "Show deleted characters";
  button.setAttribute("aria-pressed", String(showArchivedLibraryCharacters));
  await renderCharacterLibrary();
};

async function renderCharacterLibrary() {
  const request = ++characterLibraryRequest;
  const host = document.getElementById("characterCardList");
  if (!host.querySelector(".character-library-card")) host.replaceChildren(gmEl("p", "gm-library-loading", "Loading saved characters…"));
  try {
    const [saved, deleted] = await Promise.all([
      api("/api/character-library"), showArchivedLibraryCharacters ? api("/api/character-library/archived") : [],
    ]);
    if (request !== characterLibraryRequest) return;
    renderCharacterCards([...saved, ...deleted.map(row => ({...row, name: row.working_name}))]);
  } catch (error) {
    if (request !== characterLibraryRequest) return;
    renderCharacterLibraryError(error);
    throw error;
  }
}

function setCharacterImportStatus(message, state = "") {
  const host = document.getElementById("characterImportStatus");
  host.textContent = message;
  host.dataset.state = state;
}

document.getElementById("importCharacter").onclick = () => document.getElementById("characterFile").click();
document.getElementById("characterFile").addEventListener("change", async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  setCharacterImportStatus(`Importing ${file.name}…`);
  try {
    const imported = await api("/api/characters/import", {method: "POST", headers: {"Content-Type": "application/zip"}, body: file});
    setCharacterImportStatus(`${imported.name} is here.`, "success");
    await renderCharacterLibrary();
    openCharacterCard({...imported, has_sheet: true});
  } catch (error) {
    setCharacterImportStatus(plainAPIError(error, "This file could not be imported."), "error");
  }
});
document.getElementById("refreshCharacters").addEventListener("click", () => { void renderCharacterLibrary().catch(() => {}); });

(async () => {
  try {
    token = (await api("/api/session")).token;
  } catch (error) {
    setScreenState("statusScreenState", "error", "The Factory could not start.", null, error);
    return;
  }
  await renderCharacterLibrary().catch(() => {});
  await Promise.allSettled([loadStatus(), loadCatalog(), loadPacks()]);
})();


// ---------------------------------------------------------------------------
// Combat page: saved fights and a new fight; the fight itself is on the table
// ---------------------------------------------------------------------------
function combatError(error) {
  const setup = document.getElementById("combatSetupStatus");
  setup.textContent = plainAPIError(error, error.message || String(error)); setup.classList.add("error");
}

// Build a fight from your own finished characters, team by team.
const FIGHT_BUILDER_MAX_PER_TEAM = 3;  // built-in maps provide three start spots per side

async function loadFactoryFighters() {
  const host = document.getElementById("combatFactoryPanel");
  if (!host) return;
  let characters = [];
  try { characters = await api("/api/combat/factory-characters"); } catch (error) { combatError(error); return; }
  // The saved-fight list refreshes after every fight; keep the owner's picks unless the roster changed.
  const signature = characters.map(character => character.project_id).join(",");
  if (host.dataset.signature === signature) return;
  host.dataset.signature = signature;
  clearNode(host);
  if (!characters.length) {
    host.appendChild(Object.assign(document.createElement("p"), {textContent: "No finished characters yet. Finalize a character and it appears here."}));
    return;
  }
  const label = character => [character.display_name, character.path, character.cultivation_level ? `CL ${character.cultivation_level}` : ""].filter(Boolean).join(" · ");
  const teams = [];
  const grid = document.createElement("div"); grid.className = "fight-builder-teams";
  for (const [index, title] of ["Team 1", "Team 2"].entries()) {
    const column = document.createElement("div"); column.className = "fight-builder-team";
    column.appendChild(Object.assign(document.createElement("h4"), {textContent: title}));
    const slots = document.createElement("div"); slots.className = "fight-builder-slots";
    const add = Object.assign(document.createElement("button"), {type: "button", textContent: "+ Add fighter"});
    const team = {slots: [], host: slots, add};
    const addSlot = () => {
      if (team.slots.length >= FIGHT_BUILDER_MAX_PER_TEAM) return;
      const row = document.createElement("div"); row.className = "fight-builder-slot";
      const who = document.createElement("select"); who.setAttribute("aria-label", `${title} fighter`);
      who.appendChild(Object.assign(document.createElement("option"), {value: "", textContent: "— choose a character —"}));
      for (const character of characters) who.appendChild(Object.assign(document.createElement("option"), {value: character.project_id, textContent: label(character)}));
      const remove = Object.assign(document.createElement("button"), {type: "button", textContent: "Remove", title: "Remove this fighter"});
      const slot = {who, row};
      remove.addEventListener("click", () => {
        if (team.slots.length <= 1) { who.value = ""; return; }
        team.slots.splice(team.slots.indexOf(slot), 1); row.remove(); add.disabled = false;
      });
      row.append(who, remove);
      slots.appendChild(row); team.slots.push(slot);
      add.disabled = team.slots.length >= FIGHT_BUILDER_MAX_PER_TEAM;
    };
    add.addEventListener("click", addSlot);
    addSlot();
    column.append(slots, add);
    grid.appendChild(column); teams.push(team);
  }
  const footer = document.createElement("div"); footer.className = "fight-builder-footer";
  const name = Object.assign(document.createElement("input"), {type: "text", maxLength: 240, placeholder: "Fight name (optional)"});
  name.setAttribute("aria-label", "Fight name");
  const arena = document.createElement("select"); arena.setAttribute("aria-label", "Arena");
  const arenaDescription = document.createElement("p");
  let arenaRows = [];
  const describeArena = () => { arenaDescription.textContent = arenaRows.find(row => row.arena_id === arena.value)?.description || ""; };
  arena.addEventListener("change", describeArena);
  try {
    arenaRows = await api("/api/combat/factory-arenas");
    for (const row of arenaRows) arena.appendChild(Object.assign(document.createElement("option"), {value: row.arena_id, textContent: row.display_name}));
    describeArena();
  } catch (error) { /* the server's default arena is used */ }
  const start = Object.assign(document.createElement("button"), {type: "button", className: "primary-action", textContent: "Create Fight"});
  start.addEventListener("click", async () => {
    const picked = teams.map(team => team.slots.filter(slot => slot.who.value).map(slot => ({pid: slot.who.value})));
    if (!picked[0].length || !picked[1].length) { combatError(new Error("Choose at least one character for each team.")); return; }
    const all = [...picked[0], ...picked[1]].map(row => row.pid);
    if (new Set(all).size !== all.length) { combatError(new Error("A character can only fight once per fight; choose different characters.")); return; }
    start.disabled = true;
    try {
      const view = await api("/api/combat/factory-matches", {method: "POST", body: JSON.stringify({
        project_ids: picked[0].map(row => row.pid), opponent_actor_ids: picked[1].map(row => `actor:factory.${row.pid}`),
        display_name: name.value.trim() || null, arena_id: arena.value || null})});
      location.assign(`/tabletop?match=${encodeURIComponent(view.match_id)}`);
    } catch (error) { combatError(error); } finally { start.disabled = false; }
  });
  footer.append(name, arena, arenaDescription, start);
  host.append(grid, footer);
}

async function loadCombatMatches() {
  loadFactoryFighters();
  const rows = await api("/api/combat/matches");
  const host = document.getElementById("combatMatchList");
  clearNode(host);
  if (!rows.length) {
    const empty = document.createElement("p");
    empty.textContent = "No saved fights yet.";
    host.appendChild(empty);
    return rows;
  }
  for (const row of rows) {
    const card = document.createElement("div"); card.className = "match-card";
    const copy = document.createElement("div");
    const title = document.createElement("strong"); title.textContent = row.display_name || row.match_id;
    const detail = document.createElement("div"); detail.className = "field-help";
    detail.textContent = row.unavailable_message || (row.state_version == null ? "Saved fight"
      : row.status === "ACTIVE" ? "In progress" : row.status ? friendlyLabel(row.status.toLowerCase()) : "Saved fight");
    copy.append(title, detail);
    const table = Object.assign(document.createElement("a"), {href: `/tabletop?match=${encodeURIComponent(row.match_id)}`, className: "button-link", textContent: "Open on table"});
    card.append(copy, table); host.appendChild(card);
  }
  return rows;
}

for (const button of document.querySelectorAll('nav button[data-screen="combat"]')) {
  button.addEventListener("click", () => { loadCombatMatches().catch(combatError); });
}

