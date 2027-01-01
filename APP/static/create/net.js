// The routes under /api/creation, one function each. imagine() yields what the AI decides while it works.
import {api, enc, sessionToken} from "/static/tabletop/api.js";

const at = (path, body, method) => api(`/api/creation${path}`, {body, method});
let lists = {}; // what the choices share: the names and first lines are always the same, only what is open changes
export const start = async () => { const said = await at("/start"); ({lists} = said); return said; };
export const ideas = ({level, power}) => at(`/ideas?level=${level}&power=${power}`);
const OWN = new Set(["manuals", "techniques"]); // only those that this character could own, and that stand in its manuals
/** The answer of the rules, with the shared lists whole again. An art it does not mention belongs to an Aspect not known yet. */
export async function lookAt(draft, trying) {
  const said = await at("/look", trying ? {draft, try: true} : {draft});
  if (trying) return said;
  const whole = (name, row) => ({...row, ...said.lists[name][row.id] || name === "talents" && {legal: false, why_not: `Needs ${row.group}.`}});
  return {...said, lists: Object.fromEntries(Object.keys(said.lists).map(name => [name, lists[name].filter(row => !OWN.has(name) || said.lists[name][row.id]).map(row => whole(name, row))]))};
}
export const text = id => at(`/text/${enc(id)}`);
export const fill = (draft, chapters) => at("/fill", {draft, chapters});
export const joined = (draft, design, job) => at("/joined", {draft, design, job});
export const forge = (draft, design, job) => at("/forge", {draft, design, job});
export const immortal = (draft, design, job) => at("/immortal", {draft, design, job});
export const make = draft => at("/make", {draft});
export const draft = id => at(`/drafts/${enc(id)}`);
export const drop = id => at(`/drafts/${enc(id)}`, undefined, "DELETE");

export async function* imagine(draft, {chapters, wish} = {}, signal) {
  const response = await fetch("/api/creation/imagine", {method: "POST", signal, headers: {"Content-Type": "application/json", "X-Foundry-Token": await sessionToken()}, body: JSON.stringify({draft, chapters, wish})});
  if (!response.ok) throw new Error("The AI does not answer.");
  let rest = "";
  for await (const part of response.body.pipeThrough(new TextDecoderStream())) {
    const lines = (rest + part).split("\n");
    rest = lines.pop();
    for (const line of lines) if (line.startsWith("data:")) yield JSON.parse(line.slice(5));
  }
}
