import {api, enc} from "./api.js";
import {h, icon, signed} from "./dom.js";
import {fighterPicker} from "./fighter-picker.js";
import {setupControlHtml, savePlayer} from "./seats.js";
import {canAddFighter} from "./limits.js";
import {pictureOf} from "./gallery.js";
import catalog from "../scene/catalog.json" with {type: "json"};

const $ = id => document.getElementById(id);
const base = "/api/tabletop/dungeons";
const runUrl = id => `/tabletop/dungeons?run=${enc(id)}`;
const fightUrl = id => `/tabletop?match=${enc(id)}`;
const terrain = id => catalog.ground.find(row => row.id === id || row.aka?.includes(id));
const pretty = key => key.replaceAll("_", " ").replace(/^./, c => c.toUpperCase());
// A run learns how its fight ended when it is opened, so the list says the same for both.
const status = {exploring: "Under way", fighting: "Under way", won: "Victory", left: "Walked out", lost: "Expedition ended"};
const appearance = window.TianxiaAppearance;
$("look").append(...appearance.STYLES.map(item => new Option(item.name, item.id)));
$("look").value = appearance.current().style;
$("look").onchange = () => appearance.setStyle($("look").value);
appearance.onChange(() => { $("look").value = appearance.current().style; });

/** `from`: the control that was pressed. What came of it is shown in the same card. */
async function load(path, body, from) {
  const main = document.querySelector("main");
  main.inert = true;
  $("error").textContent = "";
  try {
    const data = await api(path, {body});
    if (!data.id) return setup(data);
    if (path === base) history.replaceState(null, "", runUrl(data.id));
    if (body && data.match) return location.assign(fightUrl(data.match));
    const card = from?.closest(".thing, #landing, #bag"), top = card?.getBoundingClientRect().top;
    const below = !stood.startsWith(`${data.depth} `);
    showRun(data, card?.id);
    if (!body) return;
    if (below) return window.scrollTo(0, 0);
    const now = $("result").closest(".thing, #landing, #bag");
    if (now) window.scrollBy(0, now.getBoundingClientRect().top - top);
    $("result").scrollIntoView({block: "nearest"});
  } catch (error) {
    $("error").textContent = error.message;
    $("error").scrollIntoView({block: "nearest"});
  } finally {
    $("working").textContent = "";
    main.inert = false;
  }
}

function choices(container, name, rows, selected) {
  for (const row of rows) {
    const choose = () => {
      $(name + "Note").textContent = row.about;
      if (row.color) document.body.style.setProperty("--stone", row.color);
    };
    $(container).append(h("label", {},
      h("input", {type: "radio", name, value: row.id, checked: row.id === selected, onchange: choose}),
      row.name));
    if (row.id === selected) choose();
  }
}

function player(row, teamPlayers) {
  const control = h("select", {class: "player", "aria-label": "Who plays " + (row.display_name || row.name)});
  control.innerHTML = setupControlHtml(providers);
  control.value = teamPlayers?.get(row.project_id) || row.who_plays || "MANUAL";
  if (!control.value) control.value = "LOCAL_AUTO";
  if (teamPlayers?.has(row.project_id)) teamPlayers.set(row.project_id, control.value);
  control.onchange = async () => {
    teamPlayers?.delete(row.project_id);
    const main = document.querySelector("main");
    main.inert = true;
    try { await savePlayer(row, control.value); }
    catch (error) { $("error").textContent = error.message; }
    finally { main.inert = false; }
  };
  return control;
}

function setup(data) {
  $("setup").hidden = false;
  $("seed").value = data.seed;
  $("level").value = data.level;
  const styles = $("styles");
  const groups = new Map();
  for (const row of data.styles) {
    if (!groups.has(row.land)) groups.set(row.land, h("optgroup", {label: pretty(row.land)}));
    groups.get(row.land).append(new Option(row.name, row.id));
  }
  styles.append(...groups.values());
  styles.onchange = () => {
    const row = data.styles.find(r => r.id === styles.value);
    const invent = styles.value === "invent";
    $("wish").disabled = $("wish").hidden = !invent;
    $("custom").hidden = !row;
    $("pins").replaceChildren();
    $("styleNote").textContent = row?.about || (invent ? "The game master will write a new place and keep it here." : "The seed chooses the place and its inhabitants.");
    if (!row) return;
    document.body.style.setProperty("--stone", row.color);
    for (const [name, values] of Object.entries(row.pins)) {
      const select = h("select", {name}, new Option("Let the seed choose", ""));
      for (const v of values) select.append(new Option(name === "denizens" ? data.companies[v] : pretty(v), v));
      $("pins").append(h("label", {}, pretty(name), select));
    }
  };
  styles.onchange();
  choices("difficulties", "difficulty", data.difficulties, "standard");
  const fighters = new Map(data.fighters.map(row => [row.project_id, row]));
  let party = data.party;
  const teamPlayers = new Map();
  let choseLevel = false;
  $("level").oninput = () => { choseLevel = true; };
  function pick(index) {
    fighterPicker.open({characters: data.fighters, teamName: "your party", mode: null, taken: new Set(party),
      onPick({pid}) {
        party[index++] = pid;
        $("teams").value = "";
        renderParty();
        return index === party.length && canAddFighter(index);
      }});
  }
  function renderParty(changed = true) {
    if (changed && party.length && !choseLevel) {
      const total = party.reduce((sum, id) => sum + fighters.get(id).cultivation_level, 0);
      $("level").value = Math.max(1, Math.min(20, Math.round(total / party.length)));
    }
    $("fighters").replaceChildren(...party.map((id, index) => {
      const face = h("button", {type: "button", class: "tt-slot-face", onclick: () => pick(index)});
      fighterPicker.fillSlotFace(face, fighters.get(id), "your party");
      const remove = h("button", {class: "tt-tool", type: "button", "aria-label": `Remove ${fighters.get(id).display_name}`,
        onclick() { party.splice(index, 1); $("teams").value = ""; renderParty(); }}, icon("close"));
      return h("div", {class: "row"}, face, player(fighters.get(id), teamPlayers), remove);
    }));
    $("add").disabled = !canAddFighter(party.length);
    $("enter").disabled = !party.length;
  }
  if (data.teams.length) {
    $("teams").hidden = false;
    $("teams").append(...data.teams.map(team => new Option(team.name, team.name)));
    $("teams").onchange = () => {
      const team = data.teams.find(row => row.name === $("teams").value);
      if (!team) return;
      const members = team.members.filter(row => fighters.has(row.pid));
      party = members.map(row => row.pid);
      teamPlayers.clear();
      for (const row of members) teamPlayers.set(row.pid, row.mode);
      renderParty();
    };
  }
  $("add").onclick = () => pick(party.length);
  renderParty(false);
  if (!fighters.size) {
    $("add").replaceWith(h("a", {class: "tt-tool", href: "/create"}, "Create a fighter"));
  }
  $("setup").onsubmit = event => {
    event.preventDefault();
    const options = Object.fromEntries(new FormData(event.target));
    if (options.style === "invent") $("working").textContent = "The game master is writing your dungeon. This may take about half a minute.";
    load(base, {...options, party, seed: $("seed").value, level: +$("level").value,
      size: +$("size").value, who_plays: Object.fromEntries([...teamPlayers].filter(([id]) => party.includes(id)))});
  };
  if (data.runs.length) {
    $("runs").href = "#saved";
    $("runs").textContent = "Saved runs";
    $("saved").hidden = false;
    for (const run of data.runs) {
      $("saved").append(h("a", {class: "row", href: runUrl(run.id)},
        h("div", {}, h("b", {}, run.title),
          h("div", {class: "tt-muted"}, `Floor ${run.depth} · Level ${run.level} · ${pretty(run.difficulty)} · Seed ${run.seed}`)),
        h("span", {}, status[run.status], " ›")));
    }
  }
}

function portrait(row) {
  return h("span", {class: "tt-face"}, row.portrait ? h("img", {src: row.portrait, alt: ""}) : row.name[0]);
}

// While Anima paints, only refresh the faces still on this page. Leave choices and map position alone.
async function showFoes(run) {
  const rows = run.foes.map(foe => h("div", {}, portrait(foe), foe.name));
  $("foes").replaceChildren(...rows);
  let shown = run;
  while (shown.painting) {
    await new Promise(resolve => setTimeout(resolve, 5000));
    if (!rows[0].isConnected) return;
    if (document.hidden) continue;
    const next = await api(`${base}/${enc(run.id)}?portraits=true`).catch(error => {
      if (rows[0].isConnected) $("error").textContent = error.message;
    });
    if (next?.here !== run.here) return;
    next.foes.forEach((foe, i) => {
      if (foe.portrait !== shown.foes[i].portrait) rows[i].firstChild.replaceWith(portrait(foe));
    });
    shown = next;
  }
}

/** What cannot be undone opens a line with a second button under the first, as in the Workshop. */
function askFirst(control, open, words, label, go) {
  document.querySelector(".sure")?.remove();
  if (open) control.after(h("div", {class: "sure"}, h("p", {}, words), h("button", {class: "tt-tool", onclick: go}, label)));
}

function member(row) {
  const pools = Object.entries(row.pools).map(([name, value]) => `${name} ${value}`);
  return h("div", {class: "member"}, portrait(row),
    h("div", {}, h("div", {class: "row"}, h("a", {href: `/tabletop/sheet?project=${enc(row.id)}`, target: "_blank"}, row.name), player(row)),
      h("div", {class: "row"}, h("progress", {value: row.hp, max: row.max, "aria-label": "Health"}), h("span", {}, `${row.hp} / ${row.max} HP`)),
      h("div", {class: "tt-muted"}, pools.join(" · ")),
      row.used.length > 0 && h("div", {class: "tt-muted"}, "Spent · ", row.used.join(", "))));
}

let stood = "";
function showRun(run, pressed) {
  const spot = `${run.depth} ${run.here}`;
  if (spot !== stood) pressed = null;
  stood = spot;
  $("setup").hidden = true;
  $("run").hidden = false;
  $("runs").href = "/tabletop/dungeons";
  $("runs").textContent = "Dungeons";
  document.body.style.setProperty("--stone", run.color);
  document.title = `${run.title} · Tianxia Table`;
  $("title").textContent = run.title;
  $("description").textContent = `${status[run.status]} · Floor ${run.depth} · Level ${run.level} · ${pretty(run.difficulty)}`;
  $("condition").replaceChildren(...run.party.map(member));
  showFoes(run);
  const here = run.rooms.find(room => room.id === run.here);
  $("where").textContent = here.name;
  $("where").after($("result"));
  $("story").textContent = run.text;
  $("goal").textContent = run.goal;
  $("message").textContent = run.message;
  const roll = run.roll;
  $("roll").replaceChildren();
  if (roll) {
    $("roll").append(h("b", {class: roll.passed ? "passed" : "failed"}, roll.passed ? "Success" : "Failure"),
      ` ${roll.who} · ${roll.skill} · d20 (${roll.kept}) ${signed(roll.bonus)} → ${roll.total} vs DC ${roll.dc}`);
    if (roll.edge) $("roll").append(h("div", {}, `Rolled ${roll.dice.join(" and ")} with ${roll.edge}.`));
    if (roll.gift) $("roll").append(h("div", {}, roll.gift));
  }
  const act = (action, from) => load(`${base}/${enc(run.id)}/act`, {action}, from);
  const button = row => actionButton(run, row, act);
  showStir(run);
  $("actions").replaceChildren(...run.match
    ? [h("a", {class: "tt-tool tt-primary", href: fightUrl(run.match)}, "Go on with the fight")]
    : run.actions.map(button));
  $("doors").replaceChildren(...run.doors.map(door => h("div", {class: "door"},
    h("div", {}, h("b", {}, door.direction), door.name && ` · ${door.name}`, door.sign && h("p", {}, door.sign)),
    door.actions.map(button))));
  const stairs = run.landing.filter(row => !row.ware), wares = run.landing.filter(row => row.ware);
  $("landing").replaceChildren(...run.offer.length ? [] : [
    run.stairs && [h("h3", {}, "The way down"), h("p", {}, run.stairs)], stairs.map(button),
    run.pedlar && [h("h3", {}, "A pedlar has spread a cloth by the stairs"), wares.length ? wares.map(button) : h("p", {}, "You cannot pay for anything here.")],
  ].flat(2).filter(Boolean));
  const card = row => `thing-${row.id}`, over = row => row.done && card(row) !== pressed;
  $("things").replaceChildren(...run.offer.length
    ? [h("h3", {}, "Take one. The others are lost."), ...run.offer.map(row => h("div", {class: "offer"}, button(row)))]
    : run.things.toSorted((a, b) => over(a) - over(b)).map(row => thing(row, button, card(row))));
  showBag(run, act);
  $(pressed)?.querySelector(":is(h2, h3):last-of-type")?.after($("result"));
  floorPlan(run, here, act);
}

function actionButton(run, row, act) {
  const heard = run.stir.now + row.stir >= run.stir.full;
  const words = row.id === "leave" ? "The dungeon ends here. You cannot come back." : row.id.startsWith("pick:") && "The others are lost.";
  const press = ({currentTarget: control}) => words
    ? askFirst(control, !control.nextElementSibling?.matches(".sure"), words, row.id === "leave" ? "Leave" : "Take this one", () => act(row.id, control))
    : act(row.id, control);
  return h("button", {class: "tt-tool", onclick: press}, h("span", {}, row.label),
    row.detail && h("small", {class: "tt-muted"}, row.detail),
    row.stir > 0 && h("small", {class: heard ? "noise failed" : "noise"}, heard ? "They will come" : `Noise +${row.stir}`));
}

/** How awake the place is, in the steps at which it changes. */
function showStir({stir, hanging}) {
  $("stir").replaceChildren(h("div", {class: "row"}, h("b", {}, stir.name), h("span", {class: "tt-muted"}, `Noise ${stir.now} of ${stir.full}`)),
    h("div", {class: "track"}, Array.from({length: stir.full}, (_, i) => {
      const step = stir.steps.findLast(row => row.at <= i);
      return h("i", {class: [i < stir.now && "on", i === step.at && "step"].filter(Boolean).join(" "), title: step.name});
    })));
  $("stir").dataset.step = stir.name;
  $("hanging").replaceChildren(...hanging.map(text => h("li", {}, text)));
}

function thing(row, button, id) {
  if (row.done) return h("article", {id, class: "thing done"}, h("h3", {}, row.name), row.notes.map(text => h("p", {}, text)));
  return h("article", {id, class: "thing"}, h("h3", {}, row.name), h("p", {}, row.look), h("p", {}, row.close),
    row.says && h("p", {}, `“${row.says}”`), row.wants && h("p", {}, h("b", {}, "Wants: "), row.wants),
    row.hint && h("p", {class: "hint"}, row.hint), row.notes.map(text => h("p", {class: "note"}, text)),
    row.actions.length ? h("div", {class: "acts"}, row.actions.map(button))
      : h("p", {class: "tt-muted"}, row.held ? "Not while they stand here." : "There is nothing you can do with this now."));
}

function showBag({bag, known, party}, act) {
  const pick = (label, rows, press) => rows.length > 0 && h("select", {"aria-label": label, onchange: event => press(event.target)},
    new Option(label, ""), rows.map(row => new Option(row.label, row.id)));
  const give = select => act(select.value, select);
  const use = row => select => askFirst(select, select.value, `Use ${row.name} on ${select.selectedOptions[0].text}? One use of it is gone then.`, "Use it", () => give(select));
  const holder = id => party.find(row => row.id === id)?.name;
  $("bag").replaceChildren(...[h("h2", {}, "Bag"),
    h("p", {}, [`${bag.coin} silver`, `Provisions for ${bag.provisions} ${bag.provisions === 1 ? "night" : "nights"}`, ...bag.keys].join(" · ")),
    ...bag.treasures.map(row => h("div", {class: "treasure"},
      h("details", {}, h("summary", {}, h("b", {}, row.name), h("span", {class: "tt-muted"}, row.holder ? ` · ${holder(row.holder)}` : " · In the bag")), h("p", {}, row.text)),
      pick("Give to", row.give, give), pick("Use on", row.use, use(row)))),
    bag.jars && h("p", {}, `In jars: ${bag.jars}. You can win them over when you camp, or at home.`),
    bag.curios.length > 0 && h("details", {open: bag.curios.some(row => row.wanted)}, h("summary", {}, `Small things to sell · ${bag.curios.reduce((sum, row) => sum + row.worth, 0)} silver`),
      h("ul", {}, bag.curios.map(row => h("li", {}, `${row.name} · ${row.worth}`, row.wanted && h("b", {}, " · Somebody here wants this"))))),
    known.length > 0 && h("details", {open: true}, h("summary", {}, "What you know"), h("ul", {}, known.toReversed().map(text => h("li", {}, text))))].filter(Boolean));
}

function svg(tag, attrs, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// Draw only the rooms the party has seen. Each patch of floor uses the fight's own square coordinates.
function floorPlan(run, here, act) {
  const plan = $("plan");
  const tile = terrain(run.ground);
  const level = here.floor ?? 0;
  const rooms = run.rooms.filter(room => (room.floor ?? 0) === level);
  const across = Math.max(...rooms.map(r => r.width)) + 8;
  const down = Math.max(...rooms.map(r => r.height)) + 8;
  const paper = svg("svg", {"aria-label": "Map of what you have seen"});
  const size = tile.squares;
  paper.append(svg("defs", {},
    svg("pattern", {id: "ground", patternUnits: "userSpaceOnUse", width: size, height: size},
      svg("image", {href: pictureOf(tile.file), width: size, height: size * 2, preserveAspectRatio: "none"})),
    svg("pattern", {id: "grid", patternUnits: "userSpaceOnUse", width: 1, height: 1},
      svg("path", {d: "M1 0H0V1", fill: "none", stroke: "var(--cf-deep-text)", "stroke-opacity": .24, "stroke-width": .08}))));
  const paths = svg("g", {});
  paper.append(paths);
  const directions = {North: [0,-1], East: [1,0], South: [0,1], West: [-1,0]};
  const way = direction => run.doors.find(door => door.direction === direction)?.actions[0];
  function route(node, action) {
    if (!action) return;
    node.setAttribute("class", "walk");
    node.append(svg("title", {}, action.label));
    node.onclick = () => act(action.id);
  }
  let current;
  const notes = [];
  for (const room of rooms) {
    const x = room.x * across, y = room.y * down, w = room.width, h = room.height;
    const group = svg("g", {transform: `translate(${x - w / 2} ${y - h / 2})`});
    const points = room.outline.join(" ");
    const hereNow = room === here;
    const floor = svg("g", {class: [hereNow ? "here" : "seen", room.held && "held", room.glimpsed && "glimpsed"].filter(Boolean).join(" ")},
      svg("polygon", {points, class: "wall"}), svg("polygon", {points, fill: "url(#grid)"}));
    group.append(floor);
    if (hereNow) current = group;
    else route(group, run.walks.find(walk => walk.room === room.id));
    const barred = Object.keys(room.barred ?? {});
    const stairs = [];
    for (const direction of new Set([...Object.keys(room.exits), ...barred])) {
      const shut = barred.includes(direction);
      const oneWay = room.oneway?.includes(direction);
      if (direction === "Up" || direction === "Down") {
        const label = oneWay ? "↓ Drop" : direction === "Up" ? "▲ Up" : "▼ Down";
        stairs.push({direction, label});
        if (hereNow) notes.push(oneWay ? "One-way drop" : label);
        continue;
      }
      const destination = room.exits[direction];
      const [dx, dy] = directions[direction];
      const door = dx ? w / 2 : h / 2;
      const end = destination ? (dx ? across : down) / 2 : door + 4;
      const passage = svg("g", {transform: `translate(${x} ${y}) rotate(${Math.atan2(dy, dx) * 180 / Math.PI})`},
        svg("path", {class: "tunnel", d: `M${door - 1} 0H${end}`}),
        svg("path", {class: "edge", d: `M${door - 1} -1.5H${end} M${door - 1} 1.5H${end}`}));
      if (shut) {
        passage.append(svg("title", {}, `${direction} barred`),
          svg("path", {stroke: "var(--cf-deep-gold)", "stroke-width": .7,
            d: `M${door + 1} -2V2m1.4 0V-2`}));
        if (hereNow) notes.push(`${direction} barred`);
      } else if (!destination) {
        passage.append(svg("path", {class: "arrow", d: `M${end - 2.6} -1.1l1.4 1.1 -1.4 1.1`}));
        if (hereNow) route(passage, way(direction));
      }
      paths.append(passage);
      floor.append(svg("path", {class: "tunnel", d: `M${w / 2 + dx * (door - 1)} ${h / 2 + dy * (door - 1)}l${dx * 2} ${dy * 2}`}));
    }
    for (const [x, y] of room.cover) floor.append(svg("rect", {x, y, width: 1, height: 1, class: "cover"}));
    for (const [x, y] of room.hazards) floor.append(svg("path", {class: "hazard", d: `M${x} ${y + 1}l.5 -1 .5 1z`}));
    const lines = [hereNow && h <= 10 ? "◆" : ""];
    for (const word of room.name.split(" ")) {
      if (lines.at(-1).length + word.length > w * .75) lines.push("");
      lines[lines.length - 1] = (lines.at(-1) + " " + word).trim();
    }
    if (hereNow && h > 10) lines.unshift("◆ You");
    if (!hereNow && room.left) lines.push(`${room.left} left`);
    const top = h / 2 - (lines.length - 1) * 1.2 - (stairs.length ? 2 : 0);
    lines.forEach((line, i) => floor.append(svg("text", {x: w / 2, y: top + .65 + i * 2.4}, line)));
    stairs.forEach(({direction, label}, i) => {
      const x = w / 2 + (i - (stairs.length - 1) / 2) * 10;
      const y = top + lines.length * 2.4 + 1;
      const stair = svg("g", {},
        svg("rect", {x: x - 4.7, y: y - 2, width: 9.4, height: 4, rx: .65,
          fill: "var(--cf-deep-panel)", stroke: "var(--cf-deep-gold)", "stroke-width": .2}),
        svg("text", {x, y: y + .65}, label));
      if (hereNow) route(stair, way(direction));
      floor.append(stair);
    });
    paper.append(group);
  }
  plan.replaceChildren(paper);
  const bounds = paper.getBBox(), width = bounds.width + 5, height = bounds.height + 5;
  paper.setAttribute("viewBox", `${bounds.x - 2.5} ${bounds.y - 2.5} ${width} ${height}`);
  paper.style.setProperty("--width", `${width * 7.8}px`);
  paper.style.setProperty("--height", `${height * 7.8}px`);
  function center() {
    const box = current.getBoundingClientRect(), frame = plan.getBoundingClientRect();
    plan.scrollBy(box.x + box.width / 2 - frame.x - frame.width / 2, box.y + box.height / 2 - frame.y - frame.height / 2);
  }
  $("position").textContent = [`◆ ${here.name}`, level && `Storey ${level}`, ...notes].filter(Boolean).join(" · ");
  $("fit").onclick = () => {
    const fit = plan.classList.toggle("fit");
    $("fit").setAttribute("aria-pressed", String(fit));
    $("fit").textContent = fit ? "Follow party" : "Fit map";
    center();
  };
  center();
}

const {providers} = await api("/api/tabletop/providers");
const run = new URLSearchParams(location.search).get("run");
load(run ? `${base}/${enc(run)}` : base);
window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
