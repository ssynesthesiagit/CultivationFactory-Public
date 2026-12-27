// The rules of the page about a draft: what a tap does with its places, and what the AI and the dice may not touch.

const picksIn = (slot, choices) => choices[slot.slot] || [];
const first = slot => slot.group ? 0 : slot.optional ? 2 : 1; // places for one Aspect's arts, then what must be filled, then extras

/** The choices after a tap on an option: let go, swapped, or put into the lowest place it fits. Null when no place is left. */
export function taking(slots, choices, option) {
  const holder = slots.find(slot => picksIn(slot, choices).includes(option.id));
  if (holder) return {slot: holder.slot, picks: picksIn(holder, choices).filter(id => id !== option.id)};
  if (slots.length === 1 && slots[0].needs === 1 || /:\d$/.test(option.id)) { // one place; "+1" goes together with another "+1"
    const beside = option.id.endsWith(":1") ? picksIn(slots[0], choices).filter(id => id.endsWith(":1")).slice(-1) : [];
    return {slot: slots[0].slot, picks: [...beside, option.id]};
  }
  const free = [...slots].sort((a, b) => first(a) - first(b)).find(slot => picksIn(slot, choices).length < slot.needs && (option.cl || 1) <= (slot.level || 40) && (!slot.group || slot.group === option.group));
  return free ? {slot: free.slot, picks: [...picksIn(free, choices), option.id]} : null;
}

/** What the AI or the dice made of the draft they were asked about, with what the player chose since. What was kept by then is in their
    answer, and they may have filled up a place with room left in it. */
export function withKept(asked, draft, made) {
  const keep = (from, own, had) => ({...from, ...Object.fromEntries(draft.kept.filter(key => own?.[key] && own[key] !== had?.[key]).map(key => [key, own[key]]))});
  return {...draft, ...keep({name: made.name, title: made.title}, {name: draft.name, title: draft.title}, asked), choices: keep(made.choices, draft.choices, asked.choices), story: keep(made.story, draft.story, asked.story), ...made.designs && {designs: made.designs}};
}

/** The draft after the rules answered: without what no longer fits, and with the picks the rules made by themselves.
    A place the player emptied stays in the draft as an empty list: the dice leave it so where it is optional. */
export function agreed(draft, look) {
  const choices = {...draft.choices};
  for (const {slot, id} of look.dropped) choices[slot] = (choices[slot] || []).filter(other => other !== id);
  for (const slot of new Set(look.dropped.map(d => d.slot))) if (!choices[slot].length) delete choices[slot];
  for (const {slot, picked, suggested} of look.chapters.flatMap(c => c.slots)) if (!suggested && !choices[slot]?.length && picked.length) choices[slot] = picked;
  const designs = {...draft.designs};
  for (const kind of new Set(look.dropped.map(d => d.slot).filter(slot => slot in designs)))
    if (!(designs[kind] = designs[kind].filter(one => !look.dropped.some(d => d.slot === kind && d.id === one.name))).length) delete designs[kind];
  return {...draft, choices, ...draft.designs && {designs}, kept: draft.kept.filter(key => !(key in draft.choices) || key in choices)};
}
