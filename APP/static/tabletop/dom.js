// The few DOM helpers the character sheet's parts share.
let tips = null; // sheet-tips.js: nothing it holds is needed to draw a sheet

/** Build an element. `tip` (text, or a function returning what sheet-tips.js reads) gives it the shared hover card. */
export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "title") el.dataset.tip = value;
    else if (key === "tip") {
      Object.assign(el.dataset, {tip: "", tipFrom: "tipText"});
      el.tipText = () => tips.tipText(value());
      el.tipCard = (doc, options) => tips.tipCard(value(), doc, options);
    }
    else if (key === "tipCard") el.tipCard = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key === "style") for (const [name, v] of Object.entries(value)) el.style.setProperty(name, v);
    else if (typeof value === "function") el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...kids.flat(Infinity).filter(kid => kid != null && kid !== false && kid !== ""));
  const control = "a,button,input,select,textarea,summary,[tabindex]";
  // A card on plain text would open only under a pointer: Tab stops there too.
  if (el.dataset?.tip !== undefined && !el.matches?.(control) && !el.querySelector?.(control)) el.tabIndex = 0;
  return el;
}

/** The Factory answers only its own computer. A phone reaches it through a relay, which passes less: do not offer the rest there. */
export const relayed = () => !["127.0.0.1", "localhost"].includes(location.hostname);

const ICONS = {
  up: "M7.4 15.4 12 10.8l4.6 4.6L18 14l-6-6-6 6z",
  down: "M7.4 8.6 12 13.2l4.6-4.6L18 10l-6 6-6-6z",
  trash: "M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
  close: "M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
  search: "M10 3a7 7 0 0 1 5.6 11.2l5.1 5.1-1.4 1.4-5.1-5.1A7 7 0 1 1 10 3zm0 2a5 5 0 1 0 0 10 5 5 0 0 0 0-10z",
  ok: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-2 15-5-5 1.4-1.4 3.6 3.6 7.6-7.6L19 8l-9 9z",
  error: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z",
  sheet: "M6 2h9l5 5v15H4V2h2zm0 2v16h12V8h-4V4H6zm2 7h8v2H8v-2zm0 4h8v2H8v-2z",
  person: "M12 4a4 4 0 1 1 0 8 4 4 0 0 1 0-8zm0 10c4.4 0 8 1.8 8 4v2H4v-2c0-2.2 3.6-4 8-4z",
  info: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zm-1 6v7h2v-7h-2zm0-3v2h2V7h-2z",
};

export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

export const signed = n => (Number(n) || 0) < 0 ? `−${Math.abs(n)}` : `+${Number(n) || 0}`;

/** Write a node's text only when it changed. */
export function put(node, text) {
  if (node.shown !== text) { node.shown = text; node.textContent = text; }
}

async function loadTips() { return tips = await import("./sheet-tips.js?v=tablelook1"); }

/** The words of the hover cards come with the first pointer or focus, and then answer the event that asked for them. */
export function armTips(card) {
  const load = async event => {
    for (const type of ["pointerover", "focusin"]) document.removeEventListener(type, load);
    (await loadTips()).bindCards(card);
    if (event.pointerType === "touch" && !event.target.closest?.("[data-tip-click]")) return; // a tap has its own answer
    if (event.target.isConnected && event.target.matches?.(":hover, :focus")) event.target.dispatchEvent(new event.constructor(event.type, event));
  };
  for (const type of ["pointerover", "focusin"]) document.addEventListener(type, load);
}
