// The table under a thumb: tapping, dragging and pinching the map, which fighters stay in view, and the panels that open over
// its lower half. phone.css holds the layout, and its media query decides for both files when the screen is small.
import {CELL} from "./board.js";
import {h} from "./dom.js";
import {ECONOMY_LABELS, facts} from "./entries.js";
import {rulerMeasure} from "./ruler.js";

const THUMB = 44, HOLD_MS = 500, ZOOM = THUMB / CELL; // a square is never smaller than a thumb needs
const OUTCOMES = [["DAMAGE_COMMITTED", "HEALING_APPLIED"], ["REACTION_RESOLVED"], ["ATTACK_ROLLED", "SAVE_ROLLED"]];
const $ = selector => document.querySelector(selector);
const capital = word => word[0] + word.slice(1).toLowerCase();
const same = (a, b) => a && b && a.x === b.x && a.y === b.y;

export function createPhone(table) {
  const {app, board, actors, actorById, isOwned, liveOf} = table;
  const screen = matchMedia($("#ttPhoneCss").media), stage = $(".tt-stage"), aimPanel = $("#ttAim");
  const story = $(".tt-story"); // its thinking page stays open while the computer's turns run, unless it stands beside the map
  const following = () => document.body.dataset.drawer === "log" && story.dataset.page === "thinking" && story.getBoundingClientRect().left < stage.offsetWidth;
  const floor = () => following() ? story.getBoundingClientRect().top : innerHeight; // the dice land on the map above it
  const inView = () => actors().filter(actor => actor.position && board.tokenNode(actor.entity_id)?.matches(":not(.is-hidden)"));
  const mine = () => actorById(app.menu?.actor_id) || actors().find(actor => isOwned(actor));

  let returning = false; // the camera follows an ability to its target, then comes back
  let aimed = null, turn = ""; // the fighter you tapped, for the ability that follows

  // ---------------------------------------------------------------- panels: one open at a time
  function open(name = "") {
    const now = document.body.dataset.drawer || "";
    if (now === name) return;
    document.body.dataset.drawer = name;
    for (const button of document.querySelectorAll("[data-opens][aria-expanded]")) button.setAttribute("aria-expanded", String(button.dataset.opens === name));
    if (name || !aimed) return;
    aimed = null;
    if (app.menu) table.select(app.menu.actor_id);
    if (!returning) frame();
  }
  document.addEventListener("click", event => {
    const opener = event.target.closest("[data-opens]");
    if (opener) open(document.body.dataset.drawer === opener.dataset.opens ? "" : opener.dataset.opens);
    else if (event.target.closest(".tt-dock-items")) open();
  });
  document.addEventListener("keydown", event => { if (event.key === "Escape") open(); });
  const swipe = (node, wanted, act) => {
    let from = 0;
    node.addEventListener("touchstart", event => { from = event.touches[0].clientY; }, {passive: true});
    node.addEventListener("touchend", event => { if ((event.changedTouches[0].clientY - from) * wanted > THUMB) act(); });
  };
  swipe($("#ttSaid"), 1, () => open("log"));
  swipe($(".tt-story-head"), -1, () => open());

  // ---------------------------------------------------------------- the map under a finger
  const touches = new Map();
  let start = null, moved = false, holding = 0;
  const middle = () => {
    const [a, b = a] = touches.values();
    return {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, apart: Math.hypot(a.x - b.x, a.y - b.y)};
  };
  const tokenUnder = point => document.elementFromPoint(point.clientX, point.clientY)?.closest(".tt-token")?.dataset.tokenId;
  const on = (type, handle) => board.viewport.addEventListener(type, event => {
    if (event.pointerType !== "touch") return;
    event.stopImmediatePropagation(); // the map's own handlers are for a mouse
    handle(event);
  }, {capture: true});
  on("pointerdown", event => {
    touches.set(event.pointerId, {x: event.clientX, y: event.clientY});
    board.viewport.setPointerCapture(event.pointerId);
    board.closeHoverCard();
    moved = touches.size > 1;
    start = middle();
    returning = false;
    clearTimeout(holding);
    const {clientX, clientY} = event, tokenId = tokenUnder(event);
    if (!moved) holding = setTimeout(() => { moved = true; board.showTip({clientX, clientY, buttons: 0, tokenId}); }, HOLD_MS);
  });
  on("pointermove", event => {
    if (!touches.has(event.pointerId)) return;
    touches.set(event.pointerId, {x: event.clientX, y: event.clientY});
    const now = middle();
    if (!moved && Math.hypot(now.x - start.x, now.y - start.y) < 8) return;
    moved = true;
    clearTimeout(holding);
    if (start.apart) board.zoomBy(now.apart / start.apart, start.x, start.y);
    const {width, height} = board.viewport.getBoundingClientRect(), {x, y, zoom} = board.view;
    board.centerOn((width / 2 - x - now.x + start.x) / (CELL * zoom) - .5, (height / 2 - y - now.y + start.y) / (CELL * zoom) - .5);
    start = now;
  });
  const lift = event => {
    if (!touches.delete(event.pointerId)) return;
    clearTimeout(holding);
    if (touches.size) start = middle();
    else if (!moved && event.type === "pointerup") tap({clientX: event.clientX, clientY: event.clientY, shiftKey: false});
  };
  on("pointerup", lift);
  on("pointercancel", lift);
  on("pointerleave", () => {});
  board.viewport.addEventListener("touchend", event => event.preventDefault(), {passive: false}); // the tap is answered: no click follows it

  function tap(point) {
    const cell = board.cellAt(point.clientX, point.clientY), id = tokenUnder(point);
    if (!cell) return open();
    if (!id && board.view.zoom < ZOOM - .01) return board.zoomBy(ZOOM / board.view.zoom, point.clientX, point.clientY); // too small to hit: come closer first
    // An area covers more than its square: the first tap shows what it reaches, the second one uses it.
    if (reach(cell).length > 1 && !same(app.hoverCell, cell)) return preview(cell);
    if (app.targeting || app.mapPick) return id ? table.tapToken(id, point) : table.tapCell(cell);
    if (id) return id === app.menu?.actor_id ? open(document.body.dataset.drawer ? "" : "list") : table.tapToken(id, point);
    // With a panel open the tap only puts it away, so that no one moves by accident.
    if (document.body.dataset.drawer) open(); else table.tapCell(cell);
  }

  const aims = cell => app.targeting?.areas.filter(option => same(option.area.center, cell)) || [];

  function reach(cell) {
    const [aim] = aims(cell), pick = app.mapPick, option = pick?.options.get(`${cell.x},${cell.y}`);
    return aim?.area.affected_cells || option && pick.prompt.choice.map_pick?.areas?.[option.id] || [];
  }

  function preview(cell) {
    table.hoverCell(cell);
    const cells = reach(cell), known = aims(cell).flatMap(option => option.reaches || []);
    const hit = inView().filter(actor => aims(cell)[0]?.reaches ? known.includes(actor.entity_id) : cells.some(place => same(place, actor.position)));
    const hint = $("#ttHint");
    hint.querySelectorAll(".tt-use-here").forEach(node => node.remove());
    hint.firstChild.textContent = hit.length ? `Reaches ${hit.map(actor => actor.display_name).join(", ")}` : "Reaches no one you can see";
    hint.firstChild.after(h("button", {type: "button", class: "tt-use-here", onclick: () => table.tapCell(cell)}, "Use here"));
  }

  // ---------------------------------------------------------------- the camera
  // `panel`: what hides the bottom of the map, or on its side the right of it.
  function frame(focus = framed(), panel = following() && story) {
    const map = board.viewport.getBoundingClientRect(), {width, height} = map, over = panel && panel.getBoundingClientRect();
    const beside = over && over.top <= map.top, wide = beside ? Math.min(width, over.left - map.left) : width;
    const free = over && !beside && over.left < map.right ? Math.min(height, over.top - map.top) : height;
    const spots = focus.map(actor => ({x: actor.position.x, y: actor.position.y, size: actor.footprint?.width_cells || 1}));
    if (!spots.length) return board.fit();
    board.glide(() => {
      const ends = axis => [Math.min(...spots.map(s => s[axis])), Math.max(...spots.map(s => s[axis] + s.size))];
      const [[left, right], [top, bottom]] = [ends("x"), ends("y")];
      const zoom = Math.max(ZOOM, Math.min(1, wide / ((right - left + .6) * CELL), free / ((bottom - top + .6) * CELL)));
      board.zoomBy(zoom / board.view.zoom);
      // Too far apart for one picture: lean towards the others and keep the first just inside.
      const centre = (from, to, first, size) => {
        const room = size / (CELL * zoom), most = room < to - from + .5 ? Math.max(0, room / 2 - 1.2) : Infinity;
        return Math.min(first + most, Math.max(first - most, (from + to) / 2 - .5));
      };
      board.centerOn(centre(left, right, spots[0].x, wide) + (width - wide) / 2 / (CELL * zoom), centre(top, bottom, spots[0].y, free) + (height - free) / 2 / (CELL * zoom));
    });
  }

  // Whoever acts now, with the fighter they matter to: the nearest foe on your turn, you on theirs.
  function framed() {
    const seen = inView(), acting = seen.find(actor => actor.entity_id === table.actingId()) || seen.find(isOwned) || seen[0];
    if (!acting) return [];
    if (!isOwned(acting)) return [acting, ...seen.filter(isOwned).slice(0, 1)];
    const foes = seen.filter(actor => actor.active && ![2, table.teamIndex(acting)].includes(table.teamIndex(actor)));
    const away = actor => rulerMeasure(acting.position, actor.position).cells;
    return [acting, ...foes.sort((a, b) => away(a) - away(b)).slice(0, 1)];
  }

  // A fighter outside the picture has a button at the edge it stands behind.
  const edges = h("div", {class: "tt-edges"});
  let marking = 0;
  stage.append(edges);
  function markEdges() {
    if (!screen.matches || marking) return;
    marking = requestAnimationFrame(() => {
      marking = 0;
      if (!app.state) return;
      const {left, top, width, height} = board.viewport.getBoundingClientRect(), {x, y, zoom} = board.view, half = THUMB / 2;
      edges.replaceChildren(...inView().filter(actor => actor.active).flatMap(actor => {
        const at = {x: x + (actor.position.x + .5) * CELL * zoom, y: y + (actor.position.y + .5) * CELL * zoom};
        if (at.x > 0 && at.y > 0 && at.x < width && at.y < height) return [];
        const clamp = (value, most) => `${Math.min(most - half, Math.max(half, value))}px`;
        return h("button", {type: "button", "aria-label": `Show ${actor.display_name}`, style: {left: clamp(at.x, width), top: clamp(at.y, height)},
          onclick: () => table.tapToken(actor.entity_id, {clientX: left + at.x, clientY: top + at.y})}, table.faceOf(actor));
      }));
    });
  }

  // ---------------------------------------------------------------- what just happened: writes it, and returns its entry in the story
  function say(feed) {
    const item = [...feed.children].findLast(row => row.matches(":not(.is-step, [hidden])") && row.textContent);
    if (!item) return null;
    // Who did what, and under it what came of it: hit points if any changed, else a reaction, else the roll. The log has the rest.
    const parts = item.summaryParts || [], head = parts.find(part => part.head)?.head;
    const came = OUTCOMES.map(types => parts.filter(({row}) => types.includes(row?.event_type))).find(rows => rows.length) || parts.filter(part => part.audience);
    $("#ttSaid").replaceChildren(...head
      ? [h("span", null, `${head.actor === actorById(table.actingId())?.display_name ? "" : `${head.actor}: `}${head.ability}${head.targets ? ` → ${head.targets}` : ""}`),
        h("b", null, came.map(({text}, index) => index < came.length - 1 ? text.replace(/ \(\d+ HP left\)/, "") : text).join(" "))]
      : [parts.map(part => part.text).join(" ") || item.textContent]);
    return item;
  }

  // ---------------------------------------------------------------- a foe first, then the ability

  async function aim(id) {
    const target = actorById(id), menu = app.menu, me = menu && actorById(menu.actor_id);
    if (!target) return;
    open("aim");
    aimed = id;
    const friend = me && table.teamIndex(me) === table.teamIndex(target), body = h("div", {class: "tt-aim-body"});
    aimPanel.replaceChildren(h("header", null, table.faceOf(target), h("div", null, h("strong", null, target.display_name), h("small", null, standing(target, me))),
      h("button", {type: "button", class: "btn", onclick: () => { open("look"); }}, "Details"),
      h("button", {type: "button", class: "icon-btn", "aria-label": "Close", onclick: () => open()}, "✕")), body);
    if (menu) {
      body.append(h("p", {class: "tt-muted"}, "Looking at what reaches…"));
      // Only what can be aimed at this side is asked for; an area is placed on the map instead.
      const other = ["SELF", "CELL", undefined, friend ? "HOSTILE_ENTITY" : "ALLY_OR_SELF"];
      await Promise.all(menu.actions.filter(group => group.lazy && !other.includes(group.target_kind)).map(table.choices));
      if (aimed !== id) return;
      if (app.menu) body.replaceChildren(...waysAt(id, friend));
    }
    frame([target, ...(me ? [me] : [])], aimPanel);
  }

  function standing(target, me) {
    const hp = target.hit_points, away = me && target !== me && rulerMeasure(me.position, target.position).feet;
    return [target.life_state ? "Down" : hp.maximum ? `${hp.current} of ${hp.maximum} HP` : `${hp.current} HP`, away && `${away} ft away`,
      ...liveOf(target).conditions.filter(row => row.tone === "harmful").map(row => row.display_name)].filter(Boolean).join(" · ");
  }

  // The character's own abilities, in its own words, with the server's reading of each one against this target.
  function waysAt(id, friend) {
    const groups = new Map(app.menu.actions.flatMap(group => [[group.source_definition_id, group], [group.alias_of, group]]));
    const hits = [], places = [];
    for (const entry of app.docks.get(app.menu.actor_id).view.entries()) {
      const ways = entry.ways.filter(way => !way.now.refusal).map(way => ({way, group: groups.get(way.now.row.combat?.source_definition_id)}));
      if (ways.some(({group}) => group?.target_kind === "CELL")) {
        if (ways[0].way.now.row.detail?.area) places.push({entry, ...ways[0]}); // a step or a wall is no answer to a foe
        continue;
      }
      const aimedAt = ways.map(row => ({...row, option: row.group?.options?.find(option => option.target_ids.includes(id))})).filter(row => row.option);
      if (aimedAt.length) hits.push({entry, ways: aimedAt, damage: Math.max(...aimedAt.map(({way, option}) => way.now.row.detail?.damage && (option.roll_previews?.[id]?.expected_damage ?? option.expected_damage) || 0)),
        mode: aimedAt[0].option.roll_previews?.[id]?.mode || ""});
    }
    hits.sort((a, b) => (a.mode === "DISADVANTAGE") - (b.mode === "DISADVANTAGE") || b.damage - a.damage);
    const best = hits.slice(0, 4), rest = hits.slice(4), cards = rows => rows.map(card);
    return [...cards(best), rest.length && h("details", null, h("summary", null, `${rest.length} more`), cards(rest)),
      !hits.length && h("p", null, `Nothing you have ready ${friend ? "helps" : "reaches"} ${actorById(id).display_name} from here.`),
      !friend && places.length && h("div", {class: "tt-aim-places"}, h("h3", null, "Placed on the map"),
        places.map(({entry, way}) => h("button", {type: "button", class: "btn", onclick: event => table.press(way.now.row, event.currentTarget)}, entry.name))),
      h("button", {type: "button", class: "btn btn-quiet", onclick: () => open("list")}, "All abilities")].filter(Boolean);
  }

  function card({entry, ways, damage, mode}) {
    const press = row => event => table.press(row, event.currentTarget), {row} = ways[0].way.now;
    // The Attack action may hold several attacks: all on this foe, or one now and the rest elsewhere.
    const buttons = ways.flatMap(({way}) => way.now.ask
      ? [[`All ${way.now.ask.attacks} attacks`, way.now.ask.allRow], ["One attack", way.now.ask.eachRow]].map(([text, to]) => [ways.length > 1 ? `${way.label}: ${text}` : text, to])
      : [[way.label, way.now.row]]);
    const title = [h("strong", null, entry.name), damage > 0 && h("span", {class: "tt-aim-damage"}, "about ", h("b", null, Math.round(damage)), " damage"),
      h("span", {class: "facts"}, /ADVANTAGE/.test(mode) && h("b", {class: `is-${mode.toLowerCase()}`}, capital(mode)),
        ways.length === 1 && entry.ways.length > 1 && h("span", null, ways[0].way.label), // which of its ways reaches
        row.economy !== "ACTION" && h("span", null, ECONOMY_LABELS[row.economy]),
        facts(row, entry.section).filter(([kind]) => kind !== "type").map(([, text]) => h("span", null, text)))];
    if (buttons.length === 1) return h("button", {type: "button", class: "tt-aim-card", onclick: press(buttons[0][1])}, title);
    return h("article", {class: "tt-aim-card"}, title, h("div", {class: "tt-aim-ways"}, buttons.map(([text, to]) => h("button", {type: "button", class: "btn", onclick: press(to)}, text))));
  }

  // ---------------------------------------------------------------- after every change of the fight
  const recent = id => JSON.parse(localStorage.getItem(`tt-recent:${id}`) || "[]");

  function pressed(row, node, id) {
    if (row.id === "turn:end" || node?.closest(".options, .tools")) return;
    returning = Boolean(aimed) && !node?.closest(".tt-aim-places"); // an area is placed with both of you in view
    if (row.kind !== "roll") localStorage.setItem(`tt-recent:${id}`, JSON.stringify([row.id, ...recent(id).filter(other => other !== row.id)].slice(0, 6)));
    open();
  }

  // Ending a turn with the Action unused takes a second tap on the same button.
  function asksFirst(button) {
    if (!screen.matches || button.classList.contains("is-unsure") || !mine().turn_state?.action) return false;
    const label = button.textContent;
    button.classList.add("is-unsure");
    button.textContent = "Action unused. End anyway?";
    setTimeout(() => { button.classList.remove("is-unsure"); button.textContent = label; }, 4000);
    return true;
  }

  function update() {
    if (!screen.matches) return;
    const now = [table.actingId(), Boolean(app.menu), ...framed().slice(0, 1).map(actor => `${actor.position.x},${actor.position.y}`)].join();
    if (turn !== now) { turn = now; returning = false; if (app.menu || story.dataset.page !== "thinking") open(); frame(); }
    else if (returning && app.menu) setTimeout(() => { if (returning) { returning = false; frame(); } }, 1400);
    else if (document.body.dataset.drawer === "aim" && !app.busy) void aim(aimed);
    markEdges();
  }

  const quick = view => { if (screen.matches && app.menu) view.showQuick(recent(app.menu.actor_id), 6); };

  return {quick, floor, get on() { return screen.matches; }, get target() { return aimed; }, update, frame, aim, say, pressed, asksFirst, markEdges};
}
