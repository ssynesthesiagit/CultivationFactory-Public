(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  root.TianxiaSheetViewModel = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  // Normalized working names that must never win over a real finalized name.
  // "AI-proposed character" is the literal stored working_name of delegated-name
  // projects; it stays a builder-status label only.
  const PLACEHOLDER_NAMES = Object.freeze(["", "ai-proposed character", "unnamed character"]);

  function normalizeName(value) {
    return typeof value === "string" ? value.trim() : "";
  }

  function isPlaceholderName(value) {
    return PLACEHOLDER_NAMES.includes(normalizeName(value).toLowerCase());
  }

  /**
   * Deterministic final-name precedence for the Character Sheets library and
   * sheet header. Inputs arrive from payloads the Factory already returns:
   * - characterListName: GET /api/characters row `name` (the server already
   *   overlays the resolved workflow identity name onto placeholder names).
   * - resolvedWorkflowName: workflow.latest_run.owner_descriptive_fields
   *     .resolved.identity.name joined client-side when available.
   * - libraryName: GET /api/character-library row `name` (projects.working_name).
   * The first non-placeholder candidate wins; otherwise the empty string is
   * returned so callers can render an honest unnamed state without inventing one.
   */
  function resolveOwnerFinalName(inputs) {
    const source = inputs && typeof inputs === "object" ? inputs : {};
    for (const candidate of [source.characterListName, source.resolvedWorkflowName, source.libraryName]) {
      if (isPlaceholderName(candidate)) continue;
      return normalizeName(candidate);
    }
    return "";
  }

  // Display only: never evaluate rules or infer a bonus from a condition's name.
  function armorBreakdown(ac = {}, live = null) {
    const names = {DEX: "Dexterity", STR: "Strength", CON: "Constitution", INT: "Intelligence", WIS: "Wisdom", CHA: "Charisma"};
    const number = value => typeof value === "number" && Number.isFinite(value);
    const terms = node => {
      if (!node) return [];
      if (node.op === "add") return (node.terms || []).flatMap(terms);
      if (!number(node.value)) return [];
      const source = node.op === "ability_modifier" ? `${names[node.ability] || "Ability"} modifier`
        : node.op === "constant" ? "base" : "recorded calculation";
      return [{source, value: node.value}];
    };
    const equation = rows => rows.map((row, i) => `${i ? (row.value < 0 ? "− " : "+ ") : (row.value < 0 ? "−" : "")}${Math.abs(row.value)} ${row.source}`).join(" ");
    const value = ac.effective_value ?? ac.value;
    const lines = ["Armor Class (AC)", "An attack hits when its attack roll equals or exceeds your AC."];
    if (number(value)) lines.push(`Sheet AC: ${value}.`);
    if (ac.calculation) lines.push(`Base calculation: ${ac.calculation}`);
    const root = ac.formula_trace?.root;
    const rows = terms(root);
    if (rows.length) lines.push(`Recorded base: ${equation(rows)} = ${root.value}.`);
    else if (number(ac.base_value)) lines.push(`Recorded base AC: ${ac.base_value}. Individual terms were not recorded.`);
    const standing = (ac.generation?.always_on_bonuses || []).filter(row => row.display_name && number(row.bonus))
      .map(row => ({source: row.display_name, value: row.bonus}));
    const equipped = (ac.combat_terms || []).flatMap(row => {
      if (row.source === "unarmored calculation" && row.value === root?.value && rows.length) return rows;
      if (row.source === "standing bonuses" && standing.length && standing.reduce((sum, term) => sum + term.value, 0) === row.value) return standing;
      return [row];
    });
    if (equipped.length) lines.push(`Equipped calculation: ${equation(equipped)} = ${value}.`);
    else if (number(value) && number(root?.value) && value !== root.value) lines.push(`Other equipment or standing bonuses: ${value - root.value >= 0 ? "+" : ""}${value - root.value} AC in total. Individual sources were not recorded.`);
    if (ac.worn_note) lines.push(ac.worn_note);
    if (ac.tooltip) lines.push(ac.tooltip);
    lines.push("Use one base calculation; alternate calculations replace it rather than stacking.");
    lines.push(`Conditional bonuses (only when their requirements are met): ${ac.conditional_note || "No conditional bonus was recorded."}`);
    if (number(live?.armor_class)) {
      lines.push(`Current AC in this fight: ${live.armor_class}.`);
      for (const row of live.armor_modifiers || []) lines.push(`${row.source}: ${row.value >= 0 ? "+" : ""}${row.value} AC.`);
      if (number(live.armor_base)) {
        const known = (live.armor_modifiers || []).reduce((sum, row) => sum + row.value, 0);
        const remaining = live.armor_class - live.armor_base - known;
        lines.push(`Before active effects: ${live.armor_base} AC.`);
        if (remaining) lines.push(`Other active defenses: ${remaining >= 0 ? "+" : ""}${remaining} AC. The engine does not expose their individual sources.`);
      }
      lines.push("Cover and defenses against a particular attack are checked when that attack resolves.");
    }
    return lines.join("\n\n");
  }

  // The compact Armor Class card (owner 2026-10-08, SOL192): one equation a basic-D&D player reads at a glance,
  // e.g. "AC 17 = 10 + 2 Dex + 5 Shield spell (this fight)", the conditional bonuses in a line, and the complete
  // calculation above (armorBreakdown) under "Full calculation". Same numbers as armorBreakdown; nothing recomputed
  // beyond the sums it already prints.
  function armorCard(ac = {}, live = null) {
    const short = {"Dexterity modifier": "Dex", "Strength modifier": "Str", "Constitution modifier": "Con",
      "Intelligence modifier": "Int", "Wisdom modifier": "Wis", "Charisma modifier": "Cha", base: "", "unarmored calculation": "unarmored"};
    const number = value => typeof value === "number" && Number.isFinite(value);
    const names = {DEX: "Dexterity", STR: "Strength", CON: "Constitution", INT: "Intelligence", WIS: "Wisdom", CHA: "Charisma"};
    const terms = node => {
      if (!node) return [];
      if (node.op === "add") return (node.terms || []).flatMap(terms);
      if (!number(node.value)) return [];
      return [{source: node.op === "ability_modifier" ? `${names[node.ability] || "Ability"} modifier`
        : node.op === "constant" ? "base" : "recorded calculation", value: node.value}];
    };
    const root = ac.formula_trace?.root;
    const baseRows = terms(root);
    const standing = (ac.generation?.always_on_bonuses || []).filter(row => row.display_name && number(row.bonus))
      .map(row => ({source: row.display_name, value: row.bonus}));
    const sheetValue = ac.effective_value ?? ac.value;
    let rows = (ac.combat_terms || []).flatMap(row => {
      if (row.source === "unarmored calculation" && row.value === root?.value && baseRows.length) return baseRows;
      if (row.source === "standing bonuses" && standing.length && standing.reduce((sum, t) => sum + t.value, 0) === row.value) return standing;
      return [row];
    });
    if (!rows.length && baseRows.length) rows = baseRows;
    const current = number(live?.armor_class) ? live.armor_class : sheetValue;
    if (number(live?.armor_class)) {
      for (const row of live.armor_modifiers || []) rows.push({source: `${row.source} (this fight)`, value: row.value});
      const known = rows.reduce((sum, row) => sum + (number(row.value) ? row.value : 0), 0);
      if (rows.length && current - known) rows.push({source: "other active defenses", value: current - known});
    }
    const abbreviate = source => String(source).replace(/\b(Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma) modifier\b/,
      ability => ability.slice(0, 3)).replace(/\(armor caps the bonus at ([+−-]?\d+)\)/, "(max $1 in this armor)");
    const term = (row, i) => {
      const name = row.source in short ? short[row.source] : abbreviate(row.source);
      const sign = i ? (row.value < 0 ? " − " : " + ") : (row.value < 0 ? "−" : "");
      return `${sign}${Math.abs(row.value)}${name ? ` ${name}` : ""}`;
    };
    const sum = rows.reduce((total, row) => total + (number(row.value) ? row.value : 0), 0);
    const headline = number(current)
      ? (rows.length && sum === current ? `AC ${current} = ${rows.map(term).join("")}.` : `AC ${current}.`)
      : "AC unavailable.";
    const lines = [];
    const conditional = String(ac.conditional_note || "").trim();
    if (conditional && !/^no conditional/i.test(conditional)) lines.push(`Only sometimes: ${conditional}`);
    if (number(live?.armor_class)) lines.push("Cover and defenses against one attack are checked when that attack resolves.");
    return {title: "Armor Class", headline, lines,
            full: {label: "Full calculation", text: armorBreakdown(ac, live), open: false}};
  }

  return {armorBreakdown, armorCard, isPlaceholderName, resolveOwnerFinalName};
});
