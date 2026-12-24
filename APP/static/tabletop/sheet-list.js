// The list of characters: the sheet window opened without a character, or for one that cannot be shown.
import "../character_search.js?v=search1-1";

export async function showList({h, $, fetchJson}, message) {
  const status = h("p", {class: "muted", role: "status"}, "Loading characters…");
  const card = h("main", {class: "character-list"}, h("h1", null, "Character sheets"),
    h("nav", {class: "elsewhere", "aria-label": "Elsewhere"}, h("a", {class: "btn", href: "/create"}, "New character"), h("a", {class: "btn", href: "/tabletop"}, "Fights"), h("a", {class: "btn", href: "/story"}, "The Story")),
    h("p", null, message), status);
  $("sheet").replaceChildren(card);
  let list;
  try { list = await fetchJson("/api/combat/factory-characters"); }
  catch { status.textContent = "Could not load the character list. Reload the page to try again."; return; }
  const rows = list.map(c => h("li", null, h("a", {href: `${location.pathname}?project=${encodeURIComponent(c.project_id)}`}, h("b", null, c.display_name), h("span", null, `CL ${c.cultivation_level} ${c.path || ""}`))));
  const filter = () => {
    for (const row of rows) row.hidden = !globalThis.CharacterSearch.matches(input.value, [row.textContent]);
    const shown = rows.filter(row => !row.hidden).length;
    status.textContent = shown ? `${shown} of ${rows.length} characters` : `No characters match “${input.value}”`;
  };
  const input = h("input", {type: "search", class: "input", "aria-label": "Search characters", placeholder: "Search characters", autocomplete: "off", oninput: filter});
  status.before(input);
  card.append(h("ul", null, rows));
  filter();
}
