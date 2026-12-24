// What the props of a map do there, for the editor's own preview (combat/tabletop.py _props says the same for the
// fight): a trunk stands like a planted tree, a tall solid thing like a round wall, a low one gives cover and hides nothing.
export function propRules(props, byName, width, height) {
  const rules = {trees: [], walls: [], terrain: []};
  for (const {id, x, y, rot = 0, scale = 1} of props || []) {
    const look = byName.get(id), [wide, high] = [].concat(Array.isArray(look.solid) ? look.solid : [look.solid * 2, look.solid * 2]).map(side => side * scale);
    const height_ft = Math.max(1, Math.round(look.height_ft * scale));
    if (["tree", "bamboo"].includes(look.kind) && wide) {
      const size = wide >= 1.4 ? 2 : 1, corner = (at, limit) => Math.max(0, Math.min(limit - size, Math.trunc(at - (size - 1) / 2)));
      rules.trees.push({x: corner(x, width), y: corner(y, height), size, look: look.id, height_ft});
    } else if (look.sight === "blocks" && wide) {
      const reach = Math.max(wide, high) / 2;
      rules.walls.push({shape: "circle", points: [[x, y], [x + reach <= width ? x + reach : x - reach, y]], filled: true, blocks: "sight_and_movement", height_ft});
    } else if (look.sight === "low") {
      const c = Math.cos(rot * Math.PI / 180), s = Math.sin(rot * Math.PI / 180), cells = [];
      for (let v = 0; v < height; v++) for (let u = 0; u < width; u++) {
        const dx = u + .5 - x, dy = v + .5 - y;
        if (Math.abs(dx * c + dy * s) <= Math.max(.5, wide / 2) && Math.abs(dy * c - dx * s) <= Math.max(.5, high / 2)) cells.push([u, v]);
      }
      rules.terrain.push({type: "SIMPLE_COVER", cells: cells.length ? cells : [[Math.floor(x), Math.floor(y)]], height_ft: Math.min(4, height_ft)});
    }
  }
  return rules;
}
