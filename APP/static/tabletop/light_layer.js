// Client-only presentation of the server's resolved light field. It never derives sight or light.
// The field a shared view shows is the union of the selected viewers' fields: a square is lit when any selected
// viewer's own field lights it. Taking the maximum per square (2-bit levels) makes the answer independent of the
// order the viewers were listed in, instead of whichever creature happened to come first.
export function combineLightPayloads(payloads) {
  const list = (payloads || []).filter(Boolean);
  if (list.length <= 1) return list[0] || null;
  const arrays = list.map(payload => Uint8Array.from(atob(payload.cells || ""), char => char.charCodeAt(0)));
  const length = arrays[0].length;
  if (arrays.some(bytes => bytes.length !== length)) throw new Error("Light fields differ in size.");
  const out = new Uint8Array(length);
  for (let i = 0; i < length; i++) {
    let byte = 0;
    for (let lane = 0; lane < 4; lane++) {
      let best = 0;
      for (const bytes of arrays) best = Math.max(best, (bytes[i] >> (2 * lane)) & 3);
      byte |= best << (2 * lane);
    }
    out[i] = byte;
  }
  let binary = "";
  for (const byte of out) binary += String.fromCharCode(byte);
  return {...list[0], by: null, cells: btoa(binary)};
}

export function decodeLightCells(encoded, count) {
  const bytes = Uint8Array.from(atob(encoded || ""), char => char.charCodeAt(0));
  if (bytes.length !== Math.ceil(count / 4)) throw new Error("Invalid light field size.");
  return Uint8Array.from({length: count}, (_, i) => (bytes[Math.floor(i / 4)] >> (2 * (i % 4))) & 3);
}

// The dark squares a viewer cannot see into, one rectangle for each row's stretch of them: what its sight line
// reaches is not yet what it sees.
export function darkStretches(payload, perceived, width, height) {
  const out = [];
  if (!payload?.cells) return out;
  const levels = decodeLightCells(payload.cells, width * height);
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const from = x;
    while (x < width && !levels[y * width + x] && !perceived[y * width + x]) x++;
    if (x > from) out.push(Object.assign([[from, y], [x, y], [x, y + 1], [from, y + 1]], {roof: false}));
  }
  return out;
}
