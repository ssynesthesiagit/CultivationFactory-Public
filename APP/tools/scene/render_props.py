"""Render models from straight above into the prop pictures of the scene catalog.

blender -b -t 2 --python render_props.py -- <downloads> <out dir> [id ...]

Each variant gives two pictures: <id>-<n>.webp (colour under an even sky, transparent around the model) and
<id>-<n>.n.webp (red/green = surface direction, blue = height, 1 = the prop's top). The renderer adds the sun and the
shadows from these, so a prop can be turned freely and is lit like everything else on the map.
"""
import json, math, random, re, subprocess, sys
from pathlib import Path
import bpy, numpy as np, OpenImageIO as oiio
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import models_trades as models

DL, OUT, *ONLY = sys.argv[sys.argv.index("--") + 1:]
DL, OUT = Path(DL), Path(OUT)
OUT.mkdir(parents=True, exist_ok=True)
PX, FT = 128, 1.524 / 5  # pixels per square; metres per foot (a square is 5 ft)
SQUARE = 1.524


def sky(scene):
    """Even light from above, a little bounce from below."""
    w = scene.world = bpy.data.worlds.new("sky")
    w.use_nodes = True
    n, l = w.node_tree.nodes, w.node_tree.links
    n.clear()
    geo, sep, ramp = n.new("ShaderNodeNewGeometry"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeMapRange")
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = 0.15, -0.35
    ramp.inputs["To Min"].default_value, ramp.inputs["To Max"].default_value = 0.12, 1.25
    bg, out = n.new("ShaderNodeBackground"), n.new("ShaderNodeOutputWorld")
    l.new(geo.outputs["Incoming"], sep.inputs[0]); l.new(sep.outputs["Z"], ramp.inputs["Value"])
    l.new(ramp.outputs[0], bg.inputs["Strength"]); l.new(bg.outputs[0], out.inputs[0])


def setup():
    s = bpy.context.scene
    sky(s)
    s.render.engine = "CYCLES"
    s.cycles.device = "CPU"
    s.cycles.max_bounces, s.cycles.transparent_max_bounces = 5, 12
    s.render.film_transparent, s.render.resolution_percentage = True, 100
    s.render.use_compositing = s.render.use_sequencer = False
    s.render.image_settings.media_type = "MULTI_LAYER_IMAGE"
    s.render.image_settings.file_format = "OPEN_EXR_MULTILAYER"
    s.render.image_settings.color_depth = "32"
    s.view_layers[0].use_pass_normal = s.view_layers[0].use_pass_z = True
    return s


def bounds(objs):
    dg = bpy.context.evaluated_depsgraph_get()
    lo, hi = np.full(3, 1e9), np.full(3, -1e9)
    names = {o.name for o in objs}
    for inst in dg.object_instances:
        root = inst.parent.original.name if inst.is_instance else inst.object.original.name
        if root in names and inst.object.type in ("MESH", "CURVE"):
            m = np.array(inst.matrix_world)
            c = np.array([list(v) + [1] for v in inst.object.bound_box]) @ m.T
            lo, hi = np.minimum(lo, c[:, :3].min(0)), np.maximum(hi, c[:, :3].max(0))
    return lo, hi


def blur(a, r):
    for ax in (0, 1):
        k = np.ones(2 * r + 1) / (2 * r + 1)
        for _ in range(2):
            a = np.apply_along_axis(lambda v: np.convolve(np.pad(v, r, mode="edge"), k, "valid"), ax, a)
    return a


def look(scene, c, span, top, px_per_m, samples):
    """Render the box straight from above; gives {pass: picture}."""
    cam = bpy.data.objects.new("top", bpy.data.cameras.new("top"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type, cam.data.ortho_scale = "ORTHO", max(span[0], span[1])
    cam.location, cam.data.clip_end = (c[0], c[1], top + 5), span[2] + 20
    r, raw = scene.render, OUT / f"{scene.name}-{id(cam)}.exr"
    r.resolution_x, r.resolution_y = max(8, round(span[0] * px_per_m)), max(8, round(span[1] * px_per_m))
    scene.cycles.samples, scene.cycles.use_denoising, r.filepath = samples, samples > 4, str(raw)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam)
    out, first = {}, oiio.ImageBuf(str(raw))
    for sub in range(first.nsubimages):  # the passes come as parts of one file
        buf = oiio.ImageBuf(str(raw), sub, 0)
        px = buf.get_pixels(oiio.FLOAT)
        for i, n in enumerate(buf.spec().channelnames):
            for part in ("Combined", "Normal", "Depth"):
                if part in n:
                    out.setdefault(part, {})[n[-1]] = px[..., i]
    raw.unlink()
    return {k: np.stack([v[x] for x in {"Combined": "RGBA", "Normal": "XYZ", "Depth": "Z"}[k]], -1) for k, v in out.items()}


def shoot(scene, objs, spec, name):
    lo, hi = bounds(objs)
    lo[2] = 0 if "script" in spec else max(lo[2], 0)  # everything stands on z = 0: a roof keeps its height above the floor
    c, span = (lo + hi) / 2, (hi - lo) * 1.02 + 0.02
    if "frame" in spec:  # strips that repeat: an exact cut
        c[:2], span[:2] = 0, np.array(spec["frame"]) * SQUARE
    else:  # a quick look first: bounding boxes of leaves are far too wide
        a = look(scene, c, span, hi[2], 180 / max(span[:2]), 1)["Combined"][..., 3] > .15
        ys, xs = np.where(a.any(1))[0], np.where(a.any(0))[0]
        px = span[0] / a.shape[1], span[1] / a.shape[0]
        c[0] += ((xs[0] + xs[-1] + 1) - a.shape[1]) / 2 * px[0]
        c[1] -= ((ys[0] + ys[-1] + 1) - a.shape[0]) / 2 * px[1]
        span[:2] = (xs[-1] - xs[0] + 3) * px[0], (ys[-1] - ys[0] + 3) * px[1]
    scale = spec["size"] * SQUARE / max(span[0], span[1]) if "size" in spec else 1.0
    layers = look(scene, c, span, hi[2], PX * scale / SQUARE, spec.get("samples", 40))
    rgba, nor, z = layers["Combined"], layers["Normal"], layers["Depth"][..., 0]
    h, w = z.shape
    a = np.clip(rgba[..., 3:], 0, 1)
    if "feather" in spec:  # scans that bring a piece of ground along: let it run out softly
        a = a * np.clip(blur(np.pad(a[..., 0], 40), round(max(w, h) * spec["feather"]))[40:-40, 40:-40, None] * 3 - 1.6, 0, 1)
    col = rgba[..., :3] / np.maximum(a, 1e-3) * spec.get("gain", 1.0)
    if "tint" in spec:  # move leaf greens to another season; bark and flowers stay
        lum = col @ np.array([.3, .59, .11])
        green = np.clip((col[..., 1] - np.maximum(col[..., 2], col[..., 0] * .8)) / np.maximum(lum, 1e-3) * 3, 0, 1)[..., None]
        col = col * (1 - green) + green * lum[..., None] * np.array(spec["tint"])
    if "snow" in spec:  # snow lies on what faces the sky, in patches
        lie = np.clip((nor[..., 2] - .35) * 2.2 + (blur(np.random.default_rng(3).random((h, w)), max(2, w // 40)) - .5) * 9, 0, 1) * spec["snow"]
        col = col * (1 - lie[..., None]) + np.array([.80, .86, .95]) * lie[..., None]
    col = np.clip(col, 0, 1)
    col = np.where(col < .0031308, col * 12.92, 1.055 * col ** (1 / 2.4) - .055)
    seen = a[..., 0] > .02
    up = np.where(z < 1e6, hi[2] + 5 - z - lo[2], 0) * seen
    top = max(np.percentile(up[seen], 99.8), .01)  # the highest point the picture shows: bounding boxes are far too tall
    hgt = np.clip(up / top, 0, 1)
    n = nor[..., :2].copy()
    if spec.get("crown"):  # leaves: mix the direction of the whole crown into the single leaves
        r_ = max(2, round(min(w, h) * .035))
        wa = blur(a[..., 0], r_) + 1e-3
        sm = blur(hgt * a[..., 0], r_) / wa * top * scale / SQUARE * PX * wa.clip(0, 1) ** .5
        gy, gx = np.gradient(sm)
        ln = np.sqrt(gx * gx + gy * gy + 1.0)
        n = n * .45 + np.stack([-gx / ln, gy / ln], -1) * .75
    _png(np.concatenate([col, a], -1), OUT / f"{name}.png")
    _png(np.concatenate([np.clip(n * .5 + .5, 0, 1), hgt[..., None]], -1), OUT / f"{name}.n.png")
    subprocess.run(["magick", OUT / f"{name}.png", "-quality", "84", "-define", "webp:exact=true", "-define", "webp:use-sharp-yuv=1", OUT / f"{name}.webp"], check=True)
    subprocess.run(["magick", OUT / f"{name}.n.png", "-quality", "82", "-define", "webp:use-sharp-yuv=1", OUT / f"{name}.n.webp"], check=True)
    for ext in ("png", "n.png"):
        (OUT / f"{name}.{ext}").unlink()
    return {"file": f"{name}", "w": round(w / PX, 2), "h": round(h / PX, 2), "ft": round(float(top * scale / FT), 1)}


def _png(arr, path):
    o = oiio.ImageOutput.create(str(path))
    s = oiio.ImageSpec(arr.shape[1], arr.shape[0], arr.shape[2], oiio.UINT8)
    s.attribute("oiio:UnassociatedAlpha", 1)
    o.open(str(path), s)
    o.write_image((np.clip(arr, 0, 1) * 255 + .5).astype(np.uint8).copy())
    o.close()


def scatter(objs, spec, seed):
    """A patch of one plant or stone: copies of the picked objects in a loose disc."""
    rnd, made = random.Random(seed), []
    n, rad = spec["patch"], spec["radius"]
    for i in range(n):
        src = rnd.choice(objs)
        o = src.copy()
        bpy.context.scene.collection.objects.link(o)
        o.hide_render = False
        a, d = i * 2.39996 + rnd.uniform(-.4, .4), rad * math.sqrt((i + .5) / n) * rnd.uniform(.8, 1.1)
        k = rnd.uniform(.7, 1.15) * (1.1 - .35 * d / rad)
        o.matrix_world = Matrix.Translation((d * math.cos(a), d * math.sin(a), 0)) @ Matrix.Rotation(rnd.uniform(0, 6.28), 4, "Z") @ Matrix.Rotation(rnd.uniform(-.2, .2), 4, "X") @ Matrix.Scale(k * spec.get("each", 1), 4)
        made.append(o)
    return made


def fixed(a):
    return tuple(map(fixed, a)) if isinstance(a, list) else a


def variants(spec):
    """Yield the objects of each variant, in a scene that shows nothing else. A row may name both a download and further looks we build ourselves."""
    if "from" in spec:
        yield from picked(spec)
    for v in range(spec.get("variants", 1) if "script" in spec else 0):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        models.start(DL)
        getattr(models, spec["script"])(random.Random(v * 77 + 5), v, **{k: fixed(a) for k, a in spec.get("args", {}).items()})
        yield [o for o in bpy.context.scene.objects if o.type in ("MESH", "CURVE")]


def picked(spec):
    bpy.ops.wm.open_mainfile(filepath=str(DL / spec["from"] / f"{spec['from']}.blend"))
    allobj = [o for o in bpy.data.objects if o.type in ("MESH", "CURVE")]
    for o in bpy.data.objects:
        o.hide_render, o.hide_viewport = True, False
        o.hide_set(False) if o.name in bpy.context.view_layer.objects else None
    for c in bpy.data.collections:
        c.hide_render = c.hide_viewport = False
    todo = [bpy.context.view_layer.layer_collection]
    while todo:
        todo += todo[0].children
        first = todo.pop(0)
        first.exclude = first.hide_viewport = False
    for v, pat in enumerate(spec["pick"]):
        objs = [o for o in allobj if re.fullmatch(pat, o.name)]
        assert objs, (spec["id"], pat, [o.name for o in allobj][:40])
        if "patch" in spec:
            objs = scatter(objs, spec, v * 31 + len(spec["id"]))
        for o in objs:
            o.hide_render = False
            if spec.get("lay"):  # tools and trunks that were scanned upright lie on the ground
                o.matrix_world = Matrix.Translation((0, 0, .1)) @ Matrix.Rotation(math.pi / 2, 4, spec["lay"]) @ o.matrix_world
        yield objs
        for o in objs:
            o.hide_render = True


for spec in json.loads((HERE / "props.json").read_text()):
    if ONLY and spec["id"] not in ONLY:
        continue
    rows = []
    for v, objs in enumerate(variants(spec)):
        bpy.context.view_layer.update()
        rows.append(shoot(setup(), objs, spec, f"{spec['id']}-{v}"))
    (OUT / f"{spec['id']}.json").write_text(json.dumps(rows))
    print("DONE", spec["id"], rows, flush=True)
