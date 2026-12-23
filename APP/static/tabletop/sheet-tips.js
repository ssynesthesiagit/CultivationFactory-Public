// The words behind the character sheet's hover cards (dom.js loadTips).
import "../sheet_view_model.js?v=ui5";
import {actionHoverText, actionTipCard, additionalRuleText, renderTipCard, rulesTextFor} from "./rules.js?v=tablelook1";
import {byHand} from "./entries.js?v=tablelook1";
import {glossaryDefinitions, installGlossary, resourceText} from "./newcomer.js?v=olddata1";
import {bindTipTargets, createHoverCard} from "./hovercard.js?v=barheight-4";

export function bindCards(card = createHoverCard({doc: document, win: window})) {
  installGlossary();
  bindTipTargets(card, document, {glossary: text => glossaryDefinitions(text, false)});
}

const View = globalThis.TianxiaSheetViewModel;

// Lines of rules text the engine cannot apply yet are skipped by the fight; no person has to rule on them.
const notRun = (row, n = row.detail?.gm_riders) => byHand(row) ? "Not automated: the table spends its action and cost, and runs none of its effects."
  : n > 0 ? `Partly automated: the table runs the roll, damage and movement; ${n} extra effect line${n === 1 ? " isn't" : "s aren't"} automated yet and the fight skips ${n === 1 ? "it" : "them"}.` : "";

function rowOptions({row, sheet}) {
  const rules = rulesTextFor(sheet, row), change = row.modifier || {};
  const more = change.description && additionalRuleText(rules, change.description);
  return {rules, extra: [more && `${change.name}: ${more}`, change.precondition && `Only when: ${change.precondition}`].filter(Boolean), note: notRun(row)};
}

const ability = tip => [{label: tip.ability.name, hover: tip.ability.hover}, {rules: tip.ability.text || "", note: tip.note}];

/** The plain text of a tip: text, or {row, sheet, refusal}, {ability, note}, {condition}, {resource, buttons}, {armor, actor}. */
export function tipText(tip) {
  if (typeof tip === "string") return tip;
  if (tip.row) return [tip.refusal && `Not available: ${tip.refusal}`, actionHoverText(tip.row, rowOptions(tip))].filter(Boolean).join("\n\n");
  if (tip.ability) return actionHoverText(...ability(tip));
  if (tip.condition) return tip.condition.text || tip.condition.display_name;
  if (tip.resource) return resourceText(tip.resource, tip.buttons);
  return View.armorBreakdown(tip.armor || {}, tip.actor);
}

/** The card of a tip, or null when its plain text says it all. */
export function tipCard(tip, doc, options) {
  if (tip.armor) return renderTipCard(doc, View.armorCard(tip.armor, tip.actor), options);
  if (tip.ability) return actionTipCard(...ability(tip))(doc, options);
  if (tip.condition?.hover?.player_card) return actionTipCard({hover: tip.condition.hover})(doc, options);
  if (!tip.row) return null;
  const card = actionTipCard(tip.row, rowOptions(tip))(doc, options);
  if (tip.refusal) {
    const line = doc.createElement("p");
    line.className = "tip-unavailable";
    line.textContent = `Not available: ${tip.refusal}`;
    card.prepend(line);
  }
  return card;
}
