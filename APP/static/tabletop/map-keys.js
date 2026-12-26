// W, A, S and D move the camera over the map for as long as they are held, equally fast at every zoom.
const WAYS = {KeyW: [0, 1], KeyA: [1, 0], KeyS: [0, -1], KeyD: [-1, 0]}, PX_PER_MS = 1;

export function wireMapKeys(board) {
  const held = new Set();
  let last = 0;
  function pan(now) {
    if (!held.size) { last = 0; return; }
    const far = Math.max(now - last, 0) * PX_PER_MS;
    last = now;
    let x = 0, y = 0;
    for (const code of held) { x += WAYS[code][0]; y += WAYS[code][1]; }
    board.panBy(x * far, y * far);
    requestAnimationFrame(pan);
  }
  document.addEventListener("keydown", event => {
    if (!WAYS[event.code] || event.ctrlKey || event.metaKey || event.altKey || event.target.closest("input:not([type=checkbox]), select, textarea, dialog")) return;
    held.add(event.code);
    if (!last) { last = performance.now(); requestAnimationFrame(pan); }
  });
  document.addEventListener("keyup", event => held.delete(event.code));
  window.addEventListener("blur", () => held.clear());
}
