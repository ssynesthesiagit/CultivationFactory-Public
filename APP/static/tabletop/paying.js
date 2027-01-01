// Which pool of Cultivation Points pays an ability, for a character of two Paths (combat/paying.py): the list on its card.
// A row of the sheet, a button or a reaction, says it in `paid_by`: {key, pool, pools}.
import {h} from "./dom.js?v=tablelook1";

const title = pool => pool.charAt(0).toUpperCase() + pool.slice(1);

/** The list for what these rows cost, or null when nothing is to pick: {node, paint()}. `save` gets {key: pool}. */
export function payFrom(rows, name, save) {
  const paid = rows.filter(row => row.paid_by);
  if (!save || !paid.length) return null;
  const list = h("select", {"aria-label": `What pays for ${name}`, onchange: () => save(Object.fromEntries(paid.map(row => [row.paid_by.key, list.value])))},
    paid[0].paid_by.pools.map(pool => h("option", {value: pool}, title(pool))));
  const paint = () => { list.value = paid.every(row => row.paid_by.pool === paid[0].paid_by.pool) ? paid[0].paid_by.pool : ""; };
  paint();
  return {node: h("label", {class: "version"}, "Pay with", list), paint};
}

/** Give the rows of a sheet the prices of a fresh reading of it. */
export function reprice(sheet, fresh) {
  const take = (rows, now) => rows.forEach(row => Object.assign(row, now.find(other => other.id === row.id)));
  take(sheet.buttons, fresh.buttons);
  take(sheet.reaction_plan.choices, fresh.reaction_plan.choices.map(({id, price, paid_by}) => ({id, price, paid_by})));
  take(sheet.reaction_plan.by_itself, fresh.reaction_plan.by_itself);
}
