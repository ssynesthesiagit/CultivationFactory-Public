// The buffs to cast before a fight: one fold for each ability, its choices inside. Kept apart from the page so the
// titles can be checked without a browser.
export function createPrefightRow(option, cost, documentRef = document, heading = "") {
  const row = documentRef.createElement("label");
  row.className = "tt-prefight-row";
  const tick = documentRef.createElement("input");
  tick.type = "checkbox";
  const text = documentRef.createElement("span");
  text.textContent = [choiceName(option, heading), cost, option.duration].filter(Boolean).join(" · ");
  if (option.description) row.title = `${option.name} (${cost}; ${option.duration})\n\n${option.description}`;
  row.append(tick, text);
  return {row, tick};
}

// An option's name under its ability's heading. The price stands beside it, so the name does not repeat it.
export function choiceName(option, heading) {
  const name = option.name.replace(/ \(\d+ [CS]P\)/g, "");
  return heading && name.startsWith(heading) ? name.slice(heading.length).replace(/^(: | \+ | )/, "") : name;
}

export function groupPrefight(options) {
  const groups = new Map();
  for (const option of options) {
    const key = (option.variant?.base_key || option.action_id).split(/[#+]/)[0];
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(option);
  }
  return [...groups.values()].map(rows => {
    const [first] = rows, stem = first.name.split(": ")[0];
    const shared = rows.length > 1 && rows.every(row => row.name.startsWith(`${stem}: `));
    return {name: shared ? stem : choiceName({name: first.variant?.base_label || first.name}, ""), rows};
  });
}

// One fold per ability; its heading also names what is chosen inside. `refresh` renames the headings after a tick.
export function renderPrefightList(doc, options, chosen, renderRow) {
  const headings = [];
  const nodes = groupPrefight(options).map(group => {
    const fold = doc.createElement("details");
    fold.className = "attack-group action-variant-group";
    const heading = doc.createElement("summary");
    const rows = doc.createElement("div");
    rows.className = "attack-chips";
    for (const option of group.rows) rows.appendChild(renderRow(option, group.name));
    fold.append(heading, rows);
    headings.push(() => {
      const picked = group.rows.filter(option => chosen(option.action_id)).map(option => choiceName(option, group.name) || "chosen");
      heading.textContent = group.name + (picked.length ? ` · ${picked.join(" and ")}` : "");
    });
    return fold;
  });
  const refresh = () => headings.forEach(write => write());
  refresh();
  return {nodes, refresh};
}
