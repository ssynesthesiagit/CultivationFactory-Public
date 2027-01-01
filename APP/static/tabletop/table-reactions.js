// The Reactions of this screen's own fighters at the table: their questions, their list over the panel, the sign in words under
// the name, and the note when Auto spent one. The pieces themselves are in reactions.js and reaction-window.js.
import {api, enc} from "./api.js?v=menuspeed6f3";
import {h, icon} from "./dom.js?v=tablelook1";
import {askWindow} from "./reaction-window.js";
import {reprice} from "./paying.js";
import {adopt, choose, createReactions, reactionLine, sign} from "./reactions.js";
import {rulesTextFor} from "./rules.js?v=tablelook1";

const $ = selector => document.querySelector(selector);

/** `table`: {app, actors, holds(actor), panelActor, sheetOf(id), projectOf, faceOf, toast, frame, repriced(id)}; `holds`: this screen answers for the fighter. */
export function createTableReactions({app, actors, holds, panelActor, sheetOf, projectOf, faceOf, toast, frame, repriced}) {
  const unsaved = new Set(), pools = new Map(), seen = new Set(); // pools: picked and not sent yet; seen: the notes put away
  let sending = Promise.resolve(), picks = 0, list = null, question = null, drawn = "";
  const actorOf = id => actors().find(actor => actor.entity_id === id);
  const planOf = id => projectOf(id) && sheetOf(id)?.reaction_plan || null;
  const several = () => actors().filter(holds).length > 1;

  /** Keep what was set for this fighter. */
  function save(id) {
    const {all, each} = planOf(id);
    app.channel?.postMessage({type: "reactions", actor_id: id, all, each});
    unsaved.add(id);
    update();
  }

  /** Keep which pool pays these abilities of the fighter (paying.js). */
  function savePools(id, choices) {
    picks += 1;
    pools.set(id, {...pools.get(id), ...choices});
    update();
  }

  /** Its prices now. */
  async function readPrices(id) {
    reprice(sheetOf(id), await api(`/api/tabletop/characters/${enc(projectOf(id))}/sheet`));
    repriced(id);
    update();
  }

  // Saving takes back an open question of the fighter, so what is set during one is kept until its step is done.
  function send() {
    if (app.state?.pending_action || app.waitingReaction?.reserved) return;
    const mine = picks, keep = (id, what, body, after) => {
      sending = sending.then(() => api(`/api/tabletop/characters/${enc(projectOf(id))}/${what}`, {body})).then(after)
        .catch(error => { toast(error.message, true); app.sheets.delete(projectOf(id)); update(); });
    };
    for (const id of unsaved) {
      const {all, each} = planOf(id);
      keep(id, "reactions", {all, each});
    }
    for (const [id, choices] of pools) keep(id, "powering", {choices}, () => {
      app.channel?.postMessage({type: "pools", actor_id: id});
      return mine === picks && readPrices(id); // not while a newer pick is on its way
    });
    unsaved.clear();
    pools.clear();
  }

  function open(id) {
    const plan = planOf(id), sheet = sheetOf(id), panel = $("#ttReactions");
    if (!plan || question) return;
    list = {id, plan, ...createReactions(plan, {save: () => save(id), savePools: choices => savePools(id, choices), rules: key => rulesTextFor(sheet, {id: `act:${key}`})})};
    panel.replaceChildren(h("h2", {tabindex: "-1"}, faceOf(actorOf(id)), "Reactions",
      h("button", {type: "button", class: "icon-btn", "aria-label": "Close", onclick: close}, icon("close"))), h("div", {class: "inside"}, list.node));
    panel.onkeydown = event => { if (event.key === "Escape") close(); };
    panel.show();
    panel.querySelector("h2").focus();
    update();
  }

  function close() {
    list = null;
    $("#ttReactions").close();
  }

  /** Ask a fighter's question; `frame(fighters, panel)` brings both sides of it into what the question leaves of the map. `done` gets the answer, `cancel` takes back an ability that is not sent yet. Returns {key(event), close()}. */
  function ask(prompt, {cancel, done}) {
    if (list) close();
    const id = prompt.context.reactor_id, mine = actorOf(id), foe = actors().find(actor => actor.display_name === prompt.by);
    const asked = askWindow($("#ttAsk"), prompt, {cancel, done, changed: () => save(id), plan: holds(mine) ? planOf(id) : null,
      faces: {foe: foe && faceOf(foe), own: several() && faceOf(mine)}});
    question = {id, plan: planOf(id), ...asked};
    frame([mine, foe].filter(Boolean), $("#ttAsk"));
    return {key: asked.key, close() { question = null; asked.close(); }};
  }

  /** After every change of the fight or of a sheet. */
  function update() {
    send();
    const mine = panelActor(), line = mine && holds(mine) ? mine.reaction : null;
    const auto = actors().filter(holds).map(actor => ({actor, key: [actor.entity_id, app.state.presentation.round_number, actor.reaction.source_id].join()}))
      .find(({actor, key}) => actor.reaction.auto && !seen.has(key));
    const now = JSON.stringify([line && [mine.entity_id, line], auto?.key, auto?.actor.reaction.text, Boolean(auto && planOf(auto.actor.entity_id)), several()]);
    if (drawn !== (drawn = now)) {
      $("#ttReady").replaceChildren(...line ? [reactionLine(line, {open: () => open(mine.entity_id)})] : []);
      $("#ttAutoSpent").hidden = !auto;
      $("#ttAutoSpent").replaceChildren(...auto ? noteOf(auto) : []);
    }
    list?.draw(actorOf(list.id)?.reaction?.quiet);
    if (question && question.plan !== planOf(question.id)) question.draw(question.plan = planOf(question.id)); // its sheet came after it
  }

  function noteOf({actor, key}) {
    const {text, source_id} = actor.reaction, plan = planOf(actor.entity_id), row = plan?.choices.find(one => one.id === source_id);
    const away = () => { seen.add(key); update(); };
    return [sign(false), h("p", null, h("b", null, several() ? `Auto spent the Reaction of ${actor.display_name}` : "Auto spent your Reaction"), text),
      h("div", null, row && h("button", {type: "button", class: "btn btn-accent", onclick: () => { choose(plan, [row], "ask"); seen.add(key); save(actor.entity_id); }}, "Ask me next time"),
        h("button", {type: "button", class: "btn", onclick: away}, row ? "Keep Auto" : "Close"))];
  }

  return {ask, open, save, savePools, readPrices, update,
    /** Set on the fighter's sheet in another window. */
    heard({actor_id, all, each}) { const plan = planOf(actor_id); if (plan) { adopt(plan, {all, each}); update(); } },
    /** The fight is closed. */
    wipe() { if (list) close(); drawn = ""; $("#ttReady").replaceChildren(); $("#ttAutoSpent").hidden = true; }};
}
