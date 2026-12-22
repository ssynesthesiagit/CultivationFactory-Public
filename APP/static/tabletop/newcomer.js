// Presentation only. Shared by table, sheet and map editor; no fight state writes.
import {RESOURCE_RULES} from "./newcomer-data.js?v=mfocustip1";
import {suppressNativeTooltip} from "./hovercard.js?v=barheight-3";

// Summaries of owner rules_text.json: source ids below are documentation, not
// dispatch keys. Variants retain their own printed effect/cost/target/duration.
const bibleText = name => (RESOURCE_RULES[name] || []).map(row => row.text).join("\n\n");
export const GLOSSARY = [
  {terms: ["CP", "cultivation point", "cultivation points"], text: bibleText("CP")},
  {terms: ["Qi"], text: bibleText("Qi")},
  {terms: ["Stamina"], text: bibleText("Stamina")},
  {terms: ["Resonance"], text: bibleText("Resonance")},
  {terms: ["Martial Focus"], text: bibleText("Martial Focus")},
  // TAL_DARK_MELD; TAL_DARK_RAPID_MELD; TAL_DARK_PERSISTENT_MELD
  {terms: ["Meld", "Melds"], text: bibleText("Meld")},
  // SMOKE_BASE_SMOKE_TRACE
  {terms: ["Smoke Trace"], text: bibleText("Smoke Trace")},
  // TAL_LIGHTNING_GATHER_CHARGE
  {terms: ["Charge", "Charges", "Charged"], text: bibleText("Charge")},
  // tianxia.talent.fate.borrowed_lifespan_talisman_sever_the_red_thread_golden_road_of_fortune, tianxia.talent.fate.calamity_finds_a_path_rewrite_the_disaster
  {terms: ["Heaven's Notice", "Heaven’s Notice", "Heavens Notice"], text: bibleText("Heaven's Notice")},
  {terms: ["CL", "cultivation level"], text: bibleText("CL")},
];

const escapeRE = text => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const patterns = GLOSSARY.map(row => new RegExp(`(?:^|[^\\p{L}\\p{N}_])(?:${row.terms.map(escapeRE).join("|")})(?=$|[^\\p{L}\\p{N}_])`, "iu"));
const counterPatterns = Object.keys(RESOURCE_RULES).filter(name => name.includes(" ") && !GLOSSARY.some(row => row.terms.includes(name)))
  .map(name => ({name, pattern: new RegExp(`(?:^|[^\\p{L}\\p{N}_])${escapeRE(name)}(?=$|[^\\p{L}\\p{N}_])`, "iu")}));

export function glossaryDefinitions(text, includeCounters = true) {
  const value = String(text || "");
  const definitions = GLOSSARY.filter((_, i) => patterns[i].test(value)).map(row => row.text).filter(Boolean);
  if (includeCounters) for (const {name, pattern} of counterPatterns) {
    if (!pattern.test(value)) continue;
    const rules = RESOURCE_RULES[name];
    definitions.push(`${name}: a named counter or effect, governed by its abilities.${rules.length
      ? " Printed examples apply only if you have the named ability:\n" + rules.map(rule => rule.text).join("\n\n")
      : " The table has no spending or recovery summary for it; ask the GM how it changes."}`);
  }
  return definitions;
}

export function glossaryText(text, includeCounters = true) {
  return glossaryDefinitions(text, includeCounters).join("\n\n");
}

export function resourceText(row, abilities = []) {
  const name = String(row.display_name || row.name || "Resource");
  const current = row.current ?? "unknown", maximum = row.maximum ?? "unknown";
  const norm = value => value.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
  const genericCP = ["cp", "cultivationpoint", "cultivationpoints"].includes(norm(name));
  const key = Object.keys(RESOURCE_RULES).find(key => norm(key) === norm(name));
  const rules = RESOURCE_RULES[key] || [];
  const core = ["Qi", "Stamina", "Resonance"].includes(key);
  const owned = new Set(abilities.map(value => String(value.label || value.name || value).toLowerCase()));
  const matches = rules.filter(rule => owned.has(rule.name.toLowerCase()));
  const references = core ? rules : matches.length ? matches : rules.filter(rule => rule.name.toLowerCase() === name.toLowerCase());
  const help = glossaryText(name, false);
  const spending = abilities.filter(ability => String(ability.detail?.cost || "").split(",").some(cost => {
    const match = cost.trim().match(/^\d+\s+(.+)$/);
    return match && norm(match[1]) === norm(name);
  }))
    .map(ability => `${ability.label || ability.name}: ${ability.detail.cost}`);
  const examples = !references.length && !core ? rules : [];
  const details = [...references, ...examples].map(rule => `${rule.name}\n${rule.text}`).join("\n\n");
  const fallback = !details && !genericCP ? "The table reports this counter but has no matching spending or recovery summary. Ask the GM which of your abilities changes it; do not assume it recovers on a rest." : "";
  return [`${name}: ${current} current / ${maximum} maximum.`, help,
    core ? "Spend this pool on abilities that list its cost."
      : genericCP ? "This label does not identify the paying Path pool. Ask the GM which of Qi, Stamina or Resonance pays before spending it; recovery depends on that Path."
      : "This counter changes only as its abilities specify. Use it for the abilities that name it. Rest and cultivation-session recovery happen outside this fight.",
    examples.length ? "Printed examples below apply only if you have the named ability. They do not grant it or make every part automatic." : "",
    spending.length ? `Your sheet's listed costs:\n${spending.join("\n")}` : "",
    details, fallback].filter(Boolean).join("\n\n");
}

// Native help is only for targets without an app hover card. When the pointer or
// keyboard reaches something naming a Tianxia term, its title (or SVG <title>)
// gains the plain definitions once, after the existing text. No popup of our own.
const TOOLTIP_LIMIT = 1000; // Chromium truncates native tooltips near 1024 characters.
const GLOSSARY_BINDING = Symbol.for("tianxia.glossary.binding");

export function installGlossary(doc = document) {
  if (doc[GLOSSARY_BINDING]) return doc[GLOSSARY_BINDING];
  const enriched = new WeakMap(); // element -> the title text we last wrote
  function enrich(event) {
    const node = event.target;
    if (!node?.closest) return;
    const card = node.closest("[data-tip],[data-hover-card],.tt-hovercard");
    if (card) {
      // Descendant labels can otherwise grow their own delayed native popup.
      for (let target = node; target; target = target.parentElement) {
        target.removeAttribute?.("title");
        if (target === card) break;
      }
      suppressNativeTooltip(card);
      return;
    }
    const anchor = node.closest("[title],button,label,[role=button],a") || node.closest("g:has(>title)");
    const target = anchor || node;
    if (target === doc.body || target === doc.documentElement) return;
    const svgTitle = target.hasAttribute("title") ? null : target.querySelector?.(":scope > title");
    const current = svgTitle ? svgTitle.textContent : target.getAttribute("title") || "";
    if (enriched.get(target) === current) return; // done, and not re-rendered since
    enriched.set(target, current);
    // Only a control or a bare text label: a title on a container shows on every control inside it (owner 2026-09-30:
    // a prompt's "2 Stamina" put the Stamina definition on each option button). SVG shapes only show a <title> child.
    if ((!anchor && !current && (target.children.length || target.textContent.length > 80))
        || (!svgTitle && target.namespaceURI === "http://www.w3.org/2000/svg")) return;
    const counters = !current.includes("current /") && !current.includes("This counter changes only");
    let text = current;
    // A dropdown's text is every option in it: read only the chosen option (owner 2026-09-30: the fighter picker showed
    // Resonance's definition because one listed fighter was a Spirit Awakener).
    let shown = target.textContent;
    const select = target.closest?.("select");
    if (select) shown = select.selectedOptions?.[0]?.textContent || "";
    else for (const inner of target.querySelectorAll?.("select") || []) {
      shown = shown.replace(inner.textContent, inner.selectedOptions?.[0]?.textContent || "");
    }
    for (const help of glossaryDefinitions(`${shown}\n${current}\n${target.getAttribute("aria-label") || ""}`, counters)) {
      if (current.includes(help) || text.length + help.length + 2 > TOOLTIP_LIMIT) continue;
      text = text ? `${text}\n\n${help}` : help;
    }
    if (text === current) return;
    if (svgTitle) svgTitle.textContent = text;
    else target.setAttribute("title", text);
    enriched.set(target, text);
  }
  doc.addEventListener("pointerover", enrich);
  doc.addEventListener("focusin", enrich);
  return doc[GLOSSARY_BINDING] = {enrich};
}
