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
// Gate 5 combat integration
// ---------------------------------------------------------------------------
let combatMatch = null;
let combatHistory = null;
let combatHistoryIndex = null;
let combatDecision = null;
let combatPendingIntentDraft = null;
let combatInteractionDraft = null;
let combatInteractionMode = "inspect";
let combatPanPointer = null;
// M2 compatibility contract: const COMBAT_INTERACTION_MODES = new Set(["inspect", "pan", "select_target", "select_destination", "select_area", "measure", "review"]);
const COMBAT_INTERACTION_MODES = new Set(["inspect", "pan", "select_target", "select_destination", "select_area", "select_exact", "measure", "review"]);
let combatAutoRunning = false;
let combatAIValidationToken = null;
let combatSelectedCandidateId = null;
let combatPresentation = null;
let combatSelectedActorId = null;
let combatPinnedActorId = null;
let combatFollowCurrentTurn = true;
let combatNameplatesVisible = true;
let combatGeometryOverlayMode = "subtle";
let combatViewportZoom = 1;
let combatMobileTab = "map";
let combatMobileSheetState = "medium";
let combatExpandedSheetSection = "summary";
let combatWorkspaceMode = "owner";
let combatAutoStepPromise = null;
let combatExecutionEpoch = 0;
let combatHistoryTransitionPending = false;
let combatHistoryTransitionSerial = 0;

const combatId = value => encodeURIComponent(value);
const combatIsHistorical = () => combatHistoryIndex !== null;
const combatSelectedBoundary = () => {
  if (!combatHistory?.boundaries?.length) return null;
  const index = combatHistoryIndex === null ? combatHistory.boundaries.length - 1 : combatHistoryIndex;
  return combatHistory.boundaries[index] || null;
};
const combatViewState = () => combatIsHistorical() ? combatSelectedBoundary()?.state : combatMatch?.state;
const combatActorById = actorId => combatPresentation?.actors?.find(actor => actor.entity_id === actorId) || combatViewState()?.actors?.find(actor => actor.entity_id === actorId) || combatMatch?.state?.actors?.find(actor => actor.entity_id === actorId) || null;
const combatActorName = actorId => combatActorById(actorId)?.display_name || actorId || "—";
const combatCellKey = position => position ? `${position.x},${position.y}` : "";
const combatDecisionCandidates = () => combatDecision?.context?.legal_candidates || [];
const combatCandidateById = candidateId => combatDecisionCandidates().find(row => row.candidate_id === candidateId) || null;
const combatInteractionCandidates = () => {
  if (!combatInteractionDraft) return [];
  const allowed = new Set(combatInteractionDraft.remaining_candidate_ids || []);
  return combatDecisionCandidates().filter(row => allowed.has(row.candidate_id));
};
const combatInteractionDraftIsCurrent = () => {
  if (!combatInteractionDraft || combatIsHistorical() || !combatDecision?.manual_submit_allowed) return false;
  const currentIds = new Set(combatDecisionCandidates().map(row => row.candidate_id));
  const legalIds = combatInteractionDraft.legal_candidate_ids || [];
  const remainingIds = combatInteractionDraft.remaining_candidate_ids || [];
  return Boolean(
    combatInteractionDraft.match_id === combatMatch?.match_id
    && combatInteractionDraft.decision_id === combatDecision?.context?.decision_id
    && combatInteractionDraft.state_version === combatDecision?.context?.state_version
    && combatInteractionDraft.actor_id === combatDecision?.context?.active_actor_id
    && combatInteractionDraft.controller_mode === combatDecision?.control_mode
    && legalIds.length > 0
    && legalIds.every(id => currentIds.has(id))
    && remainingIds.length > 0
    && remainingIds.every(id => currentIds.has(id) && legalIds.includes(id))
    && combatInteractionCandidates().length === remainingIds.length
  );
};
const combatPendingIntentDraftIsCurrent = () => {
  if (!combatPendingIntentDraft || combatIsHistorical() || !combatDecision?.manual_submit_allowed) return false;
  const intent = combatPendingIntentDraft.intent;
  return Boolean(
    combatPendingIntentDraft.created_for_match_id === combatMatch?.match_id
    && combatPendingIntentDraft.created_for_decision_id === combatDecision?.context?.decision_id
    && combatPendingIntentDraft.created_for_state_version === combatDecision?.context?.state_version
    && combatPendingIntentDraft.created_for_actor_id === combatDecision?.context?.active_actor_id
    && combatPendingIntentDraft.created_for_controller_mode === combatDecision?.control_mode
    && intent?.actor_id === combatDecision?.context?.active_actor_id
    && combatDecisionCandidates().some(row => row.candidate_id === intent?.candidate_id)
  );
};

function combatSetInteractionMode(mode) {
  combatInteractionMode = COMBAT_INTERACTION_MODES.has(mode) ? mode : "inspect";
  const pan = document.getElementById("combatPanMode");
  if (pan) {
    const active = combatInteractionMode === "pan";
    pan.setAttribute("aria-pressed", active ? "true" : "false");
    pan.textContent = active ? "Inspect" : "Pan";
  }
}

function resetCombatInteractionState() {
  combatInteractionDraft = null;
  combatSetInteractionMode("inspect");
  combatPanPointer = null;
}

function cancelCombatMapSelection(message = null, rerender = true) {
  const hadDraft = Boolean(combatInteractionDraft) || ["select_target", "select_destination", "select_area", "select_exact", "pan"].includes(combatInteractionMode);
  resetCombatInteractionState();
  if (message && hadDraft) document.getElementById("combatDecisionStatus").textContent = message;
  if (rerender) {
    renderCombatInteractionBar();
    renderCombatBoard();
    renderCombatSheets();
  }
}

function combatCandidateMapShape(candidate) {
  return [
    candidate.area?.center ? "area" : "",
    candidate.target_ids?.length ? "target" : "",
    candidate.destination ? "destination" : ""
  ].filter(Boolean).join("+");
}

function combatMapCandidatesForPreferred(candidates, preferredCandidateId = null) {
  const preferred = candidates.find(row => row.candidate_id === preferredCandidateId) || candidates[0] || null;
  if (!preferred) return [];
  const shape = combatCandidateMapShape(preferred);
  if (!shape) return [];
  return candidates.filter(row => combatCandidateMapShape(row) === shape);
}

function combatMapSelectionSteps(candidates) {
  if (!candidates.length) return [];
  if (candidates.every(row => row.area?.center && Array.isArray(row.area?.affected_cells))) return ["select_area"];
  const steps = [];
  if (candidates.every(row => row.target_ids?.length)) steps.push("select_target");
  if (candidates.every(row => row.destination)) steps.push("select_destination");
  return steps;
}

// M3 compatibility contract: return {mode: "select_area", candidates: areaCandidates}
function combatMapCandidateKind(candidates) {
  const steps = combatMapSelectionSteps(candidates);
  return steps.length ? {mode: steps[0], steps, candidates} : null;
}

function combatFocusCurrentMapStep() {
  const selector = combatInteractionMode === "select_target"
    ? ".combat-token[data-map-target-eligible=\"true\"]"
    : combatInteractionMode === "select_area"
      ? ".board-cell[data-map-area-eligible=\"true\"]"
      : combatInteractionMode === "select_destination"
        ? ".board-cell[data-map-destination-eligible=\"true\"]"
        : "#combatInteractionChoice";
  requestAnimationFrame(() => document.querySelector(selector)?.focus({preventScroll: true}));
}

function beginCombatMapSelection(candidates, preferredCandidateId = null) {
  if (combatIsHistorical() || !combatDecision?.manual_submit_allowed || !combatMatch) {
    combatSetDiagnostic("Map selection is available only for the live active fighter under an owner-submittable controller.");
    return;
  }
  const exact = new Map(combatDecisionCandidates().map(row => [row.candidate_id, row]));
  const supplied = (candidates || []).map(row => exact.get(row.candidate_id)).filter(Boolean);
  const mapChoice = combatMapCandidateKind(supplied);
  if (!mapChoice?.candidates.length || mapChoice.candidates.some(row => row.actor_id !== combatDecision.context.active_actor_id)) {
    combatSetDiagnostic({
      code: "COMBAT_MAP_SELECTION_SHAPE_UNSUPPORTED",
      message: "The current authoritative candidate family does not expose a closed target, destination, or exact area-center map-selection shape.",
      candidate_ids: supplied.map(row => row.candidate_id)
    });
    return;
  }
  const preferred = mapChoice.candidates.some(row => row.candidate_id === preferredCandidateId)
    ? preferredCandidateId
    : mapChoice.candidates[0].candidate_id;
  combatInteractionDraft = {
    schema: "TianxiaCombatMapSelectionDraft.v2",
    // R6.6.9 M2 legacy documentary identity retained: schema: "TianxiaCombatMapSelectionDraft.v1"
    match_id: combatMatch.match_id,
    decision_id: combatDecision.context.decision_id,
    state_version: combatDecision.context.state_version,
    actor_id: combatDecision.context.active_actor_id,
    controller_mode: combatDecision.control_mode,
    interaction_mode: mapChoice.mode,
    selection_steps: mapChoice.steps,
    step_index: 0,
    legal_candidate_ids: mapChoice.candidates.map(row => row.candidate_id),
    remaining_candidate_ids: mapChoice.candidates.map(row => row.candidate_id),
    preferred_candidate_id: preferred,
    selected_candidate_id: preferred,
    selected_target_id: null,
    selected_destination: null,
    selected_area_center: null
  };
  combatSetInteractionMode(mapChoice.mode);
  renderCombatInteractionBar();
  renderCombatActors();
  renderCombatBoard();
  renderCombatSheets();
  combatFocusCurrentMapStep();
}

function completeCombatMapSelection(candidateId, message = null) {
  if (!combatInteractionDraftIsCurrent()) {
    cancelCombatMapSelection("The map choice became stale. Refresh the current decision.");
    return;
  }
  const candidate = combatCandidateById(candidateId);
  if (!candidate || !combatInteractionDraft.remaining_candidate_ids.includes(candidateId)) {
    combatSetDiagnostic("Only exact candidate IDs from the active map-selection draft can be selected.");
    return;
  }
  combatSelectedCandidateId = candidate.candidate_id;
  const selectedLabel = candidate.area?.center
    ? `area centered at ${candidate.area.center.x}, ${candidate.area.center.y}`
    : candidate.destination && candidate.target_ids?.length
      ? `target ${candidate.target_ids.map(combatActorName).join(", ")} at destination ${candidate.destination.x}, ${candidate.destination.y}`
      : candidate.destination
        ? `destination ${candidate.destination.x}, ${candidate.destination.y}`
        : candidate.target_ids?.length
          ? `target ${candidate.target_ids.map(combatActorName).join(", ")}`
          : "candidate";
  resetCombatInteractionState();
  document.getElementById("combatDecisionStatus").textContent = message || `Selected exact legal ${selectedLabel}. Review it in the active fighter's Combat Sheet.`;
  renderCombatInteractionBar();
  renderCombatActions();
  renderCombatBoard();
  renderCombatSheets();
  requestAnimationFrame(() => {
    const review = [...document.querySelectorAll(".combat-manual-action-control")]
      .find(control => (control.dataset.candidateIds || "").split(";").includes(candidate.candidate_id))
      ?.querySelector("button[data-combat-review-action]");
    review?.focus({preventScroll: false});
  });
}

function advanceCombatMapSelection(matches, selection) {
  if (!combatInteractionDraftIsCurrent() || !matches.length) return;
  const allowed = new Set(combatInteractionDraft.remaining_candidate_ids);
  const exactMatches = matches.filter(row => allowed.has(row.candidate_id));
  if (!exactMatches.length) return;
  combatInteractionDraft.remaining_candidate_ids = exactMatches.map(row => row.candidate_id);
  if (selection?.target_id) combatInteractionDraft.selected_target_id = selection.target_id;
  if (selection?.destination) combatInteractionDraft.selected_destination = selection.destination;
  if (selection?.area_center) combatInteractionDraft.selected_area_center = selection.area_center;
  const preferred = exactMatches.find(row => row.candidate_id === combatInteractionDraft.preferred_candidate_id);
  combatInteractionDraft.selected_candidate_id = (preferred || exactMatches[0]).candidate_id;
  const nextIndex = combatInteractionDraft.step_index + 1;
  if (exactMatches.length === 1) {
    completeCombatMapSelection(exactMatches[0].candidate_id);
    return;
  }
  if (nextIndex < combatInteractionDraft.selection_steps.length) {
    combatInteractionDraft.step_index = nextIndex;
    combatInteractionDraft.interaction_mode = combatInteractionDraft.selection_steps[nextIndex];
    combatSetInteractionMode(combatInteractionDraft.interaction_mode);
    document.getElementById("combatDecisionStatus").textContent = `Map step ${nextIndex + 1} of ${combatInteractionDraft.selection_steps.length}: choose only from the remaining exact candidate IDs.`;
  } else {
    combatInteractionDraft.step_index = combatInteractionDraft.selection_steps.length;
    combatInteractionDraft.interaction_mode = "select_exact";
    combatSetInteractionMode("select_exact");
    document.getElementById("combatDecisionStatus").textContent = "The map choices match multiple exact legal forms. Choose the exact server-issued candidate in the interaction bar.";
  }
  renderCombatInteractionBar();
  renderCombatActors();
  renderCombatBoard();
  renderCombatSheets();
  combatFocusCurrentMapStep();
}

function chooseCombatMapTarget(actorId) {
  if (combatInteractionMode !== "select_target" || !combatInteractionDraftIsCurrent()) return;
  const matches = combatInteractionCandidates().filter(row => row.target_ids?.includes(actorId));
  advanceCombatMapSelection(matches, {target_id: actorId});
}

function chooseCombatMapDestination(x, y) {
  if (combatInteractionMode !== "select_destination" || !combatInteractionDraftIsCurrent()) return;
  const matches = combatInteractionCandidates().filter(row => row.destination?.x === x && row.destination?.y === y);
  advanceCombatMapSelection(matches, {destination: {x, y}});
}

function chooseCombatMapArea(x, y) {
  if (combatInteractionMode !== "select_area" || !combatInteractionDraftIsCurrent()) return;
  const matches = combatInteractionCandidates().filter(row => row.area?.center?.x === x && row.area?.center?.y === y);
  advanceCombatMapSelection(matches, {area_center: {x, y}});
}

function renderCombatInteractionBar() {
  const bar = document.getElementById("combatInteractionBar");
  if (!bar) return;
  const activeModes = ["select_target", "select_destination", "select_area", "select_exact"];
  const active = combatInteractionDraftIsCurrent() && activeModes.includes(combatInteractionMode);
  bar.hidden = !active;
  const viewport = document.getElementById("combatBattlefieldViewport");
  viewport?.classList.toggle("combat-pan-active", combatInteractionMode === "pan");
  const board = document.getElementById("combatBoard");
  for (const mode of ["inspect", "pan", "select_target", "select_destination", "select_area", "select_exact", "measure", "review"]) {
    board?.classList.toggle(`interaction-${mode.replaceAll("_", "-")}`, combatInteractionMode === mode);
  }
  if (!active) return;
  const candidates = combatInteractionCandidates();
  const targetMode = combatInteractionMode === "select_target";
  const areaMode = combatInteractionMode === "select_area";
  const destinationMode = combatInteractionMode === "select_destination";
  const stepNumber = Math.min(combatInteractionDraft.step_index + 1, combatInteractionDraft.selection_steps.length);
  const stepSuffix = combatInteractionMode === "select_exact" ? "Exact form" : `Step ${stepNumber} of ${combatInteractionDraft.selection_steps.length}`;
  document.getElementById("combatInteractionTitle").textContent = targetMode
    ? `Choose a legal target · ${stepSuffix}`
    : areaMode
      ? `Choose a legal area center · ${stepSuffix}`
      : destinationMode
        ? `Choose a legal destination · ${stepSuffix}`
        : "Choose the exact legal form";
  document.getElementById("combatInteractionGuidance").textContent = targetMode
    ? "Highlighted tokens come only from the remaining engine-issued candidate IDs. Inspection remains separate; a later destination step may follow."
    : areaMode
      ? "Highlighted centers and affected squares come directly from exact server-issued area candidates. The browser does not calculate radius, range, line of sight, or affected cells."
      : destinationMode
        ? "Highlighted cells come only from the remaining engine-issued candidate IDs. The browser does not calculate path, range, cost, or legality."
        : "Several exact candidates remain after the map steps. Choose one server-issued form; the browser does not combine or rewrite candidates.";
  const chooser = document.getElementById("combatInteractionChoice"); clearNode(chooser);
  for (const candidate of candidates) {
    const option = document.createElement("option");
    option.value = candidate.candidate_id;
    option.textContent = `${combatCandidateLabel(candidate)} · ${candidate.display_name}`;
    option.selected = candidate.candidate_id === (combatInteractionDraft.selected_candidate_id || combatInteractionDraft.preferred_candidate_id);
    chooser.appendChild(option);
  }
  if (!chooser.value && candidates.length) chooser.value = candidates[0].candidate_id;
  combatInteractionDraft.selected_candidate_id = chooser.value || null;
}
const combatHumanizeId = value => String(value || "")
  .split(":").at(-1)
  .replaceAll("_", " ")
  .replace(/\b\w/g, letter => letter.toUpperCase());
function combatSetDiagnostic(value) {
  document.getElementById("combatDiagnostics").textContent = typeof value === "string" ? value : pretty(value);
}

function combatError(error) {
  if (parseAPIError(error).code === "COMBAT_SAVED_FIGHT_UNSUPPORTED" && combatMatch?.match_id) {
    void showUnavailableCombatFight(combatMatch.match_id);
    return;
  }
  const message = plainAPIError(error, error.message || String(error));
  combatSetDiagnostic(error.message || String(error));
  const setup = document.getElementById("combatSetupStatus");
  const auto = document.getElementById("combatAutoStatus");
  if (combatMatch && auto) { auto.textContent = message; auto.classList.add("error"); }
  else if (setup) { setup.textContent = message; setup.classList.add("error"); }
}

const combatControlLabels = {
  LOCAL_AUTO: "Local AI",
  API_AUTO: "API AI",
  MANUAL: "Manual",
  SUGGESTED: "Suggested with approval",
  MANUAL_AI_BRIDGE: "Manual AI bridge — advanced"
};

function setCombatWorkspaceActive(active) {
  const workspace = document.getElementById("combatWorkspace");
  const setup = document.getElementById("combatSetup");
  const intro = document.getElementById("combatScreenIntro");
  workspace.hidden = !active;
  setup.hidden = active;
  intro.hidden = active;
  document.getElementById("screen-combat").classList.toggle("combat-match-open", active);
}

function combatUsesBottomSheet() {
  const viewport = document.getElementById("combatBattlefieldViewport");
  return window.matchMedia("(max-width: 860px)").matches || Boolean(viewport && viewport.clientWidth > 0 && viewport.clientWidth < 620);
}

function combatUpdateSheetLayoutMode() {
  const compact = combatUsesBottomSheet();
  document.getElementById("combatWorkspace")?.classList.toggle("combat-sheet-bottom-mode", compact);
  return compact;
}

function setCombatWorkspaceView(view) {
  const technical = view === "technical";
  combatWorkspaceMode = technical ? "technical" : "owner";
  document.getElementById("combatOwnerWorkspace").hidden = technical;
  document.getElementById("combatMobileTabs").hidden = technical;
  document.getElementById("combatAdvancedWorkspace").hidden = !technical;
  document.getElementById("combatOwnerView").classList.toggle("active", !technical);
  document.getElementById("combatTechnicalView").classList.toggle("active", technical);
  if (technical && combatInteractionDraft) cancelCombatMapSelection("Map selection canceled when Advanced view opened.", false);
  if (!technical) renderCombatMatch();
  else { renderCombatInteractionBar(); }
}

// Owner 2026-09-25: build a fight from your own finished characters, team by team
// (replaces the fixed demo fighters as the main setup).
const FIGHT_BUILDER_MAX_PER_TEAM = 3;  // built-in maps provide three start spots per side
// Every fighter runs on the Local AI (its Dao policy).  Manual control is not offered yet: the fight view
// does not show the action picker for Factory fighters.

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
      await loadCombatMatches();
      await openCombatMatch(view.match_id);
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
      : row.paused ? "Paused" : row.status === "ACTIVE" ? "In progress" : row.status ? friendlyLabel(row.status.toLowerCase()) : "Saved fight");
    copy.append(title, detail);
    const button = document.createElement("button"); button.type = "button"; button.textContent = "Open Fight";
    button.addEventListener("click", () => openCombatMatch(row.match_id));
    // Owner 2026-09-25: the same fight on the table (grid, fog, action buttons, dice).
    const table = Object.assign(document.createElement("a"), {href: `/tabletop?match=${encodeURIComponent(row.match_id)}`, target: "_blank", rel: "noopener", className: "button-link", innerHTML: 'Open on table <svg class="icon" aria-hidden="true"><use href="#icon-external"/></svg>'});
    const actions = document.createElement("div"); actions.className = "button-row"; actions.append(table, button);
    card.append(copy, actions); host.appendChild(card);
  }
  return rows;
}

async function loadCombatHistory(matchId) {
  const epoch = combatExecutionEpoch;
  const history = await api(`/api/combat/matches/${combatId(matchId)}/history`);
  if (epoch !== combatExecutionEpoch || combatMatch?.match_id !== matchId) return null;
  const presentation = await api(`/api/combat/matches/${combatId(matchId)}/presentation`);
  if (epoch !== combatExecutionEpoch || combatMatch?.match_id !== matchId) return null;
  combatHistory = history;
  combatHistoryIndex = null;
  combatPresentation = presentation;
  return combatHistory;
}

function closeCombatMatch() {
  combatAutoRunning = false;
  combatExecutionEpoch += 1;
  combatHistoryTransitionPending = false;
  combatHistoryTransitionSerial += 1;
  combatMatch = null; combatHistory = null; combatHistoryIndex = null; combatPresentation = null;
  combatDecision = null; combatAIValidationToken = null; combatSelectedCandidateId = null;
  combatSelectedActorId = null; combatPinnedActorId = null;
  cancelCombatPendingIntent();
  setCombatWorkspaceActive(false);
}

async function showUnavailableCombatFight(matchId) {
  closeCombatMatch();
  try {
    const {offerSavedFightRemoval} = await import("./saved_fight_unavailable.js?v=p20261010-06");
    await offerSavedFightRemoval(matchId);
  } catch (deleteError) { combatError(deleteError); }
  await loadCombatMatches().catch(combatError);
}

async function openCombatMatch(matchId) {
  closeCombatMatch();
  const openingEpoch = combatExecutionEpoch;
  try {
    const match = await api(`/api/combat/matches/${combatId(matchId)}`);
    if (openingEpoch !== combatExecutionEpoch) return;
    combatMatch = match;
    await loadCombatHistory(matchId);
    if (openingEpoch !== combatExecutionEpoch) return;
    cancelCombatPendingIntent();
    combatDecision = null; combatAIValidationToken = null; combatSelectedCandidateId = null;
    combatSelectedActorId = null; combatPinnedActorId = null; combatFollowCurrentTurn = true;
    combatAutoRunning = false; combatHistoryTransitionPending = false;
    setCombatWorkspaceActive(true);
    setCombatWorkspaceView("owner");
    renderCombatMatch();
    await refreshCombatDecision();
    if (openingEpoch !== combatExecutionEpoch || combatMatch?.match_id !== matchId) return;
    document.getElementById("combatWorkspace").scrollIntoView({behavior: "smooth", block: "start"});
  } catch (error) {
    if (openingEpoch !== combatExecutionEpoch) return;
    if (parseAPIError(error).code === "COMBAT_SAVED_FIGHT_UNSUPPORTED") return showUnavailableCombatFight(matchId);
    closeCombatMatch();
    combatError(error);
  }
}

function combatSetHistoricalMode() {
  const historical = combatIsHistorical();
  document.getElementById("combatHistoricalBanner").hidden = !historical;
  document.getElementById("combatReturnLive").hidden = !historical;
  document.getElementById("combatAutoPanel").hidden = historical;
  for (const panelId of ["combatDecisionPanel", "combatControllerPanel", "combatAIBridgePanel"]) {
    document.getElementById(panelId).hidden = historical;
  }
  for (const controlId of ["combatPause", "combatResume", "combatSnapshot"]) {
    document.getElementById(controlId).disabled = historical;
  }
}

function renderCombatHistoryControls() {
  const slider = document.getElementById("combatHistorySlider");
  const jump = document.getElementById("combatHistoryJump");
  const previous = document.getElementById("combatHistoryPrevious");
  const next = document.getElementById("combatHistoryNext");
  const status = document.getElementById("combatHistoryStatus");
  const boundaries = combatHistory?.boundaries || [];
  if (!boundaries.length) {
    slider.disabled = true; jump.disabled = true; previous.disabled = true; next.disabled = true;
    status.textContent = "This fight has no history yet.";
    clearNode(jump);
    return;
  }
  const displayIndex = combatHistoryIndex === null ? boundaries.length - 1 : combatHistoryIndex;
  slider.min = "0"; slider.max = String(boundaries.length - 1); slider.value = String(displayIndex); slider.disabled = false;
  clearNode(jump);
  boundaries.forEach((boundary, index) => {
    const option = document.createElement("option");
    option.value = String(index);
    option.textContent = boundary.step_label;
    option.selected = index === displayIndex;
    jump.appendChild(option);
  });
  jump.disabled = false;
  previous.disabled = displayIndex <= 0;
  next.disabled = displayIndex >= boundaries.length - 1;
  const boundary = boundaries[displayIndex];
  status.textContent = combatHistoryIndex === null
    ? `Live state · latest committed step ${displayIndex} · round ${boundary.round_number} · ${boundary.current_actor_name}`
    : `${boundary.step_label} · journal record ${boundary.record_sequence}`;
}

async function setCombatHistoryIndex(index) {
  const existingBoundaries = combatHistory?.boundaries || [];
  if (!existingBoundaries.length || !combatMatch) return;
  const requestedIndex = Math.max(0, Math.min(existingBoundaries.length - 1, Number(index)));
  const transitionSerial = ++combatHistoryTransitionSerial;
  combatAutoRunning = false;
  combatExecutionEpoch += 1;
  combatHistoryTransitionPending = true;
  combatHistoryIndex = requestedIndex;
  combatDecision = null;
  cancelCombatPendingIntent();
  combatSetHistoricalMode();
  renderCombatHistoryControls();
  document.getElementById("combatAutoStatus").textContent = "Automatic execution stopped. Loading the selected authoritative history boundary…";
  try {
    const pendingStep = combatAutoStepPromise;
    if (pendingStep) await pendingStep.catch(() => null);
    if (transitionSerial !== combatHistoryTransitionSerial || !combatMatch) return;
    const matchId = combatMatch.match_id;
    const history = await api(`/api/combat/matches/${combatId(matchId)}/history`);
    if (transitionSerial !== combatHistoryTransitionSerial) return;
    combatHistory = history;
    const boundaries = combatHistory?.boundaries || [];
    if (!boundaries.length) {
      combatHistoryIndex = null;
      return;
    }
    combatHistoryIndex = Math.max(0, Math.min(boundaries.length - 1, requestedIndex));
    const presentation = await api(`/api/combat/matches/${combatId(matchId)}/presentation?boundary=${combatHistoryIndex}`);
    if (transitionSerial !== combatHistoryTransitionSerial) return;
    combatPresentation = presentation;
    renderCombatMatch();
  } catch (error) {
    if (transitionSerial === combatHistoryTransitionSerial) combatError(error);
  } finally {
    if (transitionSerial === combatHistoryTransitionSerial) combatHistoryTransitionPending = false;
  }
}

async function returnCombatLive() {
  if (!combatMatch) return;
  const transitionSerial = ++combatHistoryTransitionSerial;
  combatAutoRunning = false;
  combatExecutionEpoch += 1;
  combatHistoryTransitionPending = false;
  combatHistoryIndex = null;
  try {
    const matchId = combatMatch.match_id;
    const match = await api(`/api/combat/matches/${combatId(matchId)}`);
    if (transitionSerial !== combatHistoryTransitionSerial) return;
    combatMatch = match;
    await loadCombatHistory(matchId);
    if (transitionSerial !== combatHistoryTransitionSerial) return;
    renderCombatMatch();
    await refreshCombatDecision();
  } catch (error) { if (transitionSerial === combatHistoryTransitionSerial) combatError(error); }
}

function combatProjectionActor(actorId) {
  return combatPresentation?.actors?.find(actor => actor.entity_id === actorId) || null;
}

function combatEnsureSelectedActor() {
  const actorIds = new Set((combatPresentation?.actors || []).map(actor => actor.entity_id));
  if (combatPinnedActorId && !actorIds.has(combatPinnedActorId)) combatPinnedActorId = null;
  if (combatSelectedActorId && !actorIds.has(combatSelectedActorId)) combatSelectedActorId = null;
  if (combatPinnedActorId) {
    combatFollowCurrentTurn = false;
    combatSelectedActorId = combatPinnedActorId;
  } else if (combatFollowCurrentTurn && combatPresentation?.current_actor_id) {
    combatSelectedActorId = combatPresentation.current_actor_id;
  }
  if (!combatSelectedActorId && combatFollowCurrentTurn) combatSelectedActorId = combatPresentation?.current_actor_id || combatPresentation?.actors?.[0]?.entity_id || null;
}

function combatSetMobileTab(tab) {
  combatMobileTab = ["map", "teams", "feed", "history"].includes(tab) ? tab : "map";
  const workspace = document.getElementById("combatOwnerWorkspace");
  workspace.dataset.mobileTab = combatMobileTab;
  for (const button of document.querySelectorAll("[data-combat-mobile-tab]")) {
    const active = button.dataset.combatMobileTab === combatMobileTab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-current", active ? "page" : "false");
  }
}

function combatControlLabel(mode) {
  return combatControlLabels[mode] || combatHumanizeId(mode);
}

function combatTurnPills(actor) {
  if (!actor) return [];
  return [
    actor.turn_state?.action ? "Action ready" : "Action used",
    actor.turn_state?.bonus_action ? "Bonus ready" : "Bonus used",
    actor.turn_state?.reaction ? "Reaction ready" : "Reaction used",
    `${actor.movement_remaining_ft} ft movement`
  ];
}

function renderCombatMatch() {
  if (!combatMatch || !combatPresentation) return;
  combatEnsureSelectedActor();
  const state = combatPresentation;
  const boundary = combatSelectedBoundary();
  document.getElementById("combatMatchTitle").textContent = state.display_name || combatMatch.metadata.display_name;
  document.getElementById("combatTurnSummary").textContent = state.mode === "HISTORY"
    ? `${state.boundary?.step_label || `Historical step ${combatHistoryIndex}`}`
    : state.terminal_result
      ? `Match complete · ${state.terminal_result.kind} · ${state.terminal_result.reason}`
      : `Round ${state.round_number} · ${combatActorName(state.current_actor_id)}`;
  const current = combatProjectionActor(state.current_actor_id);
  document.getElementById("combatControllerSummary").textContent = `${state.mode === "HISTORY" ? "History" : "Live"} · ${current ? combatControlLabel(current.controller) : "validated combat authority"}`;
  document.getElementById("combatExport").href = `/api/combat/matches/${combatId(combatMatch.match_id)}/export`;
  const autoStatus = document.getElementById("combatAutoStatus");
  const runButton = document.getElementById("combatLocalRun");
  if (state.terminal_result) {
    autoStatus.textContent = `Fight complete: ${state.terminal_result.reason}`;
    runButton.textContent = "Fight Complete";
    runButton.disabled = true;
  } else if (state.paused) {
    autoStatus.textContent = "Fight paused.";
    runButton.textContent = "Run Auto";
    runButton.disabled = true;
  } else {
    const mode = current?.controller || "MANUAL";
    autoStatus.textContent = `${current?.display_name || "Active fighter"} · ${combatControlLabel(mode)}`;
    // While Run Auto is playing, every turn re-renders; keep showing that it is running (owner 2026-09-25).
    runButton.textContent = combatAutoRunning ? "Auto Fight Running…" : "Run Auto";
    runButton.disabled = combatAutoRunning || combatIsHistorical() || !["LOCAL_AUTO", "API_AUTO"].includes(mode);
  }
  document.getElementById("combatResume").hidden = Boolean(state.terminal_result) || !state.paused;
  document.getElementById("combatPause").hidden = Boolean(state.terminal_result) || state.paused;
  if (state.terminal_result && combatMatch.final_summary) {
    const final = combatMatch.final_summary;
    const winner = final.terminal_result?.winning_team_id ? (final.teams?.[final.terminal_result.winning_team_id] || final.terminal_result.winning_team_id) : "Draw";
    document.getElementById("combatControllerSummary").textContent = `Fight Complete · ${winner} · ${final.counts.events} events · ${final.counts.rolls} rolls`;
  }
  const findingBanner = document.getElementById("combatPresentationFindingBanner");
  const visibleFindings = (state.findings || []).filter(row => ["WARNING", "ERROR"].includes(row.severity));
  findingBanner.hidden = !visibleFindings.length;
  findingBanner.dataset.severity = visibleFindings.some(row => row.severity === "ERROR") ? "ERROR" : "WARNING";
  findingBanner.textContent = visibleFindings.slice(0, 3).map(row => `${combatHumanizeId(row.code)}: ${row.message}`).join(" ");
  renderCombatHistoryControls();
  combatSetHistoricalMode();
  renderCombatActors();
  renderCombatCurrentTurn();
  renderCombatInitiative();
  renderCombatBoard();
  renderCombatSheets();
  renderCombatEvents();
  combatSetMobileTab(combatMobileTab);
  combatSetDiagnostic({
    presentation_findings: state.findings,
    presentation_schema: state.schema,
    history_read_only: combatHistory?.read_only,
    selected_boundary: boundary ? {boundary_index: boundary.boundary_index, record_sequence: boundary.record_sequence} : null,
    metadata: combatMatch.metadata,
    terminal_result: state.terminal_result
  });
}

function renderCombatActors() {
  const host = document.getElementById("combatActorCards");
  clearNode(host);
  for (const team of combatPresentation?.teams || []) {
    const section = document.createElement("section");
    section.className = `combat-roster-team team-index-${team.team_index}`;
    const title = document.createElement("h4");
    const mark = document.createElement("span");
    mark.className = "combat-team-mark";
    mark.textContent = String(team.team_index + 1);
    title.append(mark, document.createTextNode(team.display_name));
    section.appendChild(title);
    for (const actorId of team.actor_ids) {
      const actor = combatProjectionActor(actorId);
      if (!actor) continue;
      const row = document.createElement("button");
      row.type = "button";
      row.className = `combat-roster-row${actor.current_actor ? " current" : ""}${combatSelectedActorId === actor.entity_id ? " selected" : ""}${actor.active ? "" : " inactive"}`;
      row.dataset.actorId = actor.entity_id;
      const visual = document.createElement("span");
      visual.className = "combat-roster-token";
      visual.textContent = actor.visual.initials;
      const copy = document.createElement("span");
      const name = document.createElement("strong");
      name.textContent = actor.display_name;
      const detail = document.createElement("small");
      detail.textContent = `${actor.hit_points.current} / ${actor.hit_points.maximum} HP${actor.current_actor ? " · Current" : ""}${actor.owner_display_name ? ` · Companion of ${actor.owner_display_name}` : ""}`;
      copy.append(name, detail);
      row.append(visual, copy);
      row.setAttribute("aria-label", `${actor.display_name}, ${detail.textContent}`);
      row.addEventListener("click", () => selectCombatActor(actor.entity_id));
      section.appendChild(row);
    }
    host.appendChild(section);
  }
}

function renderCombatCurrentTurn() {
  const actor = combatProjectionActor(combatPresentation?.current_actor_id);
  document.getElementById("combatCurrentTurnHeading").textContent = actor?.display_name || "Match complete";
  document.getElementById("combatCurrentTurnDetail").textContent = actor
    ? `${combatControlLabel(actor.controller)} is choosing from engine-validated actions.`
    : combatPresentation?.terminal_result?.reason || "No active actor.";
  const host = document.getElementById("combatCurrentTurnStats");
  clearNode(host);
  for (const label of combatTurnPills(actor)) {
    const pill = document.createElement("span");
    pill.textContent = label;
    host.appendChild(pill);
  }
}

function renderCombatInitiative() {
  const host = document.getElementById("combatInitiative");
  clearNode(host);
  for (const actorId of combatPresentation?.initiative_order || []) {
    const actor = combatProjectionActor(actorId);
    if (!actor) continue;
    const li = document.createElement("li");
    li.classList.toggle("active", actor.current_actor);
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = actor.display_name;
    button.addEventListener("click", () => selectCombatActor(actor.entity_id));
    li.appendChild(button);
    host.appendChild(li);
  }
}

function renderCombatEvents() {
  const host = document.getElementById("combatEventFeed");
  clearNode(host);
  const feed = combatPresentation?.feed || [];
  if (!feed.length) {
    const empty = document.createElement("p");
    empty.textContent = "No events belong to this committed boundary.";
    host.appendChild(empty);
  }
  for (const item of feed) {
    const row = document.createElement("article");
    row.className = `event-row${item.detailed_breakdown_recorded ? "" : " feed-fallback"}`;
    const heading = document.createElement("strong");
    heading.textContent = item.label || `${item.event_sequence ?? "—"}. ${combatHumanizeId(item.event_type)}`;
    const detail = document.createElement("span");
    detail.textContent = item.summary;
    row.append(heading, detail);
    host.appendChild(row);
  }
  const boundary = combatSelectedBoundary();
  document.getElementById("combatHistoryRaw").textContent = boundary
    ? pretty({boundary_index: boundary.boundary_index, record_sequence: boundary.record_sequence, transaction_id: boundary.transaction_id, events: boundary.events, rolls: boundary.rolls})
    : "Live projection; select a historical boundary for raw committed records.";
}

function combatTerrainLookup() {
  const map = new Map();
  for (const region of combatPresentation?.battlefield?.terrain_regions || []) {
    for (const cell of region.cells || []) map.set(combatCellKey(cell), region);
  }
  return map;
}

function combatConditionBadges(actor) {
  const fragment = document.createDocumentFragment();
  const visible = (actor.conditions || []).slice(0, 3);
  for (const condition of visible) {
    const badge = document.createElement("span");
    badge.className = "combat-token-condition";
    badge.textContent = condition.display_name.slice(0, 1).toUpperCase();
    badge.title = condition.display_name;
    fragment.appendChild(badge);
  }
  if ((actor.conditions || []).length > 3) {
    const more = document.createElement("span");
    more.className = "combat-token-condition";
    more.textContent = `+${actor.conditions.length - 3}`;
    fragment.appendChild(more);
  }
  return fragment;
}

function combatActorFootprint(actor) {
  const x = Number(actor.position?.x || 0);
  const y = Number(actor.position?.y || 0);
  return actor.footprint || {
    footprint_id: "footprint:legacy.1x1",
    anchor_x: x,
    anchor_y: y,
    width_cells: 1,
    height_cells: 1,
    mechanics_authoritative: true,
    in_bounds: true,
    collision_free: true,
    compatibility_mode: "LEGACY_SINGLE_CELL",
    occupied_cells: [{x, y}]
  };
}

function appendCombatTokenContent(token, actor) {
  const teamBadge = document.createElement("span");
  teamBadge.className = "combat-token-team-badge";
  teamBadge.textContent = String(actor.team_index + 1);
  token.appendChild(teamBadge);
  const initials = document.createElement("span");
  initials.className = "combat-token-initials";
  initials.textContent = actor.visual.initials;
  token.appendChild(initials);
  const hp = document.createElement("span");
  hp.className = "combat-token-hp";
  const hpFill = document.createElement("i");
  hpFill.style.width = `${Math.max(0, Math.min(100, actor.hit_points.current / Math.max(1, actor.hit_points.maximum) * 100))}%`;
  hp.appendChild(hpFill);
  token.appendChild(hp);
  if (actor.hit_points.temporary) {
    const temporary = document.createElement("span");
    temporary.className = "combat-token-temp-hp";
    temporary.textContent = `+${actor.hit_points.temporary}`;
    temporary.title = "Temporary HP";
    token.appendChild(temporary);
  }
  const conditions = document.createElement("span");
  conditions.className = "combat-token-conditions";
  conditions.appendChild(combatConditionBadges(actor));
  token.appendChild(conditions);
  const label = document.createElement("span");
  label.className = `combat-token-label${combatNameplatesVisible ? "" : " visually-hidden"}`;
  label.textContent = actor.display_name;
  token.appendChild(label);
}

function appendCombatTokenGroup(layer, actor, targetActors) {
  const footprint = combatActorFootprint(actor);
  const anchorX = Number(footprint.anchor_x ?? actor.position.x);
  const anchorY = Number(footprint.anchor_y ?? actor.position.y);
  const width = Number(footprint.width_cells || 1);
  const height = Number(footprint.height_cells || 1);
  const occupied = footprint.occupied_cells || [{x: anchorX, y: anchorY}];
  const rectangular = occupied.length === width * height;
  const group = document.createElement("div");
  const interactionTargets = combatInteractionMode === "select_target" && targetActors.has(actor.entity_id);
  const selectedMapCandidate = combatCandidateById(combatInteractionDraft?.selected_candidate_id);
  const selectedMapTarget = Boolean(selectedMapCandidate?.target_ids?.includes(actor.entity_id));
  group.className = `combat-token-group team-index-${actor.team_index}${width === 1 && height === 1 ? " single-cell-footprint" : " multicell-footprint"}${rectangular ? " rectangular-footprint" : " irregular-footprint"}${targetActors.has(actor.entity_id) ? " legal-target-group" : ""}${selectedMapTarget ? " selected-target-group" : ""}`;
  if ((actor.conditions || []).some(row => row.condition_id === "condition:typed.mounted")) group.classList.add("mounted-rider");  // sits on top of its mount's token (combat/ext/mounts.py)
  group.dataset.actorId = actor.entity_id;
  group.dataset.footprintId = footprint.footprint_id || "footprint:legacy.1x1";
  group.dataset.footprintWidth = String(width);
  group.dataset.footprintHeight = String(height);
  group.dataset.occupiedCells = occupied.map(cell => `${cell.x},${cell.y}`).join(";");
  group.style.gridColumn = `${anchorX + 1} / span ${width}`;
  group.style.gridRow = `${anchorY + 1} / span ${height}`;
  group.style.setProperty("--footprint-columns", String(width));
  group.style.setProperty("--footprint-rows", String(height));
  group.style.setProperty("--irregular-token-width", `${82 / width}%`);
  group.style.setProperty("--irregular-token-height", `${82 / height}%`);

  const mask = document.createElement("span");
  mask.className = "combat-footprint-mask";
  mask.setAttribute("aria-hidden", "true");
  for (const cell of occupied) {
    const relativeX = Number(cell.x) - anchorX;
    const relativeY = Number(cell.y) - anchorY;
    const segment = document.createElement("i");
    segment.className = "combat-footprint-cell";
    segment.dataset.x = String(cell.x);
    segment.dataset.y = String(cell.y);
    segment.style.gridColumn = String(relativeX + 1);
    segment.style.gridRow = String(relativeY + 1);
    mask.appendChild(segment);
  }
  group.appendChild(mask);

  const token = document.createElement("button");
  token.type = "button";
  token.className = `combat-token team-index-${actor.team_index}${width > 1 || height > 1 ? " multicell-token" : ""}${rectangular ? "" : " irregular-token"}${actor.current_actor ? " active-token" : ""}${combatSelectedActorId === actor.entity_id ? " selected-token" : ""}${actor.active ? "" : " inactive-token"}${actor.owner_id ? " companion-token" : ""}`;
  token.dataset.actorId = actor.entity_id;
  token.dataset.gridX = String(anchorX);
  token.dataset.gridY = String(anchorY);
  token.dataset.gridCell = `${anchorX},${anchorY}`;
  token.dataset.footprintId = footprint.footprint_id || "footprint:legacy.1x1";
  token.dataset.footprintWidth = String(width);
  token.dataset.footprintHeight = String(height);
  token.dataset.footprintAuthority = footprint.mechanics_authoritative ? "authoritative" : "unsupported";
  token.dataset.occupiedCells = group.dataset.occupiedCells;
  token.dataset.mapTargetEligible = interactionTargets ? "true" : "false";
  const renderable = Boolean(footprint.mechanics_authoritative && footprint.in_bounds !== false && footprint.collision_free !== false);
  if (!renderable) {
    token.classList.add("unsupported-footprint");
    token.disabled = true;
  }
  const conditionText = actor.conditions?.length ? `; conditions ${actor.conditions.map(row => row.display_name).join(", ")}` : "; no conditions";
  const inspectionStates = [
    actor.current_actor ? "current turn" : null,
    combatSelectedActorId === actor.entity_id ? "selected for inspection" : null,
    actor.active ? "active" : "inactive"
  ].filter(Boolean).join(", ");
  const footprintText = width === 1 && height === 1
    ? "one square footprint"
    : `${width} by ${height} bounding footprint occupying ${occupied.length} squares`;
  const interactionText = interactionTargets ? "; eligible target for the current exact candidate family" : "";
  const accessible = `${actor.display_name}, Team ${actor.team_index + 1}, anchor ${anchorX}, ${anchorY}; ${footprintText}; ${inspectionStates}; HP ${actor.hit_points.current} of ${actor.hit_points.maximum}${actor.hit_points.temporary ? ` plus ${actor.hit_points.temporary} temporary` : ""}${conditionText}${interactionText}`;
  token.setAttribute("aria-label", accessible);
  token.setAttribute("aria-pressed", combatSelectedActorId === actor.entity_id ? "true" : "false");
  token.title = `${accessible} · ${combatControlLabel(actor.controller)}`;
  appendCombatTokenContent(token, actor);
  token.addEventListener("click", event => {
    event.stopPropagation();
    if (combatInteractionMode === "select_target" && interactionTargets) {
      chooseCombatMapTarget(actor.entity_id);
      return;
    }
    if (combatInteractionMode === "pan") return;
    selectCombatActor(actor.entity_id, token);
  });
  group.appendChild(token);
  layer.appendChild(group);
}

function renderCombatBoard() {
  const host = document.getElementById("combatBoard");
  clearNode(host);
  const battlefield = combatPresentation?.battlefield;
  if (!battlefield) return;
  host.style.setProperty("--board-columns", battlefield.width_squares);
  host.style.setProperty("--board-rows", battlefield.height_squares);
  host.style.setProperty("--board-aspect", `${battlefield.width_squares} / ${battlefield.height_squares}`);
  host.style.width = `${Math.round(combatViewportZoom * 100)}%`;
  host.classList.toggle("geometry-hidden", combatGeometryOverlayMode === "off");
  host.classList.toggle("geometry-full", combatGeometryOverlayMode === "full");
  document.getElementById("combatBoardLegend").textContent = `${battlefield.width_squares} × ${battlefield.height_squares} squares · ${battlefield.square_size_ft || 5} ft each`;
  renderCombatInteractionBar();
  const terrain = combatTerrainLookup();
  const interactionCandidates = combatInteractionDraftIsCurrent() ? combatInteractionCandidates() : [];
  const technicalCandidates = combatWorkspaceMode === "technical" && !combatIsHistorical() ? combatDecisionCandidates() : [];
  const boardCandidates = interactionCandidates.length ? interactionCandidates : technicalCandidates;
  const moveCells = new Set();
  const areaCenterCells = new Set();
  const targetActors = new Set();
  for (const candidate of boardCandidates) {
    if (candidate.area?.center) areaCenterCells.add(combatCellKey(candidate.area.center));
    else if (candidate.destination) moveCells.add(combatCellKey(candidate.destination));
    (candidate.target_ids || []).forEach(id => targetActors.add(id));
  }
  const selectedAreaCandidate = combatCandidateById(combatInteractionDraft?.selected_candidate_id || combatSelectedCandidateId);
  const areaPreviewCells = new Set((selectedAreaCandidate?.area?.affected_cells || []).map(combatCellKey));
  const targetCells = new Set();
  for (const actor of combatPresentation.actors || []) {
    if (!targetActors.has(actor.entity_id)) continue;
    for (const cell of combatActorFootprint(actor).occupied_cells || []) targetCells.add(combatCellKey(cell));
  }
  const zoneCells = new Set();
  for (const zone of combatPresentation.zones || []) {
    if (zone.active === false) continue;
    for (const cell of zone.affected_cells || []) zoneCells.add(combatCellKey(cell));
  }
  for (let y = 0; y < battlefield.height_squares; y += 1) {
    for (let x = 0; x < battlefield.width_squares; x += 1) {
      const key = `${x},${y}`;
      const cell = document.createElement("div");
      cell.className = "board-cell";
      cell.setAttribute("role", "gridcell");
      cell.dataset.x = String(x); cell.dataset.y = String(y); cell.tabIndex = -1;
      const region = terrain.get(key);
      if (region) {
        cell.classList.add(`terrain-${String(region.terrain_type).toLowerCase().replaceAll("_", "-")}`);
        if (String(region.region_id || "").startsWith("pillar.")) cell.classList.add("terrain-pillar");
        cell.title = `${region.terrain_type}: ${region.description}`;
      } else cell.title = `Open terrain (${x}, ${y})`;
      if (areaPreviewCells.has(key)) { cell.classList.add("area-preview-cell"); cell.title += " · exact server-issued affected area"; }
      if (areaCenterCells.has(key)) {
        cell.classList.add("legal-area-center");
        if (selectedAreaCandidate?.area?.center && combatCellKey(selectedAreaCandidate.area.center) === key) cell.classList.add("selected-area-center");
        const ownerAreaMode = combatInteractionMode === "select_area" && interactionCandidates.length;
        if (ownerAreaMode || technicalCandidates.length) {
          cell.tabIndex = 0; cell.setAttribute("role", "button");
          cell.dataset.mapAreaEligible = ownerAreaMode ? "true" : "false";
          cell.title += ownerAreaMode ? " · engine-issued legal area center" : " · legal area center";
          const choose = () => ownerAreaMode ? chooseCombatMapArea(x, y) : chooseCombatAreaTechnical(x, y);
          cell.addEventListener("click", choose);
          cell.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); } });
        }
      } else if (moveCells.has(key)) {
        cell.classList.add("legal-move");
        const selectedCandidate = combatCandidateById(combatInteractionDraft?.selected_candidate_id || combatSelectedCandidateId);
        if (selectedCandidate?.destination && combatCellKey(selectedCandidate.destination) === key) cell.classList.add("selected-move");
        const ownerDestinationMode = combatInteractionMode === "select_destination" && interactionCandidates.length;
        if (ownerDestinationMode || technicalCandidates.length) {
          cell.tabIndex = 0; cell.setAttribute("role", "button");
          cell.dataset.mapDestinationEligible = ownerDestinationMode ? "true" : "false";
          cell.title += ownerDestinationMode ? " · engine-generated legal destination" : " · legal movement destination";
          const choose = () => ownerDestinationMode ? chooseCombatMapDestination(x, y) : chooseCombatMove(x, y);
          cell.addEventListener("click", choose);
          cell.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); } });
        }
      }
      if (zoneCells.has(key)) { cell.classList.add("zone-cell"); cell.title += " · active zone"; }
      if (targetCells.has(key)) cell.classList.add("legal-target");
      host.appendChild(cell);
    }
  }
  const tokenLayer = document.createElement("div");
  tokenLayer.className = "combat-token-layer";
  tokenLayer.setAttribute("aria-label", "Combatant tokens positioned by authoritative grid coordinates");
  for (const actor of combatPresentation.actors || []) appendCombatTokenGroup(tokenLayer, actor, targetActors);
  host.appendChild(tokenLayer);
  requestAnimationFrame(positionCombatFloatingSheet);
}
function combatSheetButton(text, handler, className = "") {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = text;
  if (className) button.className = className;
  button.addEventListener("click", handler);
  return button;
}

function combatSheetVisual(actor) {
  const visual = document.createElement("span");
  visual.className = "combat-sheet-portrait";
  visual.textContent = actor.visual.initials;
  return visual;
}

function combatSheetSummarySection(actor) {
  const section = document.createElement("section");
  section.className = "combat-sheet-section combat-sheet-summary";
  const vitals = document.createElement("div");
  vitals.className = "combat-sheet-vitals";
  const rows = [
    ["HP", `${actor.hit_points.current} / ${actor.hit_points.maximum}${actor.hit_points.temporary ? ` +${actor.hit_points.temporary} temp` : ""}`],
    [actor.defenses?.[0]?.display_name || "Defense", String(actor.defenses?.[0]?.value ?? "—")],
    ["Speed", `${actor.speed_ft} ft`],
    ["Position", `${actor.position.x}, ${actor.position.y}`]
  ];
  for (const [label, value] of rows) {
    const item = document.createElement("div");
    const name = document.createElement("span"); name.textContent = label;
    const strong = document.createElement("strong"); strong.textContent = value;
    item.append(name, strong); vitals.appendChild(item);
  }
  section.appendChild(vitals);
  const economy = document.createElement("div"); economy.className = "combat-sheet-economy";
  for (const label of combatTurnPills(actor)) { const pill = document.createElement("span"); pill.textContent = label; economy.appendChild(pill); }
  section.appendChild(economy);
  const condition = document.createElement("p"); condition.className = "combat-sheet-condition-line";
  condition.textContent = actor.conditions?.length ? `Conditions: ${actor.conditions.map(row => row.display_name).join(", ")}` : "Conditions: None";
  section.appendChild(condition);
  return section;
}

function combatManualDecisionAllowedFor(actor) {
  return Boolean(
    !combatIsHistorical()
    && combatDecision?.manual_submit_allowed
    && combatDecision?.context?.active_actor_id === actor?.entity_id
    && !combatMatch?.state?.terminal_result
  );
}

function combatRenderChoiceDomains(host, candidate) {
  clearNode(host);
  host.dataset.choiceAuthorityStatus = candidate.choice_authority_status || "NOT_APPLICABLE";
  if (candidate.choice_authority_status === "GAP") {
    const gap = document.createElement("p"); gap.className = "combat-choice-authority-gap";
    gap.textContent = "Owner composition is blocked: this candidate's option semantics lack complete typed authority.";
    host.appendChild(gap); return;
  }
  for (const domain of candidate.choice_domains || []) {
    const field = document.createElement("fieldset"); field.className = "combat-choice-domain";
    const legend = document.createElement("legend"); legend.textContent = domain.display_name; field.appendChild(legend);
    const defaults = new Set(domain.default_option_ids || []);
    if (domain.selection_rule === "EXACT_SET") {
      for (const optionId of domain.option_ids || []) {
        const input = document.createElement("input"); input.type = "hidden"; input.value = optionId; input.dataset.combatChoiceOption = "true"; field.appendChild(input);
        const fixed = document.createElement("span"); fixed.className = "combat-choice-fixed"; fixed.textContent = combatHumanizeId(optionId); field.appendChild(fixed);
      }
    } else if (domain.selection_rule === "ZERO_OR_ONE" && (domain.option_ids || []).length === 1) {
      const optionId = domain.option_ids[0]; const label = document.createElement("label");
      const input = document.createElement("input"); input.type = "checkbox"; input.value = optionId; input.dataset.combatChoiceOption = "true"; input.checked = defaults.has(optionId);
      const cost = domain.option_costs?.[optionId];
      label.append(input, document.createTextNode(`${combatHumanizeId(optionId)}${cost ? ` · ${Object.entries(cost).map(([id,value]) => `${value} ${combatHumanizeId(id)}`).join(", ")}` : ""}`)); field.appendChild(label);
    } else {
      const name = `choice-${candidate.candidate_id}-${domain.domain_id}`.replace(/[^a-zA-Z0-9_-]/g, "-");
      if (domain.minimum_selections === 0 && !(domain.default_option_ids || []).length) {
        const label = document.createElement("label"); const input = document.createElement("input"); input.type = "radio"; input.name = name; input.value = ""; input.checked = true; input.dataset.combatChoiceNone = "true";
        label.append(input, document.createTextNode("No optional selection")); field.appendChild(label);
      }
      for (const [index, optionId] of (domain.option_ids || []).entries()) {
        const label = document.createElement("label"); const input = document.createElement("input"); input.type = "radio"; input.name = name; input.value = optionId; input.dataset.combatChoiceOption = "true";
        input.checked = defaults.has(optionId) || (!defaults.size && domain.minimum_selections > 0 && index === 0);
        label.append(input, document.createTextNode(combatHumanizeId(optionId))); field.appendChild(label);
      }
    }
    host.appendChild(field);
  }
}

function combatSelectedChoiceIds(host) {
  return [...host.querySelectorAll("[data-combat-choice-option]")]
    .filter(input => input.type === "hidden" || input.checked)
    .map(input => input.value);
}

function combatManualActionControl(candidates) {
  const control = document.createElement("div"); control.className = "combat-manual-action-control";
  control.dataset.candidateIds = candidates.map(row => row.candidate_id).join(";");
  const chooser = document.createElement("select");
  chooser.setAttribute("aria-label", `Choose legal form of ${candidates[0].display_name}`);
  for (const candidate of candidates) {
    const option = document.createElement("option"); option.value = candidate.candidate_id; option.textContent = combatCandidateLabel(candidate); option.selected = candidate.candidate_id === combatSelectedCandidateId; chooser.appendChild(option);
  }
  if (!chooser.value) chooser.value = candidates[0].candidate_id;
  const optionHost = document.createElement("div"); optionHost.className = "combat-manual-option-list";
  const selectedCandidate = () => candidates.find(row => row.candidate_id === chooser.value) || candidates[0];
  const buttonRow = document.createElement("div"); buttonRow.className = "combat-manual-button-row";
  const review = document.createElement("button"); review.type = "button"; review.className = "primary-action"; review.textContent = "Review Action"; review.dataset.combatReviewAction = "true";
  const renderOptions = (updateSelection = false) => {
    const candidate = selectedCandidate(); if (updateSelection) combatSelectedCandidateId = candidate.candidate_id;
    combatRenderChoiceDomains(optionHost, candidate); review.disabled = candidate.choice_authority_status === "GAP";
    if (updateSelection) renderCombatBoard();
  };
  chooser.addEventListener("change", () => { renderOptions(true); updateMapButton(); });
  review.addEventListener("click", () => { const candidate = selectedCandidate(); beginCombatIntent(candidateIntent(candidate, combatSelectedChoiceIds(optionHost))); });
  const mapButton = document.createElement("button"); mapButton.type = "button"; mapButton.className = "combat-map-choice-button";
  const updateMapButton = () => {
    const exactFamily = combatMapCandidatesForPreferred(candidates, chooser.value);
    const plan = combatMapCandidateKind(exactFamily);
    mapButton.hidden = !plan?.candidates.length;
    mapButton.disabled = !plan?.candidates.length;
    mapButton.textContent = plan?.steps?.length > 1
      ? "Choose Target & Destination on Map"
      : plan?.mode === "select_target"
        ? "Choose Target on Map"
        : plan?.mode === "select_area"
          ? "Choose Area on Map"
          : "Choose Destination on Map";
  };
  mapButton.addEventListener("click", () => {
    const exactFamily = combatMapCandidatesForPreferred(candidates, chooser.value);
    beginCombatMapSelection(exactFamily, chooser.value);
  });
  buttonRow.appendChild(mapButton);
  buttonRow.appendChild(review);
  if (candidates.length > 1 || candidates[0].destination || candidates[0].target_ids?.length || candidates[0].area?.center) control.appendChild(chooser);
  control.append(optionHost, buttonRow); renderOptions(); updateMapButton(); return control;
}
function combatSheetActionsSection(actor) {
  const section = document.createElement("section"); section.className = "combat-sheet-section combat-sheet-actions";
  const heading = document.createElement("h4"); heading.textContent = "Engine-generated actions"; section.appendChild(heading);
  const guidance = document.createElement("p"); guidance.className = "combat-manual-guidance";
  if (combatIsHistorical()) guidance.textContent = "Historical action definitions are read-only.";
  else if (combatDecision?.context?.active_actor_id !== actor.entity_id) guidance.textContent = "Inspecting this fighter does not make them the acting fighter. Only the current turn can submit an action.";
  else if (!combatDecision?.manual_submit_allowed) guidance.textContent = `${combatControlLabels[combatDecision?.control_mode] || combatDecision?.control_mode || "Automatic control"} owns this turn. Owner submission is disabled.`;
  else guidance.textContent = "Choose only from the exact candidates issued for this decision. Review is non-authoritative until Commit Action.";
  section.appendChild(guidance);
  const availability = new Map((actor.action_availability || []).map(row => [row.action_definition_id, row]));
  const candidatesById = new Map((combatDecision?.context?.legal_candidates || []).map(row => [row.candidate_id, row]));
  const list = document.createElement("div"); list.className = "combat-sheet-action-list";
  for (const definition of actor.action_definitions || []) {
    const current = availability.get(definition.action_definition_id);
    const card = document.createElement("article");
    card.className = `combat-sheet-action${current?.legal_now ? " legal" : " unavailable"}`;
    const title = document.createElement("strong"); title.textContent = definition.display_name;
    const meta = document.createElement("small"); meta.textContent = `${combatHumanizeId(definition.source_category)} · ${combatHumanizeId(definition.economy)}`;
    const summary = document.createElement("p");
    summary.textContent = definition.descriptive_summary || `${combatHumanizeId(definition.target_kind)}${definition.range_ft ? ` · ${definition.range_ft} ft` : definition.reach_ft ? ` · ${definition.reach_ft} ft reach` : ""}`;
    const status = document.createElement("span"); status.className = "combat-action-status";
    status.textContent = current?.legal_now
      ? `${current.candidate_ids.length} legal candidate${current.candidate_ids.length === 1 ? "" : "s"}`
      : (current?.disabled_reason_codes || ["not_available"]).map(combatHumanizeId).join(" · ");
    card.append(title, meta, summary, status);
    if (current?.legal_now && combatManualDecisionAllowedFor(actor)) {
      const candidates = (current.candidate_ids || []).map(id => candidatesById.get(id)).filter(Boolean);
      if (candidates.length) card.appendChild(combatManualActionControl(candidates));
    }
    list.appendChild(card);
  }
  if (!list.childElementCount) { const empty = document.createElement("p"); empty.textContent = "No typed action definitions were exposed for this combatant."; list.appendChild(empty); }
  section.appendChild(list);
  return section;
}

function combatSheetResourcesSection(actor) {
  const section = document.createElement("section"); section.className = "combat-sheet-section";
  const heading = document.createElement("h4"); heading.textContent = "Resources"; section.appendChild(heading);
  const list = document.createElement("div"); list.className = "combat-sheet-resource-list";
  for (const resource of actor.resources || []) {
    const row = document.createElement("div");
    const label = document.createElement("span"); label.textContent = resource.display_name;
    const value = document.createElement("strong"); value.textContent = `${resource.current} / ${resource.maximum}`;
    row.append(label, value); list.appendChild(row);
  }
  if (!list.childElementCount) { const empty = document.createElement("p"); empty.textContent = "No expendable combat resources."; list.appendChild(empty); }
  section.appendChild(list);
  return section;
}

function combatSheetCharacterSection(actor) {
  const section = document.createElement("section"); section.className = "combat-sheet-section";
  const heading = document.createElement("h4"); heading.textContent = "Controller"; section.appendChild(heading);
  const detail = document.createElement("dl"); detail.className = "combat-sheet-identity-list";
  const rows = [
    ["Controller", combatControlLabel(actor.controller)]
  ];
  for (const [term, value] of rows) { const dt = document.createElement("dt"); dt.textContent = term; const dd = document.createElement("dd"); dd.textContent = value; detail.append(dt, dd); }
  section.appendChild(detail);
  return section;
}

function combatFeedItemInvolvesActor(item, actorId) {
  const targets = Array.isArray(item.target_ids) ? item.target_ids : [];
  if (item.identity_scope === "SYSTEM" || (!item.actor_id && targets.length === 0)) return false;
  return item.actor_id === actorId || targets.includes(actorId);
}

function combatSheetHistorySection(actor) {
  const section = document.createElement("section"); section.className = "combat-sheet-section";
  const heading = document.createElement("h4"); heading.textContent = "Boundary history"; section.appendChild(heading);
  const status = document.createElement("p");
  status.textContent = combatPresentation.mode === "HISTORY" ? combatPresentation.boundary?.step_label : `Live after state version ${combatPresentation.state_version}`;
  section.appendChild(status);
  const list = document.createElement("ul");
  for (const item of (combatPresentation.feed || []).slice(-6)) {
    if (!combatFeedItemInvolvesActor(item, actor.entity_id)) continue;
    const li = document.createElement("li"); li.textContent = item.summary; list.appendChild(li);
  }
  if (!list.childElementCount) { const li = document.createElement("li"); li.textContent = "No actor-specific events in this boundary."; list.appendChild(li); }
  section.appendChild(list);
  return section;
}

function renderCombatSheetInto(host, actor, displayMode) {
  clearNode(host);
  host.dataset.actorId = actor.entity_id;
  host.dataset.displayMode = displayMode;
  host.dataset.mobileSheetState = combatMobileSheetState;
  const header = document.createElement("header"); header.className = "combat-sheet-header";
  const identity = document.createElement("div"); identity.className = "combat-sheet-identity";
  const copy = document.createElement("div");
  const team = document.createElement("span"); team.className = "combat-sheet-team-label"; team.textContent = `Team ${actor.team_index + 1} · ${actor.team_display_name}`;
  const name = document.createElement("h3"); name.textContent = actor.display_name;
  const summary = document.createElement("p");
  summary.textContent = combatControlLabel(actor.controller);
  copy.append(team, name, summary); identity.append(combatSheetVisual(actor), copy);
  const close = combatSheetButton("×", () => {
    if (displayMode === "pinned") combatPinnedActorId = null;
    else { combatSelectedActorId = null; combatFollowCurrentTurn = false; }
    renderCombatBoard(); renderCombatSheets(); renderCombatActors();
  }, "combat-sheet-close");
  close.setAttribute("aria-label", "Close Combat Sheet");
  const headerControls = document.createElement("div");
  headerControls.className = "combat-sheet-header-controls";
  const bottomSheet = combatUpdateSheetLayoutMode();
  if (bottomSheet && displayMode === "floating") {
    const stateOrder = ["collapsed", "medium", "expanded"];
    const toggle = combatSheetButton(
      combatMobileSheetState === "expanded" ? "Reduce" : "Expand",
      () => {
        const current = stateOrder.indexOf(combatMobileSheetState);
        combatMobileSheetState = stateOrder[(current + 1) % stateOrder.length];
        renderCombatSheets();
      },
      "combat-sheet-size-toggle"
    );
    toggle.setAttribute("aria-label", `Combat Sheet size: ${combatMobileSheetState}`);
    headerControls.appendChild(toggle);
  }
  headerControls.appendChild(close);
  header.append(identity, headerControls); host.appendChild(header);

  const expanded = displayMode === "pinned" || bottomSheet;
  if (expanded) {
    const tabs = document.createElement("div"); tabs.className = "combat-sheet-tabs"; tabs.setAttribute("role", "tablist");
    for (const sectionName of ["summary", "actions", "resources", "character", "history"]) {
      const button = document.createElement("button"); button.type = "button"; button.textContent = combatHumanizeId(sectionName); button.classList.toggle("active", combatExpandedSheetSection === sectionName);
      button.setAttribute("role", "tab"); button.setAttribute("aria-selected", combatExpandedSheetSection === sectionName ? "true" : "false");
      button.addEventListener("click", () => { combatExpandedSheetSection = sectionName; renderCombatSheets(); });
      tabs.appendChild(button);
    }
    host.appendChild(tabs);
  }
  const body = document.createElement("div"); body.className = "combat-sheet-body";
  const sectionName = expanded ? combatExpandedSheetSection : "summary";
  if (sectionName === "actions") body.appendChild(combatSheetActionsSection(actor));
  else if (sectionName === "resources") body.appendChild(combatSheetResourcesSection(actor));
  else if (sectionName === "character") body.appendChild(combatSheetCharacterSection(actor));
  else if (sectionName === "history") body.appendChild(combatSheetHistorySection(actor));
  else body.appendChild(combatSheetSummarySection(actor));
  host.appendChild(body);

  const actions = document.createElement("footer"); actions.className = "combat-sheet-footer";
  actions.appendChild(combatSheetButton("Center Token", () => centerCombatActor(actor.entity_id)));
  if (displayMode === "pinned") actions.appendChild(combatSheetButton("Unpin", () => { combatPinnedActorId = null; combatSelectedActorId = actor.entity_id; combatFollowCurrentTurn = false; renderCombatBoard(); renderCombatSheets(); renderCombatActors(); }));
  else if (!bottomSheet) actions.appendChild(combatSheetButton("Pin", () => { combatPinnedActorId = actor.entity_id; combatSelectedActorId = actor.entity_id; combatFollowCurrentTurn = false; combatExpandedSheetSection = "summary"; renderCombatBoard(); renderCombatSheets(); renderCombatActors(); }));
  host.appendChild(actions);
}

function renderCombatSheets() {
  const floating = document.getElementById("combatFloatingSheet");
  const pinned = document.getElementById("combatPinnedSheetPanel");
  const selected = combatProjectionActor(combatSelectedActorId);
  const pinnedActor = combatProjectionActor(combatPinnedActorId);
  if (pinnedActor) {
    pinned.hidden = false;
    renderCombatSheetInto(pinned, pinnedActor, "pinned");
    floating.hidden = true;
    document.getElementById("combatSheetConnector").hidden = true;
  } else {
    pinned.hidden = true;
    clearNode(pinned);
    if (selected) {
      floating.hidden = false;
      renderCombatSheetInto(floating, selected, "floating");
      requestAnimationFrame(positionCombatFloatingSheet);
    } else {
      floating.hidden = true;
      document.getElementById("combatSheetConnector").hidden = true;
    }
  }
}

function positionCombatFloatingSheet() {
  const sheet = document.getElementById("combatFloatingSheet");
  const viewport = document.getElementById("combatBattlefieldViewport");
  if (!sheet || sheet.hidden || !combatSelectedActorId || combatUpdateSheetLayoutMode()) {
    sheet?.style.removeProperty("left");
    sheet?.style.removeProperty("top");
    sheet?.style.removeProperty("width");
    document.getElementById("combatSheetConnector").hidden = true;
    return;
  }
  const token = document.querySelector(`.combat-token[data-actor-id="${CSS.escape(combatSelectedActorId)}"]`);
  if (!token) return;
  const viewportRect = viewport.getBoundingClientRect();
  const tokenRect = token.getBoundingClientRect();
  const width = Math.min(420, Math.max(320, viewportRect.width * .42));
  sheet.style.width = `${width}px`;
  const measured = sheet.getBoundingClientRect();
  const gap = 18;
  const tokenCenterX = tokenRect.left - viewportRect.left + viewport.scrollLeft + tokenRect.width / 2;
  const tokenCenterY = tokenRect.top - viewportRect.top + viewport.scrollTop + tokenRect.height / 2;
  const viewportLeft = viewport.scrollLeft;
  const viewportTop = viewport.scrollTop;
  const viewportRight = viewportLeft + viewport.clientWidth;
  const viewportBottom = viewportTop + viewport.clientHeight;
  let left = tokenCenterX + tokenRect.width / 2 + gap;
  if (left + measured.width > viewportRight - 8) left = tokenCenterX - tokenRect.width / 2 - measured.width - gap;
  left = Math.max(viewportLeft + 8, Math.min(left, viewportRight - measured.width - 8));
  let top = tokenCenterY - measured.height / 2;
  top = Math.max(viewportTop + 8, Math.min(top, viewportBottom - measured.height - 8));
  sheet.style.left = `${left}px`;
  sheet.style.top = `${top}px`;
  const connector = document.getElementById("combatSheetConnector");
  const targetX = left > tokenCenterX ? left : left + measured.width;
  const targetY = Math.max(top + 24, Math.min(tokenCenterY, top + measured.height - 24));
  const dx = targetX - tokenCenterX;
  const dy = targetY - tokenCenterY;
  connector.hidden = false;
  connector.style.left = `${tokenCenterX}px`;
  connector.style.top = `${tokenCenterY}px`;
  connector.style.width = `${Math.hypot(dx, dy)}px`;
  connector.style.transform = `rotate(${Math.atan2(dy, dx)}rad)`;
}

function selectCombatActor(actorId, sourceElement = null) {
  if (!combatProjectionActor(actorId)) return;
  const restoreTokenFocus = Boolean(
    sourceElement
    && sourceElement.matches?.(".combat-token")
    && document.activeElement === sourceElement
  );
  combatSelectedActorId = actorId;
  combatFollowCurrentTurn = false;
  if (combatUsesBottomSheet() && combatMobileSheetState === "collapsed") combatMobileSheetState = "medium";
  renderCombatActors();
  renderCombatBoard();
  renderCombatSheets();
  if (restoreTokenFocus) {
    const replacement = document.querySelector(
      `.combat-token[data-actor-id="${CSS.escape(actorId)}"]`
    );
    replacement?.focus({preventScroll: true});
  } else if (sourceElement?.isConnected) {
    sourceElement.focus({preventScroll: true});
  }
}

function centerCombatActor(actorId) {
  const token = document.querySelector(`.combat-token[data-actor-id="${CSS.escape(actorId)}"]`);
  token?.scrollIntoView({behavior: "smooth", block: "center", inline: "center"});
}

async function refreshCombatDecision() {
  if (combatIsHistorical()) {
    combatDecision = null;
    document.getElementById("combatDecisionStatus").textContent = "Historical view is read-only. Return to Live to submit an action.";
    clearNode(document.getElementById("combatActionGroups"));
    renderCombatBoard();
    return;
  }
  if (!combatMatch || combatMatch.state.terminal_result) {
    combatDecision = null;
    document.getElementById("combatDecisionStatus").textContent = "The match is complete.";
    clearNode(document.getElementById("combatActionGroups"));
    renderCombatBoard();
    return;
  }
  const matchId = combatMatch.match_id, epoch = combatExecutionEpoch;
  const isCurrent = () => epoch === combatExecutionEpoch && combatMatch?.match_id === matchId;
  try {
    const decision = await api(`/api/combat/matches/${combatId(matchId)}/decision`);
    if (!isCurrent()) return;
    combatDecision = decision;
    if (combatInteractionDraft && !combatInteractionDraftIsCurrent()) cancelCombatMapSelection("The map choice became stale when combat authority advanced.", false);
    if (combatPendingIntentDraft && !combatPendingIntentDraftIsCurrent()) cancelCombatPendingIntent("The pending manual action was canceled because combat authority advanced or the controller changed.");
    if (!combatDecision.context.legal_candidates.some(row => row.candidate_id === combatSelectedCandidateId)) combatSelectedCandidateId = null;
    const manualState = combatDecision.manual_submit_allowed ? "owner action available" : "automatic controller owns turn";
    document.getElementById("combatDecisionStatus").textContent = `${combatActorName(combatDecision.context.active_actor_id)} · ${combatDecision.control_mode.replaceAll("_", " ")} · ${combatDecision.context.legal_candidates.length} legal candidates · ${manualState}`;
    renderCombatActions(); renderCombatBoard(); renderCombatSheets();
  } catch (error) { if (isCurrent()) combatError(error); }
}

function candidateIntent(candidate, optionIds = []) {
  return {
    decision_id: candidate.decision_id,
    state_version: candidate.state_version,
    candidate_id: candidate.candidate_id,
    actor_id: candidate.actor_id,
    target_ids: candidate.target_ids || [],
    destination: candidate.destination,
    option_ids: optionIds
  };
}

function combatCandidateLabel(candidate) {
  const parts = [];
  if (candidate.target_ids?.length) parts.push(`Target ${candidate.target_ids.map(combatActorName).join(", ")}`);
  if (candidate.area?.center) parts.push(`Area ${candidate.area.center.x}, ${candidate.area.center.y} · ${candidate.area.affected_cells?.length || 0} cells`);
  else if (candidate.destination) parts.push(`Destination ${candidate.destination.x}, ${candidate.destination.y}`);
  if (candidate.movement_cost_ft) parts.push(`${candidate.movement_cost_ft} ft movement`);
  const mode = candidate.metadata?.command_mode || candidate.metadata?.mode || candidate.metadata?.target_mode || candidate.metadata?.profile;
  if (mode) parts.push(combatHumanizeId(mode));
  if (candidate.option_ids?.length) parts.push(candidate.option_ids.map(combatHumanizeId).join(" + "));
  return parts.length ? parts.join(" · ") : "No target required";
}

function renderCombatActions() {
  const host = document.getElementById("combatActionGroups"); clearNode(host);
  if (!combatDecision?.context?.legal_candidates?.length) return;
  const kindGroups = new Map();
  for (const candidate of combatDecision.context.legal_candidates) {
    const kind = candidate.kind;
    if (!kindGroups.has(kind)) kindGroups.set(kind, new Map());
    const familyKey = `${candidate.source_definition_id || candidate.display_name}|${candidate.display_name}`;
    const family = kindGroups.get(kind);
    if (!family.has(familyKey)) family.set(familyKey, []);
    family.get(familyKey).push(candidate);
  }
  for (const [kind, families] of kindGroups) {
    const group = document.createElement("section"); group.className = "action-group";
    const heading = document.createElement("h4"); heading.textContent = combatHumanizeId(kind);
    const grid = document.createElement("div"); grid.className = "action-card-grid";
    for (const candidates of families.values()) {
      const card = document.createElement("div"); card.className = "action-card";
      const title = document.createElement("strong"); title.textContent = candidates[0].display_name;
      const summary = document.createElement("div"); summary.className = "action-meta";
      summary.textContent = candidates.length > 1 ? `${candidates.length} legal target, mode, or destination choices` : combatCandidateLabel(candidates[0]);
      const chooserLabel = document.createElement("label"); chooserLabel.className = "action-choice-label"; chooserLabel.textContent = kind === "MOVE" ? "Choose destination" : "Choose target or mode";
      const chooser = document.createElement("select"); chooser.setAttribute("aria-label", `${chooserLabel.textContent} for ${candidates[0].display_name}`);
      for (const candidate of candidates) {
        const option = document.createElement("option");
        option.value = candidate.candidate_id;
        option.textContent = combatCandidateLabel(candidate);
        if (candidate.candidate_id === combatSelectedCandidateId) option.selected = true;
        chooser.appendChild(option);
      }
      if (!candidates.some(candidate => candidate.candidate_id === chooser.value)) chooser.value = candidates[0].candidate_id;
      const options = document.createElement("div"); options.className = "action-options";
      const choose = document.createElement("button"); choose.type = "button"; choose.className = "primary-action"; choose.textContent = kind === "MOVE" ? "Confirm Movement" : "Confirm Choice";
      const selectedCandidate = () => candidates.find(candidate => candidate.candidate_id === chooser.value) || candidates[0];
      const renderOptions = (updateSelection = false) => {
        clearNode(options);
        const candidate = selectedCandidate();
        if (updateSelection) combatSelectedCandidateId = candidate.candidate_id;
        combatRenderChoiceDomains(options, candidate);
        choose.disabled = candidate.choice_authority_status === "GAP";
        if (updateSelection) renderCombatBoard();
      };
      chooser.addEventListener("change", () => renderOptions(true));
      choose.addEventListener("click", () => {
        const candidate = selectedCandidate();
        const optionIds = combatSelectedChoiceIds(options);
        beginCombatIntent(candidateIntent(candidate, optionIds));
      });
      card.append(title, summary);
      if (candidates.length > 1 || candidates[0].destination || candidates[0].target_ids?.length) {
        chooserLabel.appendChild(chooser); card.appendChild(chooserLabel);
      }
      card.append(options, choose); grid.appendChild(card);
      renderOptions();
    }
    group.append(heading, grid); host.appendChild(group);
  }
}

function chooseCombatAreaTechnical(x, y) {
  if (combatIsHistorical()) return;
  const candidate = combatDecision?.context?.legal_candidates?.find(row => row.area?.center?.x === x && row.area?.center?.y === y);
  if (!candidate) return;
  combatSelectedCandidateId = candidate.candidate_id;
  document.getElementById("combatDecisionStatus").textContent = `Selected exact server-issued area centered at ${x}, ${y}. Confirm it in the action card.`;
  renderCombatActions(); renderCombatBoard();
  document.getElementById("combatActionGroups").scrollIntoView({behavior: "smooth", block: "start"});
}

function chooseCombatMove(x, y) {
  if (combatIsHistorical()) return;
  const candidate = combatDecision?.context?.legal_candidates?.find(row => row.kind === "MOVE" && row.destination?.x === x && row.destination?.y === y);
  if (!candidate) return;
  combatSelectedCandidateId = candidate.candidate_id;
  document.getElementById("combatDecisionStatus").textContent = `Selected movement destination ${x}, ${y}. Confirm it in the Movement card.`;
  renderCombatActions(); renderCombatBoard();
  document.getElementById("combatActionGroups").scrollIntoView({behavior: "smooth", block: "start"});
}

function closeCombatDialog(id) {
  const dialog = document.getElementById(id);
  if (dialog?.open) dialog.close();
}

function cancelCombatPendingIntent(message = null) {
  combatPendingIntentDraft = null;
  resetCombatInteractionState();
  document.getElementById("combatReactionPrompt").hidden = true;
  closeCombatDialog("combatReactionDialog");
  closeCombatDialog("combatIntentReviewDialog");
  if (message) document.getElementById("combatDecisionStatus").textContent = message;
  renderCombatBoard();
  renderCombatSheets();
}

async function beginCombatIntent(intent) {
  if (combatIsHistorical()) {
    combatSetDiagnostic("Historical view is read-only. Return to Live before submitting an action.");
    return;
  }
  if (!combatDecision?.manual_submit_allowed || combatDecision.context.active_actor_id !== intent.actor_id) {
    combatSetDiagnostic("The active fighter's assigned controller does not accept an owner-submitted intent at this boundary.");
    return;
  }
  resetCombatInteractionState();
  combatPendingIntentDraft = {
    schema: "TianxiaCombatPendingIntentDraft.v1",
    intent,
    reaction_decisions: [],
    reaction_trace: [],
    created_for_match_id: combatMatch.match_id,
    created_for_decision_id: combatDecision.context.decision_id,
    created_for_state_version: combatDecision.context.state_version,
    created_for_actor_id: combatDecision.context.active_actor_id,
    created_for_controller_mode: combatDecision.control_mode,
    preview: null
  };
  combatSetInteractionMode("review");
  document.getElementById("combatReactionPrompt").hidden = true;
  await continueCombatPreview();
}

function renderCombatIntentReview(preview) {
  if (!combatPendingIntentDraft) return;
  combatPendingIntentDraft.preview = preview;
  const candidate = combatDecision?.context?.legal_candidates?.find(row => row.candidate_id === combatPendingIntentDraft.intent.candidate_id);
  document.getElementById("combatIntentReviewTitle").textContent = candidate?.display_name || "Review action";
  document.getElementById("combatIntentReviewSummary").textContent = "This is a deterministic preview. No HP, resources, positions, conditions, action economy, journal, or replay state changes until Commit Action.";
  const body = document.getElementById("combatIntentReviewBody"); clearNode(body);
  const identity = document.createElement("dl"); identity.className = "combat-sheet-identity-list";
  const rows = [
    ["Actor", combatActorName(combatPendingIntentDraft.intent.actor_id)],
    ["Action", candidate?.display_name || combatPendingIntentDraft.intent.candidate_id],
    ["Candidate ID", combatPendingIntentDraft.intent.candidate_id],
    ["Decision", `${combatPendingIntentDraft.intent.decision_id} · state ${combatPendingIntentDraft.intent.state_version}`],
    ["Target", combatPendingIntentDraft.intent.target_ids?.length ? combatPendingIntentDraft.intent.target_ids.map(combatActorName).join(", ") : "None"],
    ["Destination", combatPendingIntentDraft.intent.destination ? `${combatPendingIntentDraft.intent.destination.x}, ${combatPendingIntentDraft.intent.destination.y}` : "None"],
    ["Movement", candidate?.canonical_path?.length ? `${candidate.movement_cost_ft || 0} ft · ${candidate.canonical_path.length} exact path cells` : "None"],
    ["Area", candidate?.area?.center ? `center ${candidate.area.center.x}, ${candidate.area.center.y} · radius ${candidate.area.radius_cells} cells · ${candidate.area.affected_cells?.length || 0} affected cells` : "None"],
    ["Options", combatPendingIntentDraft.intent.option_ids?.length ? combatPendingIntentDraft.intent.option_ids.map(combatHumanizeId).join(", ") : "None"],
    ["Reaction decisions", `${combatPendingIntentDraft.reaction_decisions.length}`],
    ["State", `${preview.pre_state_version} → ${preview.post_state_version}`],
    ["Preview seal", preview.preview_id]
  ];
  for (const [term, value] of rows) { const dt = document.createElement("dt"); dt.textContent = term; const dd = document.createElement("dd"); dd.textContent = value; identity.append(dt, dd); }
  body.appendChild(identity);
  if (candidate?.choice_domains?.length) {
    const choiceHeading = document.createElement("h4"); choiceHeading.textContent = "Typed action choices"; body.appendChild(choiceHeading);
    const choiceList = document.createElement("ul"); choiceList.className = "combat-preview-choice-list";
    const selected = new Set(combatPendingIntentDraft.intent.option_ids || []);
    for (const domain of candidate.choice_domains) {
      const item = document.createElement("li");
      const chosen = (domain.option_ids || []).filter(id => selected.has(id));
      const costs = chosen.flatMap(id => Object.entries(domain.option_costs?.[id] || {}).map(([resource, amount]) => `${amount} ${combatHumanizeId(resource)}`));
      item.textContent = `${domain.display_name} · ${domain.selection_rule} · ${chosen.length ? chosen.map(combatHumanizeId).join(", ") : "none"}${costs.length ? ` · cost ${costs.join(", ")}` : ""}`;
      choiceList.appendChild(item);
    }
    body.appendChild(choiceList);
  }
  if (preview.resolved_reactions?.length) {
    const reactionHeading = document.createElement("h4"); reactionHeading.textContent = "Resolved controller reactions"; body.appendChild(reactionHeading);
    const reactionList = document.createElement("ul"); reactionList.className = "combat-preview-reaction-list";
    for (const reaction of preview.resolved_reactions) { const item = document.createElement("li"); item.textContent = `${combatActorName(reaction.reactor_id)} · ${combatHumanizeId(reaction.reaction_source_id)} · ${reaction.selection}${reaction.spend ? ` · spend ${reaction.spend}` : ""}${reaction.option_ids?.length ? ` · ${reaction.option_ids.map(combatHumanizeId).join(", ")}` : ""}`; reactionList.appendChild(item); }
    body.appendChild(reactionList);
  }
  const eventHeading = document.createElement("h4"); eventHeading.textContent = "Previewed committed events"; body.appendChild(eventHeading);
  const events = document.createElement("ol"); events.className = "combat-preview-event-list";
  for (const event of preview.events || []) {
    const item = document.createElement("li");
    const label = document.createElement("strong"); label.textContent = combatHumanizeId(event.event_type);
    const detail = document.createElement("span");
    const eventTargets = event.target_ids || (event.target_id ? [event.target_id] : []);
    const names = [event.actor_id, ...eventTargets].filter(Boolean).map(combatActorName);
    const payload = event.payload || {};
    const facts = [
      payload.hp_damage !== undefined ? `${payload.hp_damage} HP damage` : null,
      payload.remaining_hp !== undefined ? `${payload.remaining_hp} HP remains` : null,
      payload.amount !== undefined ? `amount ${payload.amount}` : null,
      payload.spend !== undefined && payload.spend ? `spend ${payload.spend}` : null,
      payload.pending_before !== undefined ? `${payload.pending_before} → ${payload.pending_after}` : null,
      payload.destination ? `to ${payload.destination.x}, ${payload.destination.y}` : null
    ].filter(Boolean);
    detail.textContent = [names.length ? names.join(" → ") : `event ${event.sequence ?? ""}`.trim(), ...facts].filter(Boolean).join(" · ");
    item.append(label, detail); events.appendChild(item);
  }
  if (!events.childElementCount) { const item = document.createElement("li"); item.textContent = "No journal events were produced by this preview."; events.appendChild(item); }
  body.appendChild(events);
  const dialog = document.getElementById("combatIntentReviewDialog");
  if (!dialog.open) dialog.showModal();
  document.getElementById("combatIntentCommit").focus();
}

async function continueCombatPreview() {
  if (!combatPendingIntentDraft || !combatMatch) return;
  if (!combatPendingIntentDraftIsCurrent()) {
    cancelCombatPendingIntent("The pending action became stale before preview. No combat state changed.");
    await refreshCombatDecision();
    return;
  }
  try {
    const preview = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/preview`, {
      method: "POST",
      body: JSON.stringify({intent: combatPendingIntentDraft.intent, reaction_decisions: combatPendingIntentDraft.reaction_decisions})
    });
    if (preview.status === "REACTION_REQUIRED") {
      combatPendingIntentDraft.reaction_context = preview.reaction_context;
      combatPendingIntentDraft.reaction_context_fingerprint = preview.reaction_context_fingerprint || null;
      combatPendingIntentDraft.resolved_reactions_before_prompt = preview.resolved_reactions_before_prompt || [];
      renderCombatReaction(preview);
      return;
    }
    renderCombatIntentReview(preview);
  } catch (error) {
    cancelCombatPendingIntent("The pending action was rejected or became stale. Refresh the current decision.");
    combatError(error);
    await refreshCombatDecision();
  }
}

async function commitCombatPendingIntent() {
  const draft = combatPendingIntentDraft;
  if (!draft?.preview || !combatMatch) return;
  if (!combatPendingIntentDraftIsCurrent()) {
    cancelCombatPendingIntent("The checked preview became stale before commit. No combat state changed.");
    await refreshCombatDecision();
    return;
  }
  const button = document.getElementById("combatIntentCommit"); button.disabled = true;
  try {
    const committed = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/intent`, {
      method: "POST",
      body: JSON.stringify({intent: draft.intent, reaction_decisions: draft.reaction_decisions, preview_id: draft.preview.preview_id})
    });
    combatMatch = committed.match;
    cancelCombatPendingIntent();
    await loadCombatHistory(combatMatch.match_id);
    renderCombatMatch(); await refreshCombatDecision(); await loadCombatMatches();
  } catch (error) {
    cancelCombatPendingIntent("The checked preview could not be committed. Refresh the decision and try again.");
    combatError(error);
    await refreshCombatDecision();
  } finally { button.disabled = false; }
}

function renderCombatReaction(preview) {
  const context = preview.reaction_context;
  closeCombatDialog("combatIntentReviewDialog");
  const panel = document.getElementById("combatReactionPrompt"); panel.hidden = false;
  const controller = preview.reaction_controller_mode ? ` Controller: ${combatControlLabels[preview.reaction_controller_mode] || preview.reaction_controller_mode}.` : "";
  const step = preview.reaction_step_number || (combatPendingIntentDraft.reaction_decisions.length + 1);
  const prior = preview.resolved_reactions_before_prompt?.length || 0;
  document.getElementById("combatReactionSummary").textContent = `Reaction step ${step}. ${combatActorName(context.reactor_id)} may use ${combatHumanizeId(context.reaction_source_id)}.${controller} ${context.pending_damage !== null ? `Pending damage: ${context.pending_damage}.` : ""} ${prior ? `${prior} earlier reaction decision${prior === 1 ? "" : "s"} resolved in this preview.` : ""}`;
  document.getElementById("combatReactionSuggestion").textContent = pretty(preview.local_suggestion);
  const spendLabel = document.getElementById("combatReactionSpendLabel");
  const spendSelect = document.getElementById("combatReactionSpend"); clearNode(spendSelect);
  spendLabel.hidden = !context.spend_options?.length;
  for (const value of context.spend_options || []) { const option = document.createElement("option"); option.value = String(value); option.textContent = String(value); spendSelect.appendChild(option); }
  const options = document.getElementById("combatReactionOptions"); clearNode(options); options.hidden = !context.legal_option_ids?.length;
  const suggested = new Set(preview.local_suggestion?.decision?.option_ids || []);
  for (const optionId of context.legal_option_ids || []) { const label = document.createElement("label"); const input = document.createElement("input"); input.type = "checkbox"; input.value = optionId; input.dataset.combatReactionOption = "true"; input.checked = suggested.has(optionId); label.append(input, document.createTextNode(combatHumanizeId(optionId))); options.appendChild(label); }
  const dialog = document.getElementById("combatReactionDialog"); if (!dialog.open) dialog.showModal(); document.getElementById("combatReactionUse").focus();
}
async function submitCombatReaction(selection) {
  if (!combatPendingIntentDraft?.reaction_context) return;
  if (!combatPendingIntentDraftIsCurrent()) {
    cancelCombatPendingIntent("The reaction window became stale. No combat state changed.");
    await refreshCombatDecision();
    return;
  }
  const context = combatPendingIntentDraft.reaction_context;
  const optionIds = selection === "USE"
    ? [...document.querySelectorAll("#combatReactionOptions [data-combat-reaction-option]:checked")].map(row => row.value)
    : [];
  combatPendingIntentDraft.reaction_trace.push({
    reaction_step_number: combatPendingIntentDraft.reaction_decisions.length + 1,
    context_fingerprint: combatPendingIntentDraft.reaction_context_fingerprint || null,
    checkpoint: context.checkpoint,
    reactor_id: context.reactor_id,
    reaction_source_id: context.reaction_source_id,
    selection
  });
  combatPendingIntentDraft.reaction_decisions.push({
    checkpoint: context.checkpoint,
    reactor_id: context.reactor_id,
    reaction_source_id: context.reaction_source_id,
    selection,
    spend: selection === "USE" && context.spend_options?.length ? Number(document.getElementById("combatReactionSpend").value) : 0,
    option_ids: optionIds
  });
  delete combatPendingIntentDraft.reaction_context;
  document.getElementById("combatReactionPrompt").hidden = true;
  closeCombatDialog("combatReactionDialog");
  await continueCombatPreview();
}
document.getElementById("combatReactionUse").onclick = () => submitCombatReaction("USE");
document.getElementById("combatReactionDecline").onclick = () => submitCombatReaction("DECLINE");
document.getElementById("combatIntentCommit").onclick = commitCombatPendingIntent;
document.getElementById("combatIntentCancel").onclick = () => cancelCombatPendingIntent("Manual action canceled. No combat state changed.");
document.getElementById("combatIntentReviewClose").onclick = () => cancelCombatPendingIntent("Manual action canceled. No combat state changed.");
document.getElementById("combatReactionDialogClose").onclick = () => cancelCombatPendingIntent("Pending action canceled at the reaction window. No combat state changed.");
for (const dialogId of ["combatIntentReviewDialog", "combatReactionDialog"]) {
  document.getElementById(dialogId).addEventListener("cancel", event => {
    event.preventDefault();
    cancelCombatPendingIntent("Manual action canceled. No combat state changed.");
  });
}

document.getElementById("combatRefreshDecision").onclick = refreshCombatDecision;

document.getElementById("combatHistorySlider").oninput = event => setCombatHistoryIndex(event.target.value);
document.getElementById("combatHistoryJump").onchange = event => setCombatHistoryIndex(event.target.value);
document.getElementById("combatHistoryPrevious").onclick = () => {
  const current = combatHistoryIndex === null ? (combatHistory?.boundaries?.length || 1) - 1 : combatHistoryIndex;
  setCombatHistoryIndex(current - 1);
};
document.getElementById("combatHistoryNext").onclick = () => {
  const current = combatHistoryIndex === null ? (combatHistory?.boundaries?.length || 1) - 1 : combatHistoryIndex;
  setCombatHistoryIndex(current + 1);
};
document.getElementById("combatReturnLive").onclick = returnCombatLive;
document.getElementById("combatHistoryPanel").addEventListener("keydown", event => {
  if (event.target.matches("select, input")) return;
  if (event.key === "ArrowLeft") { event.preventDefault(); document.getElementById("combatHistoryPrevious").click(); }
  if (event.key === "ArrowRight") { event.preventDefault(); document.getElementById("combatHistoryNext").click(); }
});

document.getElementById("combatPause").onclick = async () => {
  if (!combatMatch || combatIsHistorical()) return; combatAutoRunning = false;
  try {
    combatMatch = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/pause`, {method: "POST", body: "{}"});
    combatPresentation = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/presentation`);
    renderCombatMatch();
  }
  catch (error) { combatError(error); }
};

document.getElementById("combatResume").onclick = async () => {
  if (!combatMatch || combatIsHistorical()) return;
  try {
    combatMatch = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/resume`, {method: "POST", body: "{}"});
    combatPresentation = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/presentation`);
    renderCombatMatch(); await refreshCombatDecision();
  }
  catch (error) { combatError(error); }
};

document.getElementById("combatSnapshot").onclick = async () => {
  if (!combatMatch || combatIsHistorical()) return;
  try { combatSetDiagnostic(await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/snapshot`, {method: "POST", body: "{}"})); }
  catch (error) { combatError(error); }
};

document.getElementById("combatSuggest").onclick = async () => {
  if (!combatMatch || combatIsHistorical()) return;
  try {
    const suggestion = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/suggest`, {method: "POST", body: "{}"});
    const record = suggestion.record;
    const selected = combatDecision?.context?.legal_candidates?.find(row => row.candidate_id === suggestion.intent.candidate_id);
    const box = document.getElementById("combatSuggestion"); clearNode(box);
    const summary = document.createElement("p"); summary.textContent = `${selected?.display_name || record.selected_candidate_id}: ${record.explanation}`;
    const components = document.createElement("p");
    const score = record.scored_alternatives?.find(row => row.candidate_id === record.selected_candidate_id);
    components.textContent = (score?.components || []).filter(row => row.value !== 0).slice(0, 5).map(row => `${row.component} ${row.value >= 0 ? "+" : ""}${row.value}`).join(" · ");
    const accept = document.createElement("button"); accept.type = "button"; accept.className = "primary-action"; accept.textContent = "Accept Suggestion";
    accept.addEventListener("click", () => beginCombatIntent({
      decision_id: suggestion.intent.decision_id,
      state_version: suggestion.intent.state_version,
      candidate_id: suggestion.intent.candidate_id,
      actor_id: suggestion.intent.actor_id,
      target_ids: suggestion.intent.target_ids || [],
      destination: suggestion.intent.destination || null,
      option_ids: suggestion.intent.option_ids || []
    }));
    box.append(summary, components, accept);
    document.getElementById("combatControllerTechnical").textContent = pretty(suggestion);
  } catch (error) { combatError(error); }
};

function combatDraftBlocksAutomaticExecution() {
  if (!combatPendingIntentDraft && !combatInteractionDraft) return false;
  document.getElementById("combatAutoStatus").textContent = "Cancel or complete the current non-authoritative manual draft before automatic execution.";
  document.getElementById("combatAutoStatus").classList.add("error");
  return true;
}

async function runOneLocalStep(executionEpoch = combatExecutionEpoch) {
  if (!combatMatch || combatIsHistorical() || combatHistoryTransitionPending || executionEpoch !== combatExecutionEpoch || combatDraftBlocksAutomaticExecution()) {
    return {status: "HISTORY_SELECTED"};
  }
  const currentActor = combatActorName(combatMatch?.state?.current_actor_id);
  const matchId = combatMatch.match_id;
  const autoStatus = document.getElementById("combatAutoStatus");
  autoStatus.textContent = `${currentActor} is choosing an action…`;
  autoStatus.classList.remove("error");
  const result = await api(`/api/combat/matches/${combatId(matchId)}/auto-step`, {method: "POST", body: "{}"});
  if (!combatMatch || combatMatch.match_id !== matchId) return {status: "FIGHT_CLOSED"};
  if (result.match) combatMatch = result.match;
  const historySelectedDuringStep = combatIsHistorical() || combatHistoryTransitionPending || executionEpoch !== combatExecutionEpoch;
  if (result.match && !historySelectedDuringStep) {
    await loadCombatHistory(combatMatch.match_id);
    renderCombatMatch();
    await refreshCombatDecision();
  }
  if (historySelectedDuringStep) {
    autoStatus.textContent = "Automatic execution stopped. The selected historical boundary remains active.";
  } else if (result.status === "COMMITTED") {
    const provider = result.provider?.model ? `API AI (${result.provider.model})` : "Local AI";
    autoStatus.textContent = `${provider} completed ${currentActor}'s decision.`;
  } else {
    autoStatus.textContent = `${combatActorName(result.actor_id)} is set to ${combatControlLabels[result.control_mode] || combatHumanizeId(result.control_mode)}. Automatic combat paused.`;
  }
  document.getElementById("combatControllerTechnical").textContent = pretty(result.record || result);
  return result;
}

function runTrackedCombatAutoStep(executionEpoch) {
  const promise = runOneLocalStep(executionEpoch);
  combatAutoStepPromise = promise;
  return promise.finally(() => {
    if (combatAutoStepPromise === promise) combatAutoStepPromise = null;
  });
}

document.getElementById("combatLocalStep").onclick = async () => {
  if (!combatMatch || combatIsHistorical() || combatHistoryTransitionPending || combatAutoStepPromise || combatDraftBlocksAutomaticExecution()) return;
  const executionEpoch = combatExecutionEpoch;
  try { await runTrackedCombatAutoStep(executionEpoch); } catch (error) { combatError(error); }
};

document.getElementById("combatLocalRun").onclick = async () => {
  if (!combatMatch || combatAutoRunning || combatIsHistorical() || combatHistoryTransitionPending || combatDraftBlocksAutomaticExecution()) return;
  combatAutoRunning = true;
  const executionEpoch = combatExecutionEpoch;
  const runButton = document.getElementById("combatLocalRun");
  runButton.disabled = true;
  runButton.textContent = "Auto Fight Running…";
  try {
    while (combatAutoRunning && combatMatch && !combatMatch.state.terminal_result && !combatIsHistorical() && !combatHistoryTransitionPending && executionEpoch === combatExecutionEpoch) {
      const result = await runTrackedCombatAutoStep(executionEpoch);
      if (result.status !== "COMMITTED" || combatIsHistorical() || combatHistoryTransitionPending || executionEpoch !== combatExecutionEpoch) break;
      await new Promise(resolve => setTimeout(resolve, 180));
    }
  } catch (error) { combatError(error); }
  finally {
    combatAutoRunning = false;
    runButton.disabled = combatIsHistorical() || combatHistoryTransitionPending || Boolean(combatMatch?.state?.terminal_result);
    runButton.textContent = combatMatch?.state?.terminal_result ? "Fight Complete" : "Run Auto";
    await loadCombatMatches();
  }
};

document.getElementById("combatLocalStop").onclick = () => {
  combatAutoRunning = false;
  document.getElementById("combatAutoStatus").textContent = "Auto fight will stop after the current decision finishes.";
};

document.getElementById("combatCopyAIFrame").onclick = async () => {
  if (!combatMatch || combatIsHistorical()) return;
  try {
    const result = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/ai-frame`);
    const box = document.getElementById("combatAIFrame"); box.value = result.frame_text;
    try { await navigator.clipboard.writeText(result.frame_text); combatSetDiagnostic("Decision request copied to the clipboard."); }
    catch (_error) { box.focus(); box.select(); combatSetDiagnostic("Automatic clipboard access was unavailable. The decision request is selected for manual copy."); }
  } catch (error) { combatError(error); }
};

document.getElementById("combatCheckAIIntent").onclick = async () => {
  if (!combatMatch || combatIsHistorical()) return;
  combatAIValidationToken = null; document.getElementById("combatExecuteAIIntent").disabled = true;
  try {
    const parsed = JSON.parse(document.getElementById("combatAIIntent").value);
    const result = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/ai-intent/validate`, {method: "POST", body: JSON.stringify(parsed)});
    combatAIValidationToken = result.validation_token;
    document.getElementById("combatAIResult").textContent = pretty(result);
    document.getElementById("combatExecuteAIIntent").disabled = false;
  } catch (error) { document.getElementById("combatAIResult").textContent = error.message; }
};

document.getElementById("combatExecuteAIIntent").onclick = async () => {
  if (!combatMatch || !combatAIValidationToken || combatIsHistorical()) return;
  try {
    const parsed = JSON.parse(document.getElementById("combatAIIntent").value);
    parsed.validation_token = combatAIValidationToken;
    const result = await api(`/api/combat/matches/${combatId(combatMatch.match_id)}/ai-intent/execute`, {method: "POST", body: JSON.stringify(parsed)});
    combatMatch = result.match; combatAIValidationToken = null; document.getElementById("combatExecuteAIIntent").disabled = true;
    await loadCombatHistory(combatMatch.match_id);
    document.getElementById("combatAIResult").textContent = pretty({status: "EXECUTED", preview_id: result.preview_id});
    renderCombatMatch(); await refreshCombatDecision(); await loadCombatMatches();
  } catch (error) { document.getElementById("combatAIResult").textContent = error.message; }
};

document.getElementById("combatReturnSetup").onclick = async () => {
  combatAutoRunning = false;
  setCombatWorkspaceActive(false);
  await loadCombatMatches().catch(combatError);
  document.getElementById("combatSetup").scrollIntoView({behavior: "smooth", block: "start"});
};
document.getElementById("combatOwnerView").onclick = () => setCombatWorkspaceView("owner");
document.getElementById("combatTechnicalView").onclick = () => setCombatWorkspaceView("technical");
document.getElementById("combatZoomOut").onclick = () => {
  combatViewportZoom = Math.max(.65, Number((combatViewportZoom - .15).toFixed(2)));
  renderCombatBoard(); renderCombatSheets();
};
document.getElementById("combatZoomFit").onclick = () => {
  combatViewportZoom = 1;
  renderCombatBoard(); renderCombatSheets();
  document.getElementById("combatBattlefieldViewport").scrollTo({left: 0, top: 0, behavior: "smooth"});
};
document.getElementById("combatZoomIn").onclick = () => {
  combatViewportZoom = Math.min(1.9, Number((combatViewportZoom + .15).toFixed(2)));
  renderCombatBoard(); renderCombatSheets();
};
document.getElementById("combatCenterTurn").onclick = () => {
  const actorId = combatPresentation?.current_actor_id;
  if (!actorId) return;
  combatFollowCurrentTurn = true;
  combatSelectedActorId = actorId;
  renderCombatActors(); renderCombatBoard(); renderCombatSheets(); centerCombatActor(actorId);
};
document.getElementById("combatPanMode").onclick = () => {
  if (combatInteractionMode === "pan") {
    combatSetInteractionMode("inspect");
    document.getElementById("combatDecisionStatus").textContent = "Inspection mode. Token selection changes inspection state only.";
  } else {
    combatInteractionDraft = null;
    combatSetInteractionMode("pan");
    document.getElementById("combatDecisionStatus").textContent = "Pan mode. Drag the battlefield viewport; combat coordinates do not change.";
  }
  renderCombatInteractionBar(); renderCombatBoard();
};
document.getElementById("combatInteractionChoice").onchange = event => {
  if (combatInteractionDraft) combatInteractionDraft.selected_candidate_id = event.target.value;
  renderCombatBoard();
};
document.getElementById("combatInteractionUse").onclick = () => {
  const candidateId = document.getElementById("combatInteractionChoice").value;
  if (candidateId) completeCombatMapSelection(candidateId);
};
document.getElementById("combatInteractionCancel").onclick = () => cancelCombatMapSelection("Map choice canceled. No combat state changed.");
const combatViewport = document.getElementById("combatBattlefieldViewport");
combatViewport.addEventListener("pointerdown", event => {
  if (combatInteractionMode !== "pan" || event.button !== 0) return;
  combatPanPointer = {pointerId: event.pointerId, x: event.clientX, y: event.clientY, left: combatViewport.scrollLeft, top: combatViewport.scrollTop};
  combatViewport.setPointerCapture?.(event.pointerId);
  combatViewport.classList.add("combat-panning");
  event.preventDefault();
});
combatViewport.addEventListener("pointermove", event => {
  if (!combatPanPointer || event.pointerId !== combatPanPointer.pointerId) return;
  combatViewport.scrollLeft = combatPanPointer.left - (event.clientX - combatPanPointer.x);
  combatViewport.scrollTop = combatPanPointer.top - (event.clientY - combatPanPointer.y);
});
const endCombatPan = event => {
  if (!combatPanPointer || event.pointerId !== combatPanPointer.pointerId) return;
  combatViewport.releasePointerCapture?.(event.pointerId);
  combatPanPointer = null;
  combatViewport.classList.remove("combat-panning");
};
combatViewport.addEventListener("pointerup", endCombatPan);
combatViewport.addEventListener("pointercancel", endCombatPan);
document.getElementById("combatToggleNameplates").onclick = event => {
  combatNameplatesVisible = !combatNameplatesVisible;
  event.currentTarget.setAttribute("aria-pressed", combatNameplatesVisible ? "true" : "false");
  renderCombatBoard(); renderCombatSheets();
};
document.getElementById("combatToggleGeometry").onclick = event => {
  const order = ["subtle", "full", "off"];
  combatGeometryOverlayMode = order[(order.indexOf(combatGeometryOverlayMode) + 1) % order.length];
  event.currentTarget.textContent = combatGeometryOverlayMode === "off" ? "Geometry Off" : combatGeometryOverlayMode === "full" ? "Geometry Full" : "Geometry";
  event.currentTarget.setAttribute("aria-pressed", combatGeometryOverlayMode === "off" ? "false" : "true");
  renderCombatBoard(); renderCombatSheets();
};
for (const button of document.querySelectorAll("[data-combat-mobile-tab]")) {
  button.addEventListener("click", () => setCombatMobileTab(button.dataset.combatMobileTab));
}
window.addEventListener("resize", () => {
  if (combatMatch && combatPresentation) {
    combatUpdateSheetLayoutMode();
    renderCombatSheets();
    requestAnimationFrame(positionCombatFloatingSheet);
  }
});
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  if (combatPendingIntentDraft) { cancelCombatPendingIntent("Manual action canceled. No combat state changed."); return; }
  if (combatInteractionDraft || ["pan", "select_target", "select_destination", "select_area", "select_exact"].includes(combatInteractionMode)) { cancelCombatMapSelection("Map interaction canceled. No combat state changed."); return; }
  if (combatPinnedActorId) { combatPinnedActorId = null; renderCombatSheets(); return; }
  if (combatSelectedActorId) { combatSelectedActorId = null; combatFollowCurrentTurn = false; renderCombatBoard(); renderCombatSheets(); renderCombatActors(); }
});
for (const button of document.querySelectorAll('nav button[data-screen="combat"]')) {
  button.addEventListener("click", () => { loadCombatMatches().catch(combatError); });
}

