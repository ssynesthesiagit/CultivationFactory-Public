// A stand-in for Canvas2D: records the paths, fills and clips a fog mask is painted with, then answers which points of
// the picture are lit. Clips gate a fill exactly as the browser does, 'destination-out' rubs out, and a second canvas can
// be drawn onto the first.

// Even/odd scan of one closed subpath.
function insideSubpath(points, x, y) {
  let crossings = 0;
  for (let i = 0; i < points.length; i++) {
    const [a, b] = [points[i], points[(i + 1) % points.length]];
    if ((a[1] > y) !== (b[1] > y) && x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])) crossings++;
  }
  return crossings % 2 === 1;
}
// A path covers the union of its subpaths: each moveTo opens a new closed one.
const insidePath = (subpaths, x, y) => subpaths.some(points => insideSubpath(points, x, y));
const lit = (shapes, x, y) => shapes.reduce((on, shape) => !shape.clips.every(clip => insidePath(clip, x, y)) ? on
  : shape.sheet ? on || lit(shape.sheet, x, y) : insidePath(shape.points, x, y) ? !shape.erases : on, false);

export function makeRecorder() {
  let shapes = [], subpaths = [], clips = [];
  const stack = [];
  const context = {
    fillStyle: '#fff', globalCompositeOperation: 'source-over',
    add(points) { shapes.push({points, clips, erases: context.globalCompositeOperation === 'destination-out'}); },
    clearRect() { shapes = []; },
    drawImage(canvas) { shapes.push({sheet: canvas.shapes(), clips}); },
    beginPath() { subpaths = []; },
    moveTo(x, y) { subpaths.push([[x, y]]); },
    lineTo(x, y) { subpaths.at(-1).push([x, y]); },
    closePath() {},
    fill() { context.add(subpaths); },
    fillRect(x, y, w, h) { context.add([[[x, y], [x + w, y], [x + w, y + h], [x, y + h]]]); },
    save() { stack.push(clips); },
    restore() { clips = stack.pop() ?? []; },
    clip() { clips = [...clips, subpaths]; },
  };
  return {context, shapes: () => shapes, at: (x, y) => lit(shapes, x, y),
    // Pixel centres keep probes off shared cell edges, so a grid of squares reads as one region.
    sample: (px, py) => lit(shapes, px + 0.5, py + 0.5)};
}
globalThis.document ??= {createElement() { const {context, shapes} = makeRecorder(); return {getContext: () => context, shapes}; }};
