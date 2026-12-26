// The fighter picker in Fights > New fight.
//
// "+ Add fighter" (or a team's fighter slot) opens a large panel: a search box (name, Path, Subpath, Aspect), Path and
// CL filters, sort by Recent / Name / CL, a "Recently used" row, and a card per character with its table token. A pick
// only sets the slot's old "— choose —" dropdown and fires its change event, so a fight is created exactly as before.
//
// The list comes from GET /api/combat/factory-characters (subpath, aspects, edited_at and token_url are read-only card
// fields, combat/fighter_picker.py); "played" comes from the saved fights the lobby already lists (created_at,
// updated_at and participant_control_modes per fight). The other list, Creatures, holds the bodies of the bestiary
// (GET /api/combat/creatures, combat/creatures.py kinds): a pick has the server make one. The top half of this file is plain functions (node tests in
// tests/fighter_picker.test.mjs); open() builds the panel.

const FACTORY = "actor:factory.";
export const SORTS = [["recent", "Recent first"], ["name", "Name (A–Z)"], ["cl", "CL (highest first)"]];

const fold = text => String(text ?? "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase();
const later = (a, b) => (!a ? b : !b ? a : (a > b ? a : b));  // ISO UTC strings ("…Z") compare as text
const clOf = row => (Number.isFinite(Number(row.cultivation_level)) && row.cultivation_level !== null ? Number(row.cultivation_level) : null);
// Older API rows still carry just path; the panel's existing layout is unchanged.
const pathsOf = row => row.paths?.length ? row.paths : (row.path ? [row.path] : []);

/** Everything a search matches against: name, Path, Subpath and Aspect names. */
export function searchText(row) {
  return fold([row.display_name, row.path_summary, ...pathsOf(row), row.subpath, ...(row.aspects || [])].filter(Boolean).join(" "));
}

/** Every word typed must appear somewhere ("fire qi" finds a Qi Cultivation character with the Way of Fire). */
export function matchesQuery(row, query) {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const text = searchText(row);
  return words.every(word => text.includes(word));
}

/** filters: {query, path, clMin, clMax}; empty values do not filter. A character with no CL fails a CL bound. */
export function filterCharacters(rows, {query = "", path = "", clMin = null, clMax = null} = {}) {
  const low = clMin === "" || clMin === null || clMin === undefined ? null : Number(clMin);
  const high = clMax === "" || clMax === null || clMax === undefined ? null : Number(clMax);
  return rows.filter(row => {
    if (path && !pathsOf(row).includes(path)) return false;
    const cl = clOf(row);
    if (low !== null && (cl === null || cl < low)) return false;
    if (high !== null && (cl === null || cl > high)) return false;
    return matchesQuery(row, query);
  });
}

/** Per character: {played, recent}. played = the latest saved fight it is in; recent = the later of that and the last
 *  time the character itself changed (finished, re-installed, renamed or advanced at the table). */
export function recencyIndex(characters, fights = []) {
  const played = {};
  for (const fight of fights || []) {
    const when = fight.last_played_at || later(fight.created_at, fight.updated_at);  // last_played_at: the fight list's activity time
    if (!when) continue;
    for (const actorId of Object.keys(fight.participant_control_modes || {})) {
      if (!actorId.startsWith(FACTORY)) continue;
      const pid = actorId.slice(FACTORY.length);
      played[pid] = later(played[pid], when);
    }
  }
  return Object.fromEntries(characters.map(row => [row.project_id,
    {played: played[row.project_id] || null, recent: later(played[row.project_id], row.edited_at) || null}]));
}

const byName = (a, b) => fold(a.display_name).localeCompare(fold(b.display_name)) || String(a.project_id).localeCompare(String(b.project_id));

/** sort: "recent" (newest first, never-seen last), "name", or "cl" (highest first). Ties fall back to the name. */
export function sortCharacters(rows, sort = "recent", recency = {}) {
  const out = rows.slice();
  if (sort === "name") return out.sort(byName);
  if (sort === "cl") return out.sort((a, b) => (clOf(b) ?? -1) - (clOf(a) ?? -1) || byName(a, b));
  return out.sort((a, b) => {
    const x = recency[a.project_id]?.recent || "", y = recency[b.project_id]?.recent || "";
    return x === y ? byName(a, b) : (x < y ? 1 : -1);
  });
}

/** The "Recently used" row: characters that have fought, latest fight first. */
export function recentlyUsed(rows, recency = {}, limit = 8) {
  return rows.filter(row => recency[row.project_id]?.played)
    .sort((a, b) => {
      const x = recency[a.project_id].played, y = recency[b.project_id].played;
      return x === y ? byName(a, b) : (x < y ? 1 : -1);
    })
    .slice(0, limit);
}

export function pathOptions(rows) {
  return [...new Set(rows.flatMap(pathsOf).filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

export function initialsOf(name) {
  const words = String(name || "?").trim().split(/\s+/).filter(Boolean);
  return ((words[0]?.[0] || "?") + (words.length > 1 ? words[words.length - 1][0] : "")).toUpperCase();
}

/** One line under the name: "CL 5 · Qi Cultivation · Cinder Heart Cultivator"; a creature brings its own. */
export function describe(row) {
  if (row.line) return row.line;
  const cl = clOf(row);
  return [cl !== null ? `CL ${cl}` : "", row.path_summary || row.path || "", row.path_summary ? "" : row.subpath || ""].filter(Boolean).join(" · ");
}

/** What a screen reader hears for a card. */
export function cardLabel(row, teamName, taken = false) {
  const aspects = (row.aspects || []).length ? `; Aspects: ${row.aspects.join(", ")}` : "";
  const bits = [row.display_name, describe(row)].filter(Boolean).join(", ");
  return taken ? `${bits}${aspects}. Already in this fight.` : `Add ${bits}${aspects} to ${teamName}`;
}

/** The name of one more plain creature: "Wolf", then "Wolf 2" while names of the line-up are taken. */
export function creatureName(name, taken) {
  let number = 1;
  while (taken.has(number === 1 ? name : `${name} ${number}`)) number++;
  return number === 1 ? name : `${name} ${number}`;
}

/** Fill a team slot from a pick: the same dropdown value and change event the old "— choose —" list produced. */
export function applyPick(entry, {pid, mode}) {
  entry.who.value = pid;
  if (mode) entry.control.value = mode;
  entry.who.dispatchEvent(new Event("change"));
}

// ------------------------------------------------------------------------------------------------ the panel (DOM)
let fights = [];  // the saved fights the lobby listed last (their participants and dates give "played")
const remembered = {list: "characters", query: "", path: "", clMin: "", clMax: "", sort: "recent", keepOpen: false, body: "", core: "base", practice: ""};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** A round token picture, or the character's initials when it has none (or it fails to load). */
function face(row, className) {
  const disc = el("span", className);
  disc.setAttribute("aria-hidden", "true");
  const letters = () => { disc.replaceChildren(); disc.textContent = initialsOf(row?.display_name); disc.classList?.add("is-initials"); };
  if (row?.token_url) {
    const image = el("img");
    image.alt = "";
    image.loading = "lazy";
    image.decoding = "async";
    image.src = row.token_url;
    image.addEventListener("error", letters);
    disc.appendChild(image);
  } else letters();
  return disc;
}

/** The face of a team slot: the chosen character's token, name and CL/Path, or "Choose a fighter…". */
function fillSlotFace(button, row, teamName) {
  button.replaceChildren();
  if (row) {
    const text = el("span", "tt-slot-face-text");
    text.append(el("strong", "", row.display_name), el("small", "", describe(row)));
    button.append(face(row, "tt-pick-face"), text);
    button.setAttribute("aria-label", `${row.display_name} on ${teamName}. Click to choose a different fighter.`);
    button.title = "Choose a different fighter";
  } else {
    button.append(el("span", "tt-pick-face is-empty", "+"), el("span", "tt-slot-face-text", "Choose a fighter…"));
    button.setAttribute("aria-label", `Choose a fighter for ${teamName}`);
    button.title = "";
  }
}

function card(row, teamName, taken) {
  const button = el("button", "tt-tile tt-pick-card");
  button.type = "button";
  button.dataset.pid = row.project_id || row.kind;
  button.tabIndex = -1;
  if (taken) { button.disabled = true; button.classList.add("is-taken"); }
  button.setAttribute("aria-label", cardLabel(row, teamName, taken));
  const aspects = el("span", "tt-pick-aspects");
  for (const name of (row.aspects || []).slice(0, 4)) aspects.appendChild(el("span", "", name));
  if ((row.aspects || []).length > 4) aspects.appendChild(el("span", "", `+${row.aspects.length - 4}`));
  button.append(face(row, "tt-pick-face"), el("strong", "tt-pick-name", row.display_name), el("small", "tt-pick-line", describe(row)), aspects);
  if (taken) button.appendChild(el("span", "tt-pick-taken", "In this fight"));
  button.title = [row.display_name, describe(row), (row.aspects || []).length ? `Aspects: ${row.aspects.join(", ")}` : "", taken ? "Already in this fight" : ""].filter(Boolean).join("\n");
  return button;
}

// Arrow keys move to the nearest card in that direction (the grid reflows with the window, so go by position).
function neighbour(cards, from, key) {
  const a = from.getBoundingClientRect();
  const ax = a.left + a.width / 2, ay = a.top + a.height / 2;
  let best = null, bestScore = Infinity;
  for (const other of cards) {
    if (other === from) continue;
    const b = other.getBoundingClientRect();
    const dx = b.left + b.width / 2 - ax, dy = b.top + b.height / 2 - ay;
    const along = {ArrowRight: dx, ArrowLeft: -dx, ArrowDown: dy, ArrowUp: -dy}[key];
    const across = key === "ArrowLeft" || key === "ArrowRight" ? Math.abs(dy) : Math.abs(dx);
    if (along <= 1) continue;
    // Left/right stay on the row; up/down prefer the same column.
    if ((key === "ArrowLeft" || key === "ArrowRight") && across > a.height / 2) continue;
    const score = along + across * 3;
    if (score < bestScore) { best = other; bestScore = score; }
  }
  return best;
}

/**
 * Open the picker.  options: {characters, creatures, credit (whose work the list of creatures builds on), teamName, mode ("MANUAL"|"LOCAL_AUTO"), taken: Set of project ids
 * already on a side, makeCreature(kind, {template, core, divine, cl}) -> the project id of a new creature, onPick({pid, mode}) -> true when
 * more can be added, onCancel()}.  Nothing is added until a card is picked.
 */
function open({characters, creatures = [], bodies = {}, divinities = {}, credit = "", teamName, mode = "MANUAL", taken = new Set(), makeCreature, onPick, onCancel}) {
  const recency = recencyIndex(characters, fights);
  const used = new Set(taken);
  let picked = false;
  const dialog = el("dialog", "tt-dialog tt-picker");
  dialog.setAttribute("aria-labelledby", "ttPickerTitle");
  const close = el("form", "tt-dialog-close");
  close.method = "dialog";
  const closeButton = el("button", "tt-tool", "✕");
  closeButton.setAttribute("aria-label", "Close without adding");
  close.appendChild(closeButton);
  const title = el("h2", "", `Choose a fighter for ${teamName}`);
  title.id = "ttPickerTitle";

  const lists = el("div", "tt-picker-bar tt-picker-lists");
  lists.setAttribute("role", "group");
  const listButtons = Object.fromEntries([["characters", "Characters"], ["creatures", "Creatures"]].map(([value, words]) => {
    const button = el("button", "tt-tool", words);
    button.type = "button";
    button.addEventListener("click", () => { remembered.list = value; pathSelect.value = ""; showList(); render(); });
    lists.appendChild(button);
    return [value, button];
  }));
  const bestiary = () => remembered.list === "creatures";
  const rows = () => (bestiary() ? creatures : characters);

  const bar = el("div", "tt-picker-bar");
  const search = el("input", "tt-picker-search");
  search.title = "Enter adds the first fighter shown; the arrow keys move between the cards.";
  search.type = "search";
  search.value = remembered.query;
  const pathSelect = el("select");
  const pathWords = el("span");
  const pathLabel = el("label", "tt-picker-field");
  pathLabel.append(pathWords, pathSelect);
  const clLabel = el("span", "tt-picker-field tt-picker-cl", "CL ");
  const clMin = el("input"), clMax = el("input");
  for (const [input, words, value] of [[clMin, "Lowest Cultivation Level (CL) to show", remembered.clMin], [clMax, "Highest Cultivation Level (CL) to show", remembered.clMax]]) {
    input.type = "number"; input.min = "1"; input.max = "40"; input.inputMode = "numeric"; input.value = value;
    input.setAttribute("aria-label", words);
    input.title = words;
  }
  clMin.placeholder = "from"; clMax.placeholder = "to";
  clLabel.append(clMin, " – ", clMax);
  const sortSelect = el("select");
  sortSelect.replaceChildren(...SORTS.map(([value, words]) => new Option(words, value)));
  sortSelect.value = remembered.sort;
  const sortLabel = el("label", "tt-picker-field", "Sort ");
  sortLabel.appendChild(sortSelect);
  // How the next creature is made: what grew in it, and how far it cultivates.
  const body = el("select");
  body.replaceChildren(new Option("As it is", ""), ...Object.entries(bodies).map(([key, words]) => new Option(words, key)));
  body.value = remembered.body;
  const bodyLabel = el("label", "tt-picker-field", "Body ");
  bodyLabel.title = "A stronger body has more Hit Points, a better Armor Class and one more power.";
  bodyLabel.appendChild(body);
  const core = el("select");
  core.replaceChildren(new Option("Ordinary", "base"), new Option("Demonic Core", "demonic"), new Option("Tennin Core", "tennin"),
    ...Object.entries(divinities).map(([aspect, words]) => new Option(`Divine: ${words}`, `divine.${aspect}`)));
  core.value = remembered.core;
  const coreLabel = el("label", "tt-picker-field", "Core ");
  coreLabel.title = "A creature with a Core has one more power, its Imprint, drawn at random. A Divine beast has the strength of Cultivation Level 21, whatever its body.";
  coreLabel.appendChild(core);
  const practice = el("input");
  practice.type = "number"; practice.min = "1"; practice.max = "40"; practice.inputMode = "numeric"; practice.placeholder = "none"; practice.value = remembered.practice;
  const practiceLabel = el("label", "tt-picker-field tt-picker-cl", "Cultivates at CL ");
  practiceLabel.title = "A creature that cultivates has a Path, arts of its Way and a pool of its own. Empty: a wild one. Past level 20 only dragons do.";
  practiceLabel.appendChild(practice);
  const modes = el("div", "tt-picker-field", "Who plays them");
  modes.setAttribute("role", "radiogroup");
  modes.setAttribute("aria-label", "Who plays them");
  const modeInputs = {};
  for (const [value, words, help] of [["MANUAL", "You", "You choose every move with the action buttons."], ["LOCAL_AUTO", "AI", "The Local AI plays them, following the character's Dao."]]) {
    const label = el("label");
    const radio = el("input");
    radio.type = "radio"; radio.name = "ttPickerMode"; radio.value = value; radio.checked = value === mode;
    label.title = help;
    label.append(radio, ` ${words}`);
    modeInputs[value] = radio;
    modes.appendChild(label);
  }
  const keepLabel = el("label", "tt-picker-field");
  const keep = el("input");
  keep.type = "checkbox"; keep.checked = remembered.keepOpen;
  keepLabel.append(keep, " Keep open to add more");
  keepLabel.title = "Leave this panel open after a pick, to add several fighters to this side in a row.";
  const clear = el("button", "tt-tool", "Clear filters");
  clear.type = "button";
  bar.append(search, pathLabel, clLabel, sortLabel, bodyLabel, coreLabel, practiceLabel, modes, keepLabel, clear);
  function showList() {
    for (const [value, button] of Object.entries(listButtons)) button.setAttribute("aria-pressed", String(value === remembered.list));
    const kinds = pathOptions(rows());
    pathWords.textContent = bestiary() ? "Kind " : "Path ";
    pathSelect.replaceChildren(new Option(bestiary() ? "Any kind" : "Any Path", ""), ...kinds.map(path => new Option(path, path)));
    pathSelect.value = kinds.includes(remembered.path) ? remembered.path : "";
    search.placeholder = bestiary() ? "Search by name or kind" : "Search by name, Path, Subpath or Aspect";
    search.setAttribute("aria-label", search.placeholder);
    bodyLabel.hidden = coreLabel.hidden = practiceLabel.hidden = !bestiary();
    sortLabel.hidden = bestiary();
  }

  const count = el("p", "tt-muted tt-picker-count");
  count.setAttribute("aria-live", "polite");
  const scroller = el("div", "tt-picker-scroll");
  dialog.append(close, title, ...(creatures.length ? [lists] : []), bar, count, scroller);

  const currentMode = () => (modeInputs.LOCAL_AUTO.checked ? "LOCAL_AUTO" : "MANUAL");
  const filters = () => ({query: search.value, path: pathSelect.value, clMin: clMin.value, clMax: clMax.value});
  const cards = () => [...scroller.querySelectorAll(".tt-pick-card:not(:disabled)")];

  function render() {
    Object.assign(remembered, filters(), {sort: sortSelect.value, body: body.value, core: core.value, practice: practice.value});
    const words = bestiary() ? "creature" : "character";
    const shown = sortCharacters(filterCharacters(rows(), filters()).filter(row => !row.most_cl || Number(practice.value) <= row.most_cl), bestiary() ? "name" : sortSelect.value, recency);
    const sections = [];
    const plain = !search.value.trim() && !pathSelect.value && !clMin.value && !clMax.value;
    clear.hidden = plain;
    const recent = plain && !bestiary() ? recentlyUsed(characters, recency) : [];
    if (recent.length) {
      const section = el("section", "tt-picker-section");
      section.setAttribute("aria-label", "Recently used");
      const row = el("div", "tt-picker-row");
      row.append(...recent.map(item => card(item, teamName, used.has(item.project_id))));
      section.append(el("h3", "", "Recently used"), row);
      sections.push(section);
    }
    const section = el("section", "tt-picker-section");
    section.setAttribute("aria-label", `All ${words}s`);
    const grid = el("div", "tt-picker-grid");
    grid.append(...shown.map(item => card(item, teamName, used.has(item.project_id))));
    section.append(el("h3", "", `${plain ? "All" : "Matching"} ${words}s`), grid);
    if (!shown.length) section.appendChild(el("p", "tt-muted", `No ${words} matches. Try fewer words or clear the filters.`));
    sections.push(section);
    if (bestiary()) sections.push(el("small", "tt-muted", credit));
    scroller.replaceChildren(...sections);
    count.textContent = `${shown.length} of ${rows().length} ${words}${rows().length === 1 ? "" : "s"}`;
    const first = cards()[0];
    if (first) first.tabIndex = 0;
  }

  async function choose(pid) {
    if (!pid || used.has(pid)) return;
    if (bestiary()) {
      scroller.inert = true;  // one press makes one creature
      const [grown, divine] = core.value.split(".");
      try { pid = await makeCreature(creatures.find(row => row.kind === pid), {template: body.value || null, core: divine ? "base" : grown, divine, cl: Number(practice.value) || 0}); }
      finally { scroller.inert = false; }
      if (!pid) return;
    }
    picked = true;
    const more = onPick({pid, mode: currentMode()});
    used.add(pid);
    if (keep.checked && more) {
      render();
      search.select();
      search.focus();
    } else dialog.close();
  }

  practice.addEventListener("input", () => { if (Number(practice.value) > Number(practice.max)) practice.value = practice.max; });
  for (const input of [search, clMin, clMax, practice]) input.addEventListener("input", render);
  for (const input of [pathSelect, sortSelect, body, core]) input.addEventListener("change", render);
  keep.addEventListener("change", () => { remembered.keepOpen = keep.checked; });
  clear.addEventListener("click", () => { search.value = ""; pathSelect.value = ""; clMin.value = ""; clMax.value = ""; render(); search.focus(); });
  scroller.addEventListener("click", event => { const target = event.target.closest(".tt-pick-card"); if (target && !target.disabled) choose(target.dataset.pid); });
  search.addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); const first = cards()[0]; if (first) choose(first.dataset.pid); }
    else if (event.key === "ArrowDown") { const first = cards()[0]; if (first) { event.preventDefault(); first.focus(); } }
  });
  scroller.addEventListener("keydown", event => {
    const current = event.target.closest?.(".tt-pick-card");
    if (!current) return;
    if (event.key.startsWith("Arrow")) {
      event.preventDefault();
      const next = neighbour(cards(), current, event.key);
      if (next) { current.tabIndex = -1; next.tabIndex = 0; next.focus(); next.scrollIntoView({block: "nearest"}); }
      else if (event.key === "ArrowUp") search.focus();
    } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey && event.key !== " ") {
      // Type to search from anywhere in the grid.
      search.focus();
    }
  });
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (!picked) onCancel?.();
  });

  if (!creatures.length) remembered.list = "characters";
  document.body.appendChild(dialog);
  showList();
  render();
  dialog.showModal();
  search.focus();
  search.select();
}

export const fighterPicker = {
  open,
  fillSlotFace,
  /** The lobby's saved-fight list, kept for "played" recency. */
  rememberFights(rows) { fights = Array.isArray(rows) ? rows : []; },
};
