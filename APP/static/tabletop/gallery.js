// A searchable box of pictures to pick one from: the map editor's grounds, walls and scenery.
import CATALOG from "../scene/catalog.json" with {type: "json"};

export const pictureOf = file => `/static/scene/${file}?${CATALOG.version}`;

// rows: [{value, names, label, hint, group, picture, search}]; onPick(value). show(name) marks the one in use.
export function gallery(node, rows, onPick) {
  node.innerHTML = `<input type="search" class="me-input me-gallery-find" placeholder="Search" aria-label="Search">`;
  const box = document.createElement("div"), buttons = new Map(), heads = [];
  box.className = "me-gallery";
  let head = null;
  for (const row of [...rows].sort((a, b) => order(a) - order(b))) {
    if (row.group && head?.group !== row.group) { head = {group: row.group, node: document.createElement("h3"), rows: []}; head.node.textContent = row.group; heads.push(head); box.append(head.node); }
    const button = document.createElement("button"), image = document.createElement("img");
    button.type = "button"; button.className = `me-pick${row.picture.includes("/ground/") ? " is-ground" : ""}`; button.title = row.hint || row.label;
    image.loading = "lazy"; image.alt = row.label; image.src = row.picture;
    button.append(image);
    button.addEventListener("click", () => onPick(row.value));
    button.words = [row.label, row.group, ...(row.search || [])].join(" ").toLowerCase();
    head?.rows.push(button);
    for (const name of [row.value, ...(row.names || [])]) buttons.set(name, button);
    box.append(button);
  }
  node.append(box);
  node.firstChild.addEventListener("input", event => {
    const wanted = event.target.value.trim().toLowerCase();
    for (const button of new Set(buttons.values())) button.hidden = !button.words.includes(wanted);
    for (const {node: title, rows: own} of heads) title.hidden = own.every(button => button.hidden);
  });
  function order(row) { return rows.findIndex(other => other.group === row.group); }
  return {
    pick: onPick,
    show(name) { for (const button of new Set(buttons.values())) button.setAttribute("aria-pressed", String(button === buttons.get(name))); },
  };
}
