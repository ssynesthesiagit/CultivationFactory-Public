// The New-map window: a wish in plain words or a picked place becomes a map, shown on the game's own board.
// The fight setup and the map editor open it; what happens with a map that is liked is theirs (keep, edit, fight).
import {api, enc} from "./api.js";
import {h, icon, put} from "./dom.js";
import {createBoard} from "./board.js";
import {boardMap, startTokens, objectToken} from "./map-doc.js";
import {editorLightPreview} from "./mapeditor-light.js";
import {previewTerrainZones} from "./mapeditor-zones.js";

const SIZES = {"": "Any", small: "Small", medium: "Medium", large: "Large"};
const save = doc => api("/api/tabletop/maps", {body: {map: doc}});
let opened = null;

/** kept(saved) after each save; edit(doc) and fight(saved) close the window. */
export async function openNewMap(uses) {
  opened ||= build(await Promise.all([api("/api/land"), api("/api/tabletop/terrains")]));
  opened(uses);
}

function build([{places}, {terrains}]) {
  let uses, plan = null, doc = null, kept = null, turn = 0, board = null, painted = null;

  const wish = h("textarea", {class: "tt-input", rows: 3, maxlength: 600, placeholder: "A foggy bamboo shrine by a river with a broken bridge", "aria-label": "What the place looks like"});
  const go = h("button", {class: "tt-tool tt-primary", type: "submit"}, "Make it");
  const ask = h("form", {class: "nm-wish", onsubmit: event => { event.preventDefault(); wished(); }}, h("h3", {}, "Describe a place"), wish, go);
  const tile = (id, label) => h("button", {class: "tt-tile nm-place", type: "button", dataset: {place: id}, onclick: () => picked(id)},
    h("img", {src: `/static/tabletop/places/${id || "surprise"}.webp`, alt: "", loading: "lazy"}), h("span", {}, label));
  const tiles = h("div", {class: "nm-places"}, tile("", "Surprise me"), places.map(place => tile(place.id, place.label)));
  const sizes = h("fieldset", {class: "nm-sizes", "aria-label": "Size"},
    Object.entries(SIZES).map(([size, label]) => h("label", {}, h("input", {type: "radio", name: "nmSize", value: size, checked: !size}), h("span", {}, label))));
  const viewport = h("div", {class: "nm-board"}), said = h("p", {class: "nm-said", role: "status"});
  const name = h("h3", {}), about = h("p", {class: "tt-muted"});
  const button = (label, act, more = "") => h("button", {class: `tt-tool ${more}`, type: "button", onclick: act}, label);
  const another = button("Another one", () => make(plan)), edit = button("Edit", async () => { dialog.close(); uses.edit(doc); }, "nm-edit");
  const keep = button("Save", kindly(keepIt)), fight = button("Fight here", kindly(async () => { await keepIt(); dialog.close(); uses.fight(kept); }), "tt-primary");
  const result = h("section", {class: "nm-result", "aria-label": "The map"}, h("div", {class: "nm-stage"}, viewport, said),
    h("div", {class: "nm-foot"}, h("div", {class: "nm-words"}, name, about), h("div", {class: "nm-acts"}, another, edit, keep, fight)));
  const dialog = h("dialog", {class: "tt-dialog nm", "aria-labelledby": "nmTitle", onclose: () => { turn++; dialog.classList.remove("is-busy"); dialog.classList.toggle("is-asked", !!doc); put(said, ""); }},
    h("form", {method: "dialog", class: "tt-dialog-close"}, h("button", {class: "tt-tool", "aria-label": "Close"}, icon("close"))),
    h("h2", {id: "nmTitle", tabindex: -1, autofocus: true}, "New map"),
    h("div", {class: "nm-body"}, h("div", {class: "nm-form"}, ask, h("h3", {}, "Or pick one"), tiles, h("h3", {}, "Size"), sizes), result));
  document.body.append(dialog);

  const size = () => { const {value} = sizes.querySelector(":checked"); return value ? {size: value} : {}; };
  /** Says what is being waited for; a newer request takes the place of an older one. */
  async function work(words, job, late) {
    const mine = ++turn, slow = late && setTimeout(() => mine === turn && put(said, late), 9000);
    dialog.classList.add("is-asked", "is-busy");
    put(said, words);
    result.scrollIntoView({block: "nearest"});
    try { const answer = await job(); return mine === turn ? answer : null; }
    catch (error) { if (mine === turn) { put(said, error.message); dialog.classList.add("is-stuck"); } return null; }
    finally { clearTimeout(slow); if (mine === turn) dialog.classList.remove("is-busy"); }
  }
  function kindly(act) { return async () => { try { await act(); } catch (error) { put(said, error.message); } }; }

  async function wished() {
    if (!wish.value.trim()) { wish.focus(); return; }
    mark(null);
    const said = await work("The AI is reading your wish …", () => api("/api/land/plan", {body: {wish: wish.value.trim()}}), "The AI is still busy, perhaps with the Story. You can wait, or pick a place: that needs no AI.");
    if (said) await make({...said, ...size()});
  }
  function picked(id) { mark(id); return make({...(id && {place: id}), ...size()}); }
  const mark = id => { for (const node of tiles.children) node.setAttribute("aria-pressed", node.dataset.place === id); };

  async function make(next) {
    const made = await work("Laying out the map …", () => api("/api/land/map", {body: {plan: next}}));
    if (!made) return;
    plan = next; doc = made; kept = null;
    dialog.classList.remove("is-stuck");
    dialog.classList.add("has-map");
    put(name, doc.display_name); put(about, doc.description); put(keep, "Save"); keep.disabled = false;
    if (await work("Painting it …", () => new Promise(done => { painted = () => done(true); show(); }))) put(said, "");
  }
  function show() {
    board ||= createBoard(viewport, {onReady: () => painted()});
    const {cells, map} = boardMap(doc);
    board.setMap(map);
    board.setLight(editorLightPreview(doc), null, {preview: true});
    board.setZones(previewTerrainZones(doc.materials, terrains, doc.natural_haze));
    board.setTokens([...startTokens(doc), ...doc.objects.map(object => objectToken(object, object.name || "Door", cells.blocked))]);
    requestAnimationFrame(() => board.fit());
  }
  async function keepIt() {
    if (kept) return;
    kept = await save(doc);
    put(keep, "Saved"); keep.disabled = true;
    uses.kept(kept);
  }
  return next => { uses = next; dialog.showModal(); };
}
