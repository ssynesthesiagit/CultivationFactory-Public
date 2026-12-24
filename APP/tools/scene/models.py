"""Models we build ourselves: what the CC0 libraries lack (bamboo, tiled roofs, lanterns, bridges ...). Metres, z up."""
import math, random
import bpy, numpy as np
from mathutils import Matrix, Vector

TAU = math.tau
DL = None
MATS = {}


def start(folder):
    global DL
    DL = folder
    MATS.clear()


def mat(tex=None, scale=1.0, tint=(1, 1, 1), color=(.5, .5, .5), rough=.8, metal=0.0, attr=False, glow=None, moss=0.0, shine=.5):
    """One material: a downloaded picture box-projected in metres, times a tint and (attr) the mesh's own colours."""
    key = (tex, scale, tint, color, rough, metal, attr, glow, moss, shine)
    if key in MATS:
        return MATS[key]
    m = MATS[key] = bpy.data.materials.new("m")
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value, b.inputs["Specular IOR Level"].default_value = rough, metal, shine
    out = None

    def times(a, c):
        x = n.new("ShaderNodeMix"); x.data_type, x.blend_type = "RGBA", "MULTIPLY"
        x.inputs["Factor"].default_value = 1.0
        l.new(a, x.inputs["A"])
        l.new(c, x.inputs["B"]) if hasattr(c, "links") else setattr(x.inputs["B"], "default_value", (*c, 1))
        return x.outputs["Result"]
    if tex:
        tc, mp = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (scale,) * 3
        l.new(tc.outputs["Object"], mp.inputs[0])
        for name in ("diff", "disp"):
            i = n.new("ShaderNodeTexImage")
            i.image = bpy.data.images.load(str(DL / tex / f"{name}.jpg"), check_existing=True)
            i.projection, i.projection_blend = "BOX", .3
            l.new(mp.outputs[0], i.inputs[0])
            if name == "diff":
                out = times(i.outputs[0], tint)
            else:
                i.image.colorspace_settings.name = "Non-Color"
                bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .5, .02
                l.new(i.outputs[0], bump.inputs["Height"]); l.new(bump.outputs[0], b.inputs["Normal"])
    if attr:
        a = n.new("ShaderNodeVertexColor"); a.layer_name = "Col"
        out = times(out, a.outputs[0]) if out else a.outputs[0]
    if moss:  # green and dark patches where water stays
        no, ra = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeValToRGB")
        co = n.new("ShaderNodeNewGeometry")
        no.inputs["Scale"].default_value, no.inputs["Detail"].default_value = 2.2, 9
        ra.color_ramp.elements[0].position, ra.color_ramp.elements[1].position = .62 - moss * .25, .74 - moss * .2
        l.new(co.outputs["Position"], no.inputs[0]); l.new(no.outputs[0], ra.inputs[0])
        x = n.new("ShaderNodeMix"); x.data_type = "RGBA"
        l.new(ra.outputs[0], x.inputs["Factor"]); l.new(out, x.inputs["A"]); x.inputs["B"].default_value = (.055, .075, .02, 1)
        out = x.outputs["Result"]
    if out:
        l.new(out, b.inputs["Base Color"])
    else:
        b.inputs["Base Color"].default_value = (*color, 1)
    if glow:
        b.inputs["Emission Color"].default_value, b.inputs["Emission Strength"].default_value = (*glow, 1), 1.0
    return m


STONE = dict(tex="worn_rock_natural_01", scale=.6, tint=(.66, .80, .93), moss=.35)
WOOD = dict(tex="weathered_planks", scale=.7, tint=(.75, .6, .5))
RED = dict(tex="rough_wood", scale=.9, tint=(1.05, .20, .12), rough=.55)


def add(verts, faces, material, colors=None, smooth=False, at=None):
    me = bpy.data.meshes.new("m")
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    if colors is not None:
        c = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
        rgba = np.ones((len(verts), 4)); rgba[:, :3] = colors
        c.data.foreach_set("color", rgba.ravel())
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(material)
    o = bpy.data.objects.new("m", me)
    bpy.context.scene.collection.objects.link(o)
    if at is not None:
        o.matrix_world = at
    return o


def place(x=0, y=0, z=0, rz=0, rx=0, ry=0):
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(rz, 4, "Z") @ Matrix.Rotation(ry, 4, "Y") @ Matrix.Rotation(rx, 4, "X")


def box(sx, sy, sz, material, at=None, bevel=.02, rough=0.0, rnd=None):
    v = [(x * sx / 2, y * sy / 2, z * sz) for z in (0, 1) for y in (-1, 1) for x in (-1, 1)]
    if rough and rnd:
        v = [(x + rnd.uniform(-rough, rough), y + rnd.uniform(-rough, rough), z + rnd.uniform(-rough, rough)) for x, y, z in v]
    o = add(v, [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)], material, at=at)
    if bevel:
        m = o.modifiers.new("b", "BEVEL"); m.width, m.segments = bevel, 3
    return o


def lathe(profile, material, sides=40, at=None, power=None, lift=0.0, smooth=True, flute=0.0):
    """Turn a profile [(radius, z)] around z. sides=6 gives a hexagonal body; lift raises the corners (eaves)."""
    v, f, n = [], [], len(profile)
    seg = sides if not power else sides * power
    for r, z in profile:
        for i in range(seg):
            a = TAU * i / seg
            k, up = 1.0, 0.0
            if power:  # polygon with `sides` corners, `power` points per edge
                loc = (i % power) / power * TAU / sides - math.pi / sides
                k = math.cos(math.pi / sides) / math.cos(loc)
                up = lift * (abs(loc) / (math.pi / sides)) ** 3 * (r / max(p[0] for p in profile)) ** 2
            if flute:
                k *= 1 - flute * abs(math.sin(a * 8))
            v.append((r * k * math.cos(a), r * k * math.sin(a), z + up))
    for j in range(n - 1):
        for i in range(seg):
            f.append((j * seg + i, j * seg + (i + 1) % seg, (j + 1) * seg + (i + 1) % seg, (j + 1) * seg + i))
    if profile[0][1] == profile[-1][1] and profile[0][0] and profile[-1][0]:   # a ring: closed below, open in the middle
        f += [((n - 1) * seg + i, (n - 1) * seg + (i + 1) % seg, (i + 1) % seg, i) for i in range(seg)]
    else:
        f.append(tuple(range(seg))[::-1]); f.append(tuple(range((n - 1) * seg, n * seg)))
    return add(v, f, material, smooth=smooth, at=at)


def cyl(r, h, m, at=None, sides=28, top=None): return lathe([(.0, 0), (r, 0), (r if top is None else top, h), (.0, h)], m, sides, at, smooth=False)


def tube(points, r, material, radii=None):
    c = bpy.data.curves.new("c", "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", r, 4
    s = c.splines.new("POLY"); s.points.add(len(points) - 1)
    for i, p in enumerate(points):
        s.points[i].co = (*p, 1)
        s.points[i].radius = radii[i] if radii else 1
    c.materials.append(material)
    o = bpy.data.objects.new("c", c)
    bpy.context.scene.collection.objects.link(o)
    return o


def field(z, step, material, colors=None, keep=None):
    """A height field as a mesh (z[y, x], metres)."""
    h, w = z.shape
    yy, xx = np.mgrid[0:h, 0:w]
    v = np.stack([(xx - (w - 1) / 2) * step, (yy - (h - 1) / 2) * step, z], -1).reshape(-1, 3)
    i = np.arange(h * w).reshape(h, w)
    q = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1)
    if keep is not None:
        q = q[keep[:-1, :-1] & keep[1:, 1:]]
    me = bpy.data.meshes.new("f")
    q = q.reshape(-1, 4)
    me.vertices.add(len(v)); me.vertices.foreach_set("co", v.ravel())
    me.loops.add(q.size); me.loops.foreach_set("vertex_index", q.ravel())
    me.polygons.add(len(q)); me.polygons.foreach_set("loop_start", np.arange(0, q.size, 4))
    me.update(calc_edges=True)
    if colors is not None:
        c = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
        rgba = np.ones((h * w, 4)); rgba[:, :3] = colors.reshape(-1, 3)
        c.data.foreach_set("color", rgba.ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(q), bool))
    me.materials.append(material)
    o = bpy.data.objects.new("f", me)
    bpy.context.scene.collection.objects.link(o)
    return o


def soft_noise(shape, cells, seed):
    rng = np.random.default_rng(seed)
    out = np.zeros(shape)
    for k in range(4):
        n = cells * 2 ** k
        g = rng.random((n + 2, n + 2))
        y, x = np.linspace(0, n, shape[0]), np.linspace(0, n, shape[1])
        yi, xi = y.astype(int), x.astype(int)
        fy, fx = (y - yi)[:, None], (x - xi)[None]
        fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
        a = g[yi][:, xi] * (1 - fx) + g[yi][:, xi + 1] * fx
        b = g[yi + 1][:, xi] * (1 - fx) + g[yi + 1][:, xi + 1] * fx
        out += (a * (1 - fy) + b * fy) / 2 ** k
    return out / 1.875


# --- plants

def bamboo(rnd, v, leaf=(.17, .27, .045), cane=(.23, .30, .07)):
    rng = np.random.default_rng(v + 3)
    cane = mat(color=tuple(cane), rough=.45)
    node = mat(color=(.42, .42, .22), rough=.6)
    P, C = [], []
    for k in range(15 + v * 2):
        a, d = k * 2.4, .16 * math.sqrt(k)
        x0, y0, lean = d * math.cos(a), d * math.sin(a), rnd.uniform(.35, 1.25)
        la, H = a + rnd.uniform(-.7, .7), rnd.uniform(5.2, 7.5)
        pts = []
        for i in range(19):
            t = i / 18
            out = lean * t ** 2.4
            pts.append(Vector((x0 + out * math.cos(la), y0 + out * math.sin(la), H * t * (1 - .06 * lean * t))))
        tube(pts, .036, cane, [1 - .75 * (i / 18) ** 2 for i in range(19)])
        for i in range(2, 18, 2):
            tube([pts[i] - Vector((0, 0, .012)), pts[i] + Vector((0, 0, .012))], .043 * (1 - .7 * (i / 18) ** 2), node)
        for i in range(6, 19):
            for _ in range(5):
                ba, bl = rnd.uniform(0, TAU), rnd.uniform(.25, .75) * (1.15 - .5 * i / 18)
                tip = pts[i] + Vector((bl * math.cos(ba), bl * math.sin(ba), rnd.uniform(-.05, .28)))
                for _ in range(11):
                    t = rnd.uniform(.35, 1.0)
                    q = pts[i].lerp(tip, t) + Vector((0, 0, -.18 * t * t))
                    P.append((*q, ba + rnd.gauss(0, .75), rnd.uniform(-.95, .1), rnd.uniform(.17, .3), rnd.uniform(-.6, .6)))
                    C.append(rnd.random())
    P, C = np.array(P), np.array(C)
    pos, yaw, pitch, L, roll = P[:, :3], P[:, 3], P[:, 4], P[:, 5], P[:, 6]
    d = np.stack([np.cos(yaw) * np.cos(pitch), np.sin(yaw) * np.cos(pitch), np.sin(pitch)], -1)
    s = np.stack([-np.sin(yaw) * np.cos(roll), np.cos(yaw) * np.cos(roll), np.sin(roll)], -1) * .019
    pts = np.stack([pos, pos + d * L[:, None] * .4 + s, pos + d * L[:, None] - np.array([0, 0, .04]), pos + d * L[:, None] * .4 - s], 1)
    n = len(P)
    base = np.array(leaf) * (.7 + .75 * C[:, None]) + (C[:, None] > .93) * np.array([.22, .13, .0])
    f = np.arange(n * 4).reshape(n, 4)
    add(pts.reshape(-1, 3), f, mat(attr=True, rough=.5), np.repeat(base, 4, 0))


def lotus(rnd, v):
    pad = mat(attr=True, rough=.35)
    for k in range(7 + v * 2):
        a, d, r = k * 2.4 + v, .27 * math.sqrt(k), rnd.uniform(.17, .34)
        cut, tint = rnd.uniform(0, TAU), rnd.uniform(.75, 1.3)
        V, C, F = [], [], []
        for j in range(9):
            for i in range(49):
                t, ang = j / 8, cut + .12 + (TAU - .24) * i / 48
                rr = r * t * (1 + .015 * math.sin(ang * 5 + k))
                vein = .5 + .5 * math.cos(ang * 16)
                V.append((rr * math.cos(ang), rr * math.sin(ang), .02 * t * t + .012 * math.sin(ang * 5 + k) * t * t))
                edge = 1.2 if j == 8 else 1
                C.append(tuple(c * tint * (.62 + .55 * t + .35 * vein ** 8 * (1 - t * .5)) * edge for c in (.040, .115, .038)))
        for j in range(8):
            for i in range(48):
                b = j * 49 + i
                F.append((b, b + 49, b + 50, b + 1))
        add(V, F, pad, np.array(C), smooth=True, at=place(d * math.cos(a), d * math.sin(a), rnd.uniform(0, .05) + k * .004))
    petal = mat(attr=True, rough=.5)
    for k in range(1 + v % 2 + (v == 2)):
        x, y = rnd.uniform(-.4, .4), rnd.uniform(-.4, .4)
        for ring, (n, L, up) in enumerate(((9, .17, .25), (8, .14, .7), (6, .1, 1.15))):
            for i in range(n):
                a = TAU * (i + ring * .5) / n
                V, C = [], []
                for j in range(6):
                    t = j / 5
                    w = .055 * math.sin(math.pi * min(1, t * .85 + .12)) * (L / .17)
                    for s in (-1, 0, 1):
                        V.append((L * t * math.cos(up * t), s * w, .1 + L * t * math.sin(up) + (.012 if s else 0)))
                        C.append((.95, .78 - .45 * t, .82 - .3 * t))
                F = [(j * 3 + s, j * 3 + 3 + s, j * 3 + 4 + s, j * 3 + 1 + s) for j in range(5) for s in (0, 1)]
                add(V, F, petal, np.array(C), smooth=True, at=place(x, y, 0, a))
        lathe([(.0, .1), (.035, .11), (.045, .17), (.03, .175)], mat(color=(.75, .6, .08)), 16, place(x, y, 0))


# --- stone

def stone_lantern(rnd, v):
    s = mat(**STONE)
    lathe([(.50, 0), (.50, .10), (.44, .14), (.44, .20)], s, 6, power=6, smooth=False)
    lathe([(.30, .2), (.26, .28), (.15, .34), (.13, .9), (.17, .98), (.36, 1.06), (.38, 1.14)], s, 6, power=6, smooth=False)
    lathe([(.24, 1.14), (.24, 1.5)], mat(color=(.9, .55, .2), glow=(1.0, .55, .2)), 6, power=2, smooth=False)
    lathe([(.60, 1.46), (.62, 1.52), (.47, 1.60), (.32, 1.70), (.17, 1.84), (.11, 1.9)], s, 6, power=10, lift=.12, smooth=False)
    for i in range(6):
        a = TAU * i / 6
        c = []
        for r, h in ((.62, 1.66), (.47, 1.66), (.32, 1.73), (.17, 1.86)):
            c.append((r * math.cos(a), r * math.sin(a), h))
        tube(c, .032, s)
    lathe([(.11, 1.88), (.15, 1.93), (.09, 1.98), (.13, 2.05), (.11, 2.13), (.0, 2.24)], s, 24)


def incense_burner(rnd, v):
    b = mat(tex="worn_rock_natural_01", scale=1.5, tint=(.62, .5, .27), rough=.4, metal=.6)
    lathe([(.0, .35), (.45, .4), (.66, .62), (.72, .86), (.66, 1.02), (.74, 1.08), (.78, 1.12), (.78, 1.18), (.66, 1.18), (.62, 1.05), (.0, 1.03)], b, 64)
    lathe([(.0, 1.02), (.62, 1.05), (.6, 1.08), (.3, 1.13), (.0, 1.15)], mat(tex="worn_rock_natural_01", scale=2, tint=(.8, .95, 1.1)), 40)
    for i in range(3):
        a = TAU * i / 3 + .5
        lathe([(.10, 0), (.08, .15), (.13, .5)], b, 16, place(.5 * math.cos(a), .5 * math.sin(a)))
    for s in (-1, 1):
        tube([(s * .72, -.17, 1.12), (s * .86, -.17, 1.3), (s * .9, -.1, 1.42), (s * .9, .1, 1.42), (s * .86, .17, 1.3), (s * .72, .17, 1.12)], .045, b)
    stick, em = mat(color=(.45, .2, .08)), mat(color=(1, .35, .1), glow=(1.0, .3, .05))
    for i in range(11):
        a, d = rnd.uniform(0, TAU), rnd.uniform(.02, .34)
        x, y = d * math.cos(a), d * math.sin(a)
        t = (x * 1.25, y * 1.25, 1.55 + rnd.uniform(-.06, .06))
        tube([(x, y, 1.1), t], .012, stick)
        lathe([(.0, -.02), (.02, 0), (.0, .025)], em, 8, place(*t))


def stele(rnd, v):
    s = mat(**STONE)
    d = mat(tex="worn_rock_natural_01", scale=.6, tint=(.36, .45, .54), moss=.2)
    box(1.35, .95, .16, s, place(), .04, .01, rnd)
    box(1.15, .72, .2, s, place(z=.16), .05, .01, rnd)
    box(.86, .24, 1.75, d, place(z=.36), .03)
    box(1.0, .34, .2, s, place(z=2.06), .07)
    tube([(-.44, 0, 2.27), (-.2, 0, 2.36), (.2, 0, 2.36), (.44, 0, 2.27)], .085, s)
    lathe([(.0, 2.36), (.1, 2.4), (.08, 2.5), (.0, 2.56)], s, 16)


def rock_block(sx, sy, sz, material, at, rnd):
    o = box(sx, sy, sz, material, at, 0, min(sx, sy, sz) * .13, rnd)
    m = o.modifiers.new("b", "BEVEL"); m.width, m.segments = min(sx, sy, sz) * .2, 3
    s = o.modifiers.new("s", "SUBSURF"); s.levels = s.render_levels = 2; s.subdivision_type = "SIMPLE"
    t = bpy.data.textures.new("n", "CLOUDS"); t.noise_scale = .16
    d = o.modifiers.new("d", "DISPLACE"); d.texture, d.strength, d.texture_coords = t, min(sx, sy, sz) * .22, "GLOBAL"
    return o


def stones(rnd):
    return [mat(tex="worn_rock_natural_01", scale=rnd.uniform(.5, .9), tint=t, moss=.45) for t in ((.66, .80, .92), (.5, .62, .73), (.82, .94, 1.02), (.62, .72, .72))]


def rubble(rnd, v):
    ms = stones(rnd)
    for i in range(24):
        a, d = i * 2.4, .2 * math.sqrt(i) * rnd.uniform(.8, 1.25)
        k = rnd.uniform(.5, 1.0) * (1.15 - d * .55)
        rock_block(.42 * k, .3 * k, .24 * k, rnd.choice(ms), place(d * math.cos(a), d * math.sin(a), max(0, .22 - d * .3), rnd.uniform(0, TAU), rnd.uniform(-.4, .4), rnd.uniform(-.4, .4)), rnd)


WALL_LEN = 4 * 1.524


def wall_strip(rnd, v):
    """Four squares of dry stone wall along x that join up with themselves; higher v = more fallen."""
    ms, L = stones(rnd), WALL_LEN
    courses = 6
    phase = rnd.uniform(0, TAU)
    for c in range(courses):
        z = c * .25
        for row in (-1, 0, 1):
            x = rnd.uniform(0, .3)
            end = x + L
            while x < end - .12:
                w = min(rnd.uniform(.28, .62), end - x)
                keep = 1.0 if v == 0 else .52 + .42 * math.sin(x / L * TAU * (1 + v % 2) + phase) + .15 * math.sin(x / L * TAU * 3)
                if c < 2 or c / courses < keep:
                    wd = .27 if row else .24
                    y = row * (.25 - c * .008) + rnd.uniform(-.03, .03)
                    seed = rnd.random()
                    m = rnd.choice(ms)
                    for k in (-1, 0, 1):
                        if -.6 < x + w / 2 + k * L < L + .6:
                            r2 = random.Random(seed)
                            rock_block(w * .97, wd, .27, m, place(x + w / 2 + k * L - L / 2, y, z, r2.uniform(-.07, .07), r2.uniform(-.09, .09), r2.uniform(-.05, .05)), r2)
                x += w


def column(rnd, v):
    s, r = mat(**STONE), .3
    x = -1.6
    for i, L in enumerate(((1.35, .9, .5), (2.1, .8, 0))[v % 2]):
        if not L:
            continue
        prof = [(r * .9, 0), (r, .03)] + [(r * (1 + .02 * math.sin(j)), .03 + (L - .06) * j / 8) for j in range(1, 8)] + [(r, L - .03), (r * .86, L)]
        lathe(prof, s, 48, place(x, rnd.uniform(-.12, .12) * (i + .2), r * .95, rnd.uniform(-.16, .16) * (i + .3), 0, math.pi / 2), flute=.07)
        x += L + rnd.uniform(.1, .25)
    box(.85, .85, .22, s, place(-1.75, .05, 0, .2, 0, .12), .05, .02, rnd)
    for _ in range(9):
        k = rnd.uniform(.1, .22)
        rock_block(k * 1.4, k, k * .8, s, place(rnd.uniform(-1.7, 1.7), rnd.choice((-1, 1)) * rnd.uniform(.35, .6), 0, rnd.uniform(0, 6)), rnd)


# --- wood, cloth, roofs

def bridge(rnd, v):
    """Arched footbridge along x, 6.4 squares long."""
    L, W, rise = 9.4, 2.7, .75
    dark = mat(tex="weathered_planks", scale=.7, tint=(.6, .5, .42))
    z = lambda x: rise * (1 - (2 * x / L) ** 2)
    tints = [mat(tex="weathered_planks", scale=.55 + .1 * i, tint=t) for i, t in enumerate(((1.05, .86, .7), (.88, .72, .6), (.98, .84, .72), (.76, .64, .55)))]
    x = -L / 2
    while x < L / 2 - .05:
        w = rnd.uniform(.17, .25)
        slope = math.atan2(z(x + w) - z(x), w)
        box(w - .018, W + rnd.uniform(-.09, .09), .07, rnd.choice(tints), place(x + w / 2, rnd.uniform(-.02, .02), z(x + w / 2), rnd.uniform(-.012, .012), 0, -slope), .012)
        x += w
    red = mat(**RED)
    for s in (-1, 1):
        y = s * (W / 2 - .12)
        for h, r in ((.95, .055), (.5, .035)):
            tube([(X, y, z(X) + h) for X in np.linspace(-L / 2 + .15, L / 2 - .15, 30)], r, red)
        for i in range(9):
            X = -L / 2 + .2 + (L - .4) * i / 8
            box(.15, .15, 1.12, red, place(X, y, z(X)), .02)
            lathe([(.0, 0), (.085, .02), (.1, .07), (.05, .1), (.085, .16), (.0, .26)], mat(color=(.55, .42, .16), rough=.4, metal=.7), 20, place(X, y, z(X) + 1.12))
        tube([(X, s * W / 2 * .97, z(X) - .02) for X in np.linspace(-L / 2, L / 2, 30)], .06, dark)


def tiled_roof(W, D, H, z0, tint, seed, ridge=.42, lift=.75, step=.02):
    """Hip roof with a sagging slope, raised corners and rows of half-round tiles; W along x. ridge = part of W left as ridge."""
    ny, nx = int(D / step), int(W / step)
    y, x = np.meshgrid((np.arange(ny) + .5) * step - D / 2, (np.arange(nx) + .5) * step - W / 2, indexing="ij")
    hx = (W - W * ridge) / 2  # run of the short hips
    tx, ty = (W / 2 - np.abs(x)) / hx, (D / 2 - np.abs(y)) / (D / 2)
    side = tx < ty  # the two short slopes
    t = np.clip(np.minimum(tx, ty), 0, 1)
    along = np.where(side, y, x)
    corner = np.clip(1 - np.abs(tx - ty) * 1.0, 0, 1) ** 2 * np.clip(1 - t * 1.6, 0, 1) ** 2
    z = H * (.42 * t + .58 * t ** 2.1) + lift * corner
    pitch, tile = .27, .30
    run = np.where(side, tx * hx, ty * D / 2)
    u = (along / pitch) % 1 - .5
    cover = np.sqrt(np.clip(1 - (u / .30) ** 2, 0, 1))
    pan = (np.abs(u) - .3).clip(0) / .2
    k = (run / tile) % 1
    row, col = np.floor(run / tile), np.floor(along / pitch)
    z = z + cover * .085 - pan * .035 + (1 - k) * np.where(cover > 0, .022, .035)
    rng = np.random.default_rng(seed)
    table = rng.random((97, 89))
    per = table[(row.astype(int) + side * 31) % 97, (col.astype(int) * 7 + (x > 0) * 13 + (y > 0) * 29) % 89]
    moss = np.clip(soft_noise(z.shape, 5, seed) * 2.6 - 1.25, 0, 1) * (1 - cover * .4)
    shade = (.68 + .5 * per) * (.55 + .45 * np.where(cover > 0, .4 + .6 * cover, .55)) * (1 - .45 * (k > .93))
    c = shade[..., None] * np.array(tint)
    c = c * (1 - moss[..., None] * .75) + moss[..., None] * .75 * np.array([.13, .17, .05])
    edge = np.minimum(D / 2 - np.abs(y), W / 2 - np.abs(x))
    mid = np.where(D / 2 - np.abs(y) < W / 2 - np.abs(x), np.abs(x) / (W / 2), np.abs(y) / (D / 2))
    field(z + z0, step, mat(attr=True, rough=.55), c, keep=edge > .42 * (1 - mid ** 2.6))  # the eaves swing out to the corners
    rm = mat(tex="worn_rock_natural_01", scale=.9, tint=tuple(q * 2.4 for q in tint), rough=.6)
    for sx in (-1, 1):
        for sy in (-1, 1):
            pts = []
            for i in range(26):
                q = i / 25 * .985
                X, Y = sx * (W / 2 - (1 - q) * hx), sy * (D / 2 - (1 - q) * D / 2)
                tt = 1 - q
                pts.append((X, Y, z0 + H * (.42 * tt + .58 * tt ** 2.1) + lift * np.clip(1 - tt * 1.6, 0, 1) ** 2 + .1))
            tube(pts, .1, rm)
            tube([(p[0], p[1], p[2] + .1) for p in pts[:19]], .055, rm)
            for j in range(3):
                q = pts[18 + j * 2]
                lathe([(.0, 0), (.09, .03), (.06, .12), (.08, .18), (.0, .28)], rm, 14, place(q[0], q[1], q[2] + .05))
    R = W * ridge / 2
    for h, r in ((.08, .17), (.27, .11), (.42, .075)):
        tube([(X, 0, z0 + H + h + .1 * (abs(X) / R) ** 4) for X in np.linspace(-R - .08, R + .08, 20)], r, rm)
    for sx in (-1, 1):  # curled ridge ends
        tube([(sx * R, 0, z0 + H + .2), (sx * (R + .16), 0, z0 + H + .5), (sx * (R + .1), 0, z0 + H + .8), (sx * (R - .12), 0, z0 + H + .88)], .12, rm, [1.2, 1.1, .8, .35])
    lathe([(.0, 0), (.16, .02), (.2, .16), (.1, .24), (.15, .36), (.0, .56)], mat(color=(.6, .43, .13), rough=.35, metal=.8), 24, place(0, 0, z0 + H + .42))


def shrine_roof(rnd, v):
    W, D = 7.2 * 1.524, 5.6 * 1.524
    tiled_roof(W, D, 2.5, 3.1, (.075, .11, .115), 4)
    red = mat(**RED)
    for sx in (-1, 1):
        for sy in (-1, 1):
            tube([(sx * 3.9, sy * 2.7, 2.6), (sx * 3.9, sy * 2.7, 3.2)], .15, red)


def shrine_floor(rnd, v):
    W, D = 6.4 * 1.524, 4.9 * 1.524
    s = mat(**STONE)
    ms = stones(rnd)
    box(W - .3, D - .3, .42, s, place(), .03)
    for i in range(16):  # edge stones
        for sy in (-1, 1):
            box(W / 16 - .02, .5, .47, rnd.choice(ms), place(-W / 2 + W / 32 + i * W / 16, sy * (D / 2 - .25)), .03, .008, rnd)
    for i in range(12):
        for sx in (-1, 1):
            box(.5, D / 12 - .02, .47, rnd.choice(ms), place(sx * (W / 2 - .25), -D / 2 + D / 24 + i * D / 12), .03, .008, rnd)
    tints = [mat(tex="weathered_planks", scale=.5 + .12 * i, tint=t) for i, t in enumerate(((.8, .55, .4), (.68, .46, .34), (.88, .62, .46)))]
    n = 26
    for i in range(n):
        x = -W / 2 + .5
        cut = rnd.uniform(1.5, 5)
        y = -D / 2 + .5 + (D - 1) * (i + .5) / n
        for a, b in ((x, x + cut), (x + cut, W / 2 - .5)):
            box(b - a - .012, (D - 1) / n - .012, .06, rnd.choice(tints), place((a + b) / 2, y, .45), .008)
    red = mat(**RED)
    for sx in (-1, -.36, .36, 1):
        for sy in (-1, 1):
            lathe([(.3, .45), (.3, .55), (.2, .6), (.17, .62), (.17, 3)], red, 28, place(sx * 3.9, sy * 2.7))
            lathe([(.34, .45), (.34, .54), (.24, .62)], s, 28, place(sx * 3.9, sy * 2.7))
    for sx in (-1, 1):  # low railings on the short sides
        for h in (.95, 1.3):
            tube([(sx * 3.9, -2.7, h), (sx * 3.9, 2.7, h)], .05, red)
    for i in range(3):  # steps to the south
        box(2.6, .42, .42 - i * .13, rnd.choice(ms), place(0, -D / 2 - .17 - i * .38), .03, .006, rnd)


def offering_table(rnd, v):
    w = mat(**RED)
    box(2.2, .85, .08, w, place(z=.85), .02)
    for sx in (-1, 1):
        for sy in (-1, 1):
            box(.1, .1, .85, w, place(sx * .98, sy * .33), .01)
        tube([(sx * 1.1, -.42, .95), (sx * 1.18, 0, 1.0), (sx * 1.1, .42, .95)], .04, w)
    cloth = mat(color=(.62, .36, .06), rough=.7)
    box(.75, .9, .02, cloth, place(z=.93), .005)
    bronze = mat(color=(.5, .36, .13), rough=.35, metal=.8)
    lathe([(.0, 0), (.1, .01), (.16, .1), (.17, .17), (.13, .17), (.0, .12)], bronze, 30, place(0, 0, .95))
    for sx in (-1, 1):
        lathe([(.17, 0), (.2, .04), (.0, .05)], mat(color=(.75, .78, .76), rough=.3), 30, place(sx * .55, 0, .93))
        for i in range(4):
            a = TAU * i / 3
            q = (0, 0, .13) if i == 3 else (.075 * math.cos(a), .075 * math.sin(a), .05)
            lathe([(.0, -.07), (.055, -.045), (.075, 0), (.05, .05), (.0, .06)], mat(color=(.75, .22, .06) if sx < 0 else (.8, .5, .08), rough=.4), 18, place(sx * .55 + q[0], q[1], .98 + q[2]))
        lathe([(.07, 0), (.05, .03), (.03, .05), (.03, .22)], mat(color=(.72, .1, .06), rough=.4), 16, place(sx * .92, .1, .93))
        lathe([(.0, -.01), (.022, .02), (.0, .07)], mat(color=(1, .7, .25), glow=(1, .6, .2)), 10, place(sx * .92, .1, 1.17))


def banner(rnd, v):
    wood = mat(**WOOD)
    lathe([(.0, 0), (.28, 0), (.25, .12), (.1, .2)], mat(**STONE), 20)
    tube([(0, 0, 0), (0, 0, 3.6)], .045, wood)
    tube([(-.12, 0, 3.4), (1.05, .03, 3.42)], .032, wood)
    V, C, F = [], [], []
    base = ((.62, .07, .05), (.12, .22, .42))[v % 2]
    nx, nz = 60, 90
    for j in range(nz):
        for i in range(nx):
            t, s = j / (nz - 1), i / (nx - 1)
            sway = .42 * t ** 1.3 + .07 * math.sin(s * 9 + t * 4) * t
            V.append((.06 + s * .9 + .06 * t * math.sin(t * 7), .03 + sway, 3.4 - 1.9 * t + .25 * t * t))
            edge = s < .07 or s > .93 or t > .95
            bar = int((t - .15) / .1)
            mark = abs(s - .5) < .2 and .15 < t < .75 and (t - .15) / .1 % 1 < .55 and (bar % 3 == 1 or abs(s - .5) > .035)
            C.append((.8, .6, .2) if edge else (.88, .82, .68) if mark else base)
    for j in range(nz - 1):
        for i in range(nx - 1):
            b = j * nx + i
            F.append((b, b + 1, b + nx + 1, b + nx))
    add(V, F, mat(attr=True, rough=.8), np.array(C), smooth=True)


# --- walls: four squares along x that join up with themselves

def coping(D, z0, tint, seed, lift=.32, half=.42, moss=1.0):
    """A small two-sided tile roof along the wall top."""
    step, L = .015, WALL_LEN
    ny, nx = int(half * 2 / step), round(L / step)
    y, x = np.meshgrid((np.arange(ny) + .5) * step - half, (np.arange(nx) + .5) * L / nx - L / 2, indexing="ij")
    pitch, tile = L / 32, .21
    u, run = (x / pitch) % 1 - .5, half - np.abs(y)
    cover, k = np.sqrt(np.clip(1 - (u / .3) ** 2, 0, 1)), (run / tile) % 1
    t = run / half
    z = lift * (.5 * t + .5 * t * t) + cover * .05 + (1 - k) * .02
    table = np.random.default_rng(seed).random((64, 32))
    per = table[(np.floor(run / tile).astype(int) + (y > 0) * 9) % 64, np.floor((x + L / 2) / pitch).astype(int) % 32]
    grow = np.clip(soft_noise(z.shape, 6, seed) * 2.6 - 1.4, 0, 1) * np.clip(1.4 - 1.4 * np.abs(x) / (L / 2), 0, 1) * moss
    shade = (.7 + .45 * per) * (.5 + .5 * cover) * (1 - .4 * (k > .9))
    c = shade[..., None] * np.array(tint) * (1 - grow[..., None] * .7) + grow[..., None] * .7 * np.array([.12, .16, .05])
    field(z + z0, L / nx, mat(attr=True, rough=.5), c)
    rm = mat(color=tuple(q * .9 for q in tint), rough=.5)
    for h, r in ((.03, .085), (.12, .055)):
        tube([(X, 0, z0 + lift + h) for X in np.linspace(-L / 2 - .1, L / 2 + .1, 12)], r, rm)


def garden_wall(rnd, v, plaster=(.72, .69, .62), tiles=(.075, .085, .09)):
    box(WALL_LEN + .1, .52, 2.3, mat(tex="clay_plaster", scale=.5, tint=plaster), place(), 0)
    coping(.9, 2.3, tiles, 5 + v)


def brick_wall(rnd, v, tint=(.62, .66, .7), wide=.5, w=WALL_LEN / 20, tall=2.0, gone=0.0):
    ms = [mat(tex="worn_rock_natural_01", scale=1.3, tint=tuple(c * k for c in tint), moss=.25) for k in (.75, .9, 1.0, 1.15)]
    box(WALL_LEN + .1, wide - .06, tall - .02, mat(color=(.14, .13, .12)), place(), 0)
    rows, n = max(1, round(wide / (w * .5))), round(WALL_LEN / w)
    for c in range(3):
        for r in range(rows):
            for i in range(n):
                if c == 2 and rnd.random() < gone:
                    continue
                x = -WALL_LEN / 2 + (i + .5 + (r + c) % 2 * .5) * w
                m, dz, rz = rnd.choice(ms), rnd.uniform(-.012, .012), rnd.uniform(-.012, .012)
                for k in ((0, -WALL_LEN) if x > WALL_LEN / 2 - w * .6 else (0,)):
                    box(w - .02, wide / rows - .02, .16, m, place(x + k, -wide / 2 + (r + .5) * wide / rows, tall - .30 + c * .13 + dz, rz), .014)


def rampart(rnd, v):
    """A broad fortress wall: paving between two rows of battlements."""
    ms = stones(rnd)
    box(WALL_LEN + .1, 1.3, 2.9, mat(**STONE), place(), 0)
    n = 10
    for i in range(n):
        x = -WALL_LEN / 2 + (i + .5) * WALL_LEN / n
        for y in (-.27, .27):
            box(WALL_LEN / n - .03, .5, .14, rnd.choice(ms), place(x, y, 2.88), .03, .006, rnd)
    for i in range(8):
        x = -WALL_LEN / 2 + (i + .5) * WALL_LEN / 8
        for y in (-.62, .62):
            box(WALL_LEN / 8 - (.03 if i % 2 else .28), .26, .5 if i % 2 else .22, rnd.choice(ms), place(x, y, 2.9), .035, .008, rnd)


def earth_wall(rnd, v):
    n, k = 220, 24
    step, L = WALL_LEN / n, WALL_LEN
    y, x = np.meshgrid(np.linspace(-1, 1, k), np.linspace(-L / 2, L / 2, n + 1), indexing="ij")
    wob = sum(np.sin(x / L * TAU * m + p + y * 2) * a for m, p, a in ((2, 1, .05), (5, 2.2, .035), (11, .4, .02), (23, 3, .012)))
    z = 1.75 + wob - np.clip(np.abs(y) - .72, 0, 1) ** 1.5 * 9
    c = (.75 + .25 * soft_noise(z.shape, 20, 4) + wob)[..., None] * np.array([.42, .29, .17])
    c *= (1 - .3 * (np.sin(y * 9) > .8))[..., None]
    v3 = np.stack([x, y * .36, z], -1).reshape(-1, 3)
    i = np.arange(z.size).reshape(z.shape)
    add(v3, np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4), mat(tex="dirt_floor", scale=.5, attr=True), c.reshape(-1, 3), smooth=True)


def lattice(rnd, v):
    d = mat(**WOOD)
    box(WALL_LEN + .1, .20, .14, mat(**RED), place(z=2.1), .02)
    box(WALL_LEN + .1, .09, 1.9, d, place(z=.1), 0)
    for i in range(4):
        x = -WALL_LEN / 2 + (i + .5) * WALL_LEN / 4
        box(.27, .27, 2.35, mat(**RED), place(x), .03)
        lathe([(.0, 0), (.16, .0), (.17, .05), (.07, .1), (.0, .2)], mat(color=(.5, .36, .12), rough=.4, metal=.7), 20, place(x, 0, 2.35))
        for s in (-1, 1):
            box(.12, .5, .1, d, place(x + s * WALL_LEN / 8, 0, 2.05), .02)


def cane_fence(rnd, v, tint=(1.0, .86, .45), r=.05, tall=1.7, lash=True):
    n = int(WALL_LEN / (r * 2.15))
    ms = [mat(tex="bamboo_wall", scale=.8, tint=tuple(c * k for c in tint)) for k in (.7, .9, 1.1)]
    for i in range(n):
        x = -WALL_LEN / 2 + (i + .5) * WALL_LEN / n
        h = tall + rnd.uniform(-.12, .12)
        lathe([(r, 0), (r, h), (r * .72, h + .002), (r * .66, h - .1), (.0, h - .1)], rnd.choice(ms), 14, place(x, rnd.uniform(-.03, .03), 0, 0, rnd.uniform(-.05, .05)))
    if lash:
        for y in (-r * 1.7, r * 1.7):
            tube([(-WALL_LEN / 2 - .1, y, tall - .28), (WALL_LEN / 2 + .1, y, tall - .28)], r * .75, ms[1])


def palisade(rnd, v):
    n = 28
    ms = [mat(tex="chinese_cedar_bark", scale=.8, tint=t) for t in ((.8, .66, .52), (1.0, .84, .68))]
    cut = mat(color=(.52, .38, .22))
    for i in range(n):
        x, r, h = -WALL_LEN / 2 + (i + .5) * WALL_LEN / n, rnd.uniform(.095, .118), rnd.uniform(2.1, 2.5)
        at = place(x, rnd.uniform(-.04, .04), 0, 0, rnd.uniform(-.06, .06), rnd.uniform(-.03, .03))
        lathe([(r, 0), (r, h)], rnd.choice(ms), 12, at)
        lathe([(r, h), (r * .5, h + .16), (.0, h + .3)], cut, 9, at, smooth=False)
    for y in (-.13, .13):
        tube([(-WALL_LEN / 2 - .1, y, 1.7), (WALL_LEN / 2 + .1, y, 1.7)], .05, ms[0])


def balustrade(rnd, v):
    m = mat(tex="marble_01", scale=.6, tint=(.62, .9, .76), rough=.35)
    box(WALL_LEN + .1, .46, .3, m, place(), .02)
    box(WALL_LEN + .1, .16, .8, m, place(z=.3), .02)
    box(WALL_LEN + .1, .28, .14, m, place(z=1.1), .05)
    for i in range(4):
        x = -WALL_LEN / 2 + (i + .5) * WALL_LEN / 4
        box(.36, .36, 1.35, m, place(x), .04)
        lathe([(.0, 0), (.15, .0), (.12, .06), (.17, .16), (.11, .28), (.0, .34)], m, 28, place(x, 0, 1.35), flute=.1)


def cliff_wall(rnd, v):
    """A ridge of rock, broader and wilder than masonry."""
    ms = [mat(tex="rock_face_03", scale=.35, tint=t, moss=.3) for t in ((.8, .84, .9), (.66, .7, .76), (.92, .93, .95))]
    for layer, (n, h, k) in enumerate(((13, 1.6, .95), (11, 2.4, .7), (8, 3.1, .45))):
        for i in range(n):
            x, y, w = -WALL_LEN / 2 + (i + rnd.uniform(.2, .8)) * WALL_LEN / n, rnd.uniform(-.34, .34) * k, rnd.uniform(.6, .95)
            seed, m, spin = rnd.random(), rnd.choice(ms), rnd.uniform(-.7, .7)
            for j in (-1, 0, 1):
                if abs(x + j * WALL_LEN) < WALL_LEN / 2 + 1:
                    rock_block(w, k * rnd.uniform(.95, .96), h, m, place(x + j * WALL_LEN, y, -.1, spin, .05), random.Random(seed))


def barrier(rnd, v):
    s, g = mat(**STONE), mat(color=(.35, .85, 1.0), glow=(.35, .9, 1.2))
    for i in range(4):
        x = -WALL_LEN / 2 + (i + .5) * WALL_LEN / 4
        box(.42, .42, .3, s, place(x), .05)
        lathe([(.13, .3), (.17, .6), (.0, 1.25)], g, 6, place(x, 0, 0, i), smooth=False)
    box(WALL_LEN + .1, .13, 1.0, g, place(), .03)


# --- things to stand behind, sit on, carry off

def BRONZE(): return mat(tex="worn_rock_natural_01", scale=1.5, tint=(.62, .5, .27), rough=.4, metal=.6)
def IRON(): return mat(tex="worn_rock_natural_01", scale=2, tint=(.2, .21, .23), rough=.45, metal=.7)
def CLOTH(c): return mat(color=c, rough=.85)


def planks(sx, sy, z, rnd, tints=((.95, .78, .62), (.8, .66, .54), (.88, .74, .62)), w=.2, thick=.05, along="x", at=(0, 0)):
    """A board floor of sx by sy metres."""
    ms = [mat(tex="weathered_planks", scale=.6 + .1 * i, tint=t) for i, t in enumerate(tints)]
    n = max(1, round((sy if along == "x" else sx) / w))
    for i in range(n):
        c = (i + .5) / n - .5
        if along == "x":
            box(sx + rnd.uniform(-.03, .03), sy / n - .012, thick, rnd.choice(ms), place(at[0], at[1] + c * sy, z, rnd.uniform(-.004, .004)), .008)
        else:
            box(sx / n - .012, sy + rnd.uniform(-.03, .03), thick, rnd.choice(ms), place(at[0] + c * sx, at[1], z, rnd.uniform(-.004, .004)), .008)


def sheet(f, nu, nv, color, material=None):
    """A cloth: f(u, v) gives a point, color(u, v) its colour."""
    V = [f(i / (nu - 1), j / (nv - 1)) for j in range(nv) for i in range(nu)]
    C = [color(i / (nu - 1), j / (nv - 1)) for j in range(nv) for i in range(nu)]
    F = [(j * nu + i, j * nu + i + 1, j * nu + nu + i + 1, j * nu + nu + i) for j in range(nv - 1) for i in range(nu - 1)]
    return add(V, F, material or mat(attr=True, rough=.85), np.array(C), smooth=True)


def door(rnd, v, wide=1.45):
    red = mat(**RED)
    n = 1 if wide < 2 else 2
    for k in range(n):
        x = (k - (n - 1) / 2) * wide / n
        box(wide / n - .03, .11, 2.2, mat(tex="weathered_planks", scale=.7, tint=(.9, .62, .44)), place(x), .015)
        for z in (.4, 1.75, 2.18):
            box(wide / n - .03, .17, .1, red, place(x, 0, z), .015)
        for i in range(4):
            lathe([(.0, 0), (.035, .0), (.03, .03), (.0, .04)], mat(color=(.6, .45, .16), rough=.35, metal=.8), 14, place(x - wide / n * .36 + i * wide / n * .24, 0, 2.28))
    for s in (-1, 1):
        box(.13, .24, 2.35, red, place(s * (wide / 2 + .03)), .02)


def window(rnd, v):
    d = mat(**WOOD)
    box(2.9, .2, .14, d, place(z=1.7), .02); box(2.9, .26, .9, d, place(), .02)
    for i in range(9):
        box(.05, .06, .8, d, place(-1.35 + i * 2.7 / 8, 0, .9), .005)
    box(2.8, .02, .75, mat(color=(.8, .72, .55)), place(z=.92), 0)


def barricade(rnd, v):
    for i in range(9):
        L = rnd.uniform(1.4, 2.6)
        box(L, .17, .06, mat(tex="weathered_planks", scale=.6, tint=rnd.choice(((.95, .76, .6), (.74, .6, .5)))), place(rnd.uniform(-.5, .5), rnd.uniform(-.35, .35), .15 + i * .09, rnd.uniform(-.55, .55), rnd.uniform(-.3, .3), rnd.uniform(-.12, .12)), .01)
    for s in (-1, -.3, .4, 1):
        tube([(s * 1.1, -.5, 0), (s * 1.1 + .15, .45, 1.25)], .06, mat(tex="chinese_cedar_bark", scale=.8, tint=(.9, .75, .6)), [1, .7])


def pillar(rnd, v, red=False):
    s = mat(**RED) if red else mat(**STONE)
    r = .42
    lathe([(.68, 0), (.68, .16), (.6, .2)], mat(**STONE), 4, place(rz=math.pi / 4), power=8, smooth=False)
    lathe([(r * 1.3, .2), (r * 1.35, .3), (r, .45), (r, 3.0), (r * 1.2, 3.1), (r * 1.25, 3.22), (r * .9, 3.26)], s, 48, flute=0 if red else .06)
    box(1.05, 1.05, .16, mat(**STONE), place(z=3.2), .03)


def crystal_block(rnd, v):
    ice = mat(tex="marble_01", scale=.4, tint=(.55, .82, 1.0), rough=.15)
    for i in range(7):
        a, d = i * 2.4, .16 * math.sqrt(i)
        lathe([(.42 - d * .3, 0), (.46 - d * .3, .8), (.3 - d * .25, 1.7 - d * 1.2), (.04, 2.1 - d * 1.6)], ice, 6, place(d * math.cos(a) * 1.6, d * math.sin(a) * 1.6, 0, a, .16 * math.cos(a), .16 * math.sin(a)), smooth=False)


def cart(rnd, v, load=False):
    planks(1.9, 1.15, .75, rnd)
    w = mat(**WOOD)
    for s in (-1, 1):
        box(1.95, .06, .38, w, place(0, s * .58, .78), .01)
        tube([(.8, s * .42, .72), (2.1, s * .36, .55)], .045, w)
        wheel(.62, w, place(-.1, s * .72, .62, 0, math.pi / 2))
    box(.06, 1.15, .38, w, place(-.95, 0, .78), .01)
    if load:
        for i in range(60):
            c = rnd.choice(((.62, .12, .05), (.7, .42, .06), (.2, .34, .07), (.55, .5, .12)))
            k = rnd.uniform(.07, .12)
            lathe([(.0, -k), (k * .8, -k * .5), (k, 0), (k * .8, k * .5), (.0, k * .9)], CLOTH(c), 12, place(rnd.uniform(-.85, .85), rnd.uniform(-.45, .45), .9 + rnd.uniform(0, .18)))


def wheel(r, m, at):
    ring = [(r * math.cos(a), r * math.sin(a), 0) for a in np.linspace(0, TAU, 40)]
    for o in [tube(ring, .045, m)] + [tube([(0, 0, 0), (r * math.cos(a), r * math.sin(a), 0)], .025, m) for a in np.linspace(0, TAU, 11)[:-1]] + [lathe([(.09, -.08), (.09, .08)], m, 16)]:
        o.matrix_world = at


def rope_coil(rnd, v):
    m = mat(tex="rough_wood", scale=3, tint=(1.4, 1.1, .7))
    tube([((.16 + .02 * (i % 40) / 40 * (1 + i // 40 % 3)) * 1.6 * math.cos(i / 40 * TAU), (.16 + .02 * (i // 40 % 3)) * 1.6 * math.sin(i / 40 * TAU), .03 + i / 40 * .022) for i in range(320)], .026, m)


def bell(rnd, v):
    b, r = BRONZE(), mat(**RED)
    for s in (-1, 1):
        box(.18, .18, 2.3, r, place(s * .85), .02)
    box(2.2, .22, .2, r, place(z=2.3), .03)
    lathe([(.0, 2.15), (.2, 2.13), (.36, 2.0), (.42, 1.6), (.46, 1.0), (.54, .86), (.5, .84), (.0, 1.5)], b, 48)


def prayer_wheel(rnd, v):
    b, r = BRONZE(), mat(**RED)
    lathe([(.5, 0), (.5, .15), (.36, .2)], mat(**STONE), 8, power=4, smooth=False)
    lathe([(.36, .3), (.4, .36), (.38, .45), (.38, 1.1), (.4, 1.2), (.36, 1.26), (.1, 1.34), (.05, 1.5), (.0, 1.55)], b, 40)
    for i in range(10):
        a = TAU * i / 10
        box(.03, .1, .5, r, place(.385 * math.cos(a), .385 * math.sin(a), .52, a), .005)


def cushion(rnd, v):
    c = ((.45, .09, .06), (.5, .36, .1), (.1, .2, .3))[v % 3]
    lathe([(.0, 0), (.3, .01), (.36, .06), (.37, .1), (.33, .16), (.12, .18), (.0, .165)], mat(tex="rough_wood", scale=2, tint=tuple(q * 3 for q in c)), 40, flute=.05)


def gong(rnd, v):
    r = mat(**RED)
    for s in (-1, 1):
        box(.16, .16, 2.0, r, place(s * .8), .02); box(.16, .75, .12, r, place(s * .8), .02)
    box(2.0, .2, .16, r, place(z=2.0), .03)
    lathe([(.0, 0), (.2, .05), (.22, .02), (.55, .03), (.62, -.05)], BRONZE(), 48, place(0, 0, 1.15, 0, math.pi / 2))


def stall(rnd, v):
    a, b = (((.62, .1, .06), (.56, .49, .36)), ((.12, .28, .4), (.56, .51, .4)), ((.5, .34, .06), (.52, .46, .34)))[v % 3]
    w = mat(**WOOD)
    for sx in (-1, 1):
        for sy in (-1, 1):
            tube([(sx * 1.32, sy * .85, 0), (sx * 1.32, sy * .85, 2.3)], .05, w)
    box(2.6, .7, .8, w, place(0, -.55), .02)
    f = lambda u, t: ((u - .5) * 3.0, (t - .5) * 2.3, 2.75 - abs(t - .5) * 1.0 + .06 * math.sin(u * TAU * 3) * abs(t - .5) - .05 * math.sin(u * math.pi) + (.04 * math.sin(u * 40) if t in (0, 1) else 0))
    sheet(f, 91, 41, lambda u, t: tuple(c * (.9 + .1 * math.sin(u * 60 + t * 9)) for c in (a if int(u * 10) % 2 else b)))


def sacks(rnd, v, n=5):
    for i in range(n):
        a, d = i * 2.4, .2 * math.sqrt(i)
        m = mat(tex="rough_wood", scale=2.5, tint=rnd.choice(((1.3, 1.05, .7), (1.1, .95, .7), (1.45, 1.25, .95))))
        o = lathe([(.0, 0), (.24, .02), (.3, .15), (.29, .38), (.2, .52), (.09, .56), (.12, .64), (.0, .62)], m, 28, place(d * math.cos(a), d * math.sin(a), 0 if i < 4 else .3, a, rnd.uniform(-.35, .35), rnd.uniform(-.35, .35)), flute=.08)


def bags(rnd, v):
    """Two staggered courses of sand bags."""
    m = [mat(tex="rough_wood", scale=2.5, tint=t) for t in ((1.25, 1.1, .8), (1.05, .95, .72), (1.4, 1.2, .9))]
    for c in range(4):
        for r in range(2 if c < 2 else 1):
            for i in range(5 - c % 2):
                o = lathe([(.0, -.3), (.12, -.29), (.17, -.2), (.18, 0), (.17, .2), (.12, .29), (.0, .3)], rnd.choice(m), 20, place((i - 2 + c % 2 * .5) * .56, (r - .5) * .36 if c < 2 else 0, .13 + c * .2, rnd.uniform(-.08, .08), 0, math.pi / 2) @ Matrix.Diagonal((.72, 1.15, 1, 1)))


def well(rnd, v):
    ms = stones(rnd)
    for c in range(3):
        for i in range(14):
            a = TAU * (i + c * .5) / 14
            rock_block(.36, .3, .3, rnd.choice(ms), place(.82 * math.cos(a), .82 * math.sin(a), c * .27, a + math.pi / 2), rnd)
    lathe([(.0, .1), (.72, .1)], mat(color=(.02, .05, .055), rough=.05), 40)
    w = mat(**WOOD)
    for s in (-1, 1):
        box(.13, .13, 1.9, w, place(s * 1.02), .015)
    tube([(-1.1, 0, 1.75), (1.1, 0, 1.75)], .07, w)
    tube([(0, 0, 1.75), (0, 0, .6)], .02, mat(tex="rough_wood", scale=3, tint=(1.4, 1.1, .7)))
    lathe([(.13, .5), (.17, .8), (.155, .8), (.12, .55), (.0, .55)], w, 20)


def haystack(rnd, v, n=9000, r=1.0, h=1.5):
    rng = np.random.default_rng(v)
    a, q = rng.random(n) * TAU, rng.random(n) ** .5
    z = h * (1 - q ** 1.7) * rng.uniform(.9, 1.03, n)
    pos = np.stack([r * q * np.cos(a), r * q * np.sin(a), z], -1)
    yaw, L = a + rng.normal(0, .8, n), rng.uniform(.14, .4, n)
    d = np.stack([np.cos(yaw), np.sin(yaw), -h / r * 1.0 * q], -1); d /= np.linalg.norm(d, axis=1)[:, None]
    s = np.stack([-np.sin(yaw), np.cos(yaw), np.zeros(n)], -1) * .009
    p = np.stack([pos - s, pos + s, pos + d * L[:, None] + s, pos + d * L[:, None] - s], 1).reshape(-1, 3)
    c = np.array([.62, .44, .16]) * rng.uniform(.45, 1.35, n)[:, None]
    add(p, np.arange(n * 4).reshape(n, 4), mat(attr=True), np.repeat(c, 4, 0))
    lathe([(r * .98, 0)] + [(r * k * .97, h * (1 - k ** 1.7) * .95) for k in (.9, .75, .6, .4, .2, .02)], mat(color=(.28, .19, .07)), 40)


def fence(rnd, v):
    m = mat(tex="weathered_planks", scale=.7, tint=(.95, .8, .66))
    for i in range(3):
        box(.13, .13, 1.15, m, place(-.7 + i * .7), .015)
    for z in (.45, .9):
        box(1.6, .06, .13, m, place(0, .09, z, rnd.uniform(-.02, .02)), .01)


def weapons(rnd, v):
    w, iron, red = mat(**WOOD), IRON(), CLOTH((.6, .07, .05))
    for s in (-1, 1):
        box(.1, .55, .1, w, place(s * .75), .01); box(.1, .1, 1.2, w, place(s * .75), .01)
    for y in (-.1, .12):
        box(1.6, .07, .08, w, place(0, y, .75 + y), .01)
    for i in range(6):
        x = -.62 + i * .25
        p, q = Vector((x, -.35, .05)), Vector((x + rnd.uniform(-.05, .05), .55, 2.0 + rnd.uniform(-.2, .2)))
        tube([p, q], .022, w)
        d = (q - p).normalized()
        tube([q, q + d * .12, q + d * .34], .06, iron, [.6, 1, .05])
        lathe([(.02, 0), (.07, -.03), (.05, -.2), (.0, -.22)], red, 12, place(*q))


def brazier(rnd, v):
    i = IRON()
    for k in range(3):
        a = TAU * k / 3
        tube([(.5 * math.cos(a), .5 * math.sin(a), 0), (.3 * math.cos(a), .3 * math.sin(a), .75)], .04, i)
    lathe([(.0, .55), (.3, .6), (.48, .8), (.5, .92), (.46, .92), (.42, .82), (.0, .72)], i, 40)
    for k in range(34):
        a, d, hot = k * 2.4, .07 * math.sqrt(k), rnd.random()
        rock_block(.12, .1, .1, mat(color=(1, .3, .05), glow=(2.0 * hot, .5 * hot * hot, .04)) if hot > .45 else mat(color=(.03, .028, .026)), place(d * math.cos(a), d * math.sin(a), .8 + rnd.uniform(0, .07), a, a), rnd)


def fire_pit(rnd, v):
    ms = stones(rnd)
    for i in range(11):
        a = TAU * i / 11
        rock_block(.3, .22, .22, rnd.choice(ms), place(.52 * math.cos(a), .52 * math.sin(a), 0, a + 1.57), rnd)
    lathe([(.0, .04), (.46, .02)], mat(color=(.04, .038, .036)), 30)
    for i in range(6):
        a = TAU * i / 6 + .3
        tube([(.4 * math.cos(a), .4 * math.sin(a), .06), (.03, .02, .3)], .05, mat(tex="chinese_cedar_bark", scale=.9, tint=(.45, .36, .3)))


def ballista(rnd, v):
    w, i = mat(**WOOD), IRON()
    box(2.6, .3, .25, w, place(z=.75), .02); box(.3, 1.4, .2, w, place(.6, 0, .95), .02)
    for s in (-1, 1):
        tube([(.7, s * .6, 1.05), (.5, s * 1.1, 1.05), (.0, s * 1.55, 1.05)], .07, w, [1, .9, .5])
        tube([(.0, s * 1.55, 1.05), (-.75, 0, 1.05)], .014, CLOTH((.7, .62, .45)))
        wheel(.42, w, place(-.5, s * .5, .42, 0, math.pi / 2)); wheel(.42, w, place(.8, s * .5, .42, 0, math.pi / 2))
    tube([(-.75, 0, 1.05), (1.6, 0, 1.05)], .03, w)
    tube([(1.55, 0, 1.05), (1.65, 0, 1.05), (1.95, 0, 1.05)], .07, i, [.5, 1, .05])


def tent(rnd, v):
    a, b = (((.60, .50, .35), (.5, .08, .05)), ((.42, .45, .40), (.1, .2, .32)), ((.66, .56, .42), (.42, .3, .08)))[v % 3]
    W, D, H = 4.2, 3.4, 2.4
    def f(u, t):
        y = (t - .5) * D
        x = (u - .5) * W
        s = abs(t - .5) * 2
        return x * (1 + .05 * s), y, H * (1 - s ** .86) + .04 * math.sin(u * TAU * 2) * s * (1 - s) * 4 - .10 * math.sin(u * math.pi) * (1 - s)
    sheet(f, 120, 90, lambda u, t: tuple(c * (.92 + .08 * math.sin(u * 95) * math.sin(t * 80)) * (.86 if .49 < t < .51 else 1) for c in (b if u < .05 or u > .95 or abs(t - .5) > .455 else a)))
    tube([(-W / 2 - .15, 0, H + .02), (W / 2 + .15, 0, H + .02)], .05, mat(**WOOD))
    for sx in (-1, -.35, .35, 1):
        for sy in (-1, 1):
            tube([(sx * W / 2, sy * D / 2, .05), (sx * W / 2 * 1.06, sy * (D / 2 + .45), .0)], .015, CLOTH((.6, .5, .35)))


def furnace(rnd, v):
    b = BRONZE()
    for k in range(3):
        a = TAU * k / 3
        lathe([(.13, 0), (.1, .2), (.16, .5)], b, 16, place(.55 * math.cos(a), .55 * math.sin(a)))
    lathe([(.0, .35), (.5, .42), (.74, .75), (.78, 1.0), (.7, 1.25), (.5, 1.4), (.54, 1.46), (.5, 1.5), (.42, 1.62), (.22, 1.76), (.12, 1.8), (.17, 1.92), (.08, 2.02), (.0, 2.06)], b, 56)
    for k in range(8):
        a = TAU * k / 8
        lathe([(.0, 0), (.075, .0), (.06, .04), (.0, .05)], mat(color=(1, .4, .08), glow=(1.6, .5, .06)), 14, place(.62 * math.cos(a), .62 * math.sin(a), 1.32, a))
    for s in (-1, 1):
        tube([(s * .74, -.16, 1.1), (s * .95, -.12, 1.3), (s * .95, .12, 1.3), (s * .74, .16, 1.1)], .05, b)


def workbench(rnd, v):
    planks(2.0, .85, .85, rnd, w=.21, thick=.08)
    w = mat(**WOOD)
    for sx in (-1, 1):
        for sy in (-1, 1):
            box(.12, .12, .85, w, place(sx * .88, sy * .33), .01)
    i = IRON()
    box(.5, .1, .05, i, place(-.5, .1, .93, .5), .01); tube([(-.3, .2, .96), (.05, .33, .96)], .025, w)
    box(.16, .1, .1, i, place(.3, -.15, .93, .2), .01); tube([(.3, -.15, .98), (.72, -.05, .98)], .022, w)
    lathe([(.09, 0), (.12, .16), (.1, .16), (.0, .05)], mat(color=(.45, .2, .1)), 20, place(.72, .2, .93))


def anvil(rnd, v):
    lathe([(.36, 0), (.33, .5)], mat(tex="chinese_cedar_bark", scale=.8, tint=(.8, .65, .5)), 20)
    cyl(.33, .01, mat(color=(.45, .32, .18)), place(z=.5), 20)
    i = IRON()
    box(.34, .2, .1, i, place(z=.5), .02); box(.2, .14, .12, i, place(z=.6), .02); box(.6, .22, .13, i, place(z=.72), .02)
    tube([(.28, 0, .79), (.42, 0, .8), (.6, 0, .82)], .07, i, [1, .8, .1])


def drying_rack(rnd, v):
    w = mat(**WOOD)
    for s in (-1, 1):
        for y in (-.35, .35):
            tube([(s * .75, y, 0), (s * .75, 0, 1.7)], .035, w)
    for z, y in ((1.7, 0), (1.0, .17), (1.0, -.17)):
        tube([(-.85, y, z), (.85, y, z)], .03, w)
        for i in range(11):
            x = -.72 + i * .145
            c = rnd.choice(((.16, .28, .06), (.34, .32, .09), (.4, .16, .08), (.24, .3, .16)))
            haystack_bunch(x, y, z, c, rnd)


def haystack_bunch(x, y, z, c, rnd):
    P, C = [], []
    for _ in range(26):
        a, L = rnd.uniform(0, TAU), rnd.uniform(.15, .34)
        d = Vector((math.cos(a) * .45, math.sin(a) * .8, -1)).normalized() * L
        s = Vector((-math.sin(a), math.cos(a), 0)) * .02
        p = Vector((x, y, z))
        k = rnd.uniform(.6, 1.4)
        P += [p, p + d * .5 + s, p + d, p + d * .5 - s]; C += [tuple(q * k for q in c)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def boat(rnd, v, L=4.4, W=1.5):
    w = [mat(tex="weathered_planks", scale=.6, tint=t) for t in ((.9, .72, .56), (.72, .56, .44))]
    half = lambda t: W / 2 * math.sin(math.pi * min(1, max(0, .08 + t * .86))) ** .55
    for side in (-1, 1):
        for k in range(5):
            r = 1 - k * .19
            tube([(-L / 2 + L * t, side * half(t) * r, .62 - k * .11 + .35 * abs(2 * t - 1) ** 3) for t in np.linspace(0, 1, 26)], .055, w[k % 2])
    n = 40
    V = [(-L / 2 + L * i / n, s * half(i / n) * .3, .16 + .4 * abs(2 * i / n - 1) ** 3) for i in range(n + 1) for s in (-3, -1, 1, 3)]
    add(V, [(i * 4 + j, i * 4 + 4 + j, i * 4 + 5 + j, i * 4 + 1 + j) for i in range(n) for j in range(3)], w[1], smooth=True)
    for x in (-1.1, 0, 1.1):
        box(.26, half(.5 + x / L) * 2 - .06, .05, w[0], place(x, 0, .46), .01)
    for s in (-1, 1):
        tube([(-.4, s * .3, .55), (1.4, s * .55, .6)], .025, w[0]); box(.42, .13, .025, w[0], place(1.55, s * .57, .59, s * .13), .01)


def dock(rnd, v):
    planks(1.524, 1.524, .42, rnd, w=.25, along="y")
    for sx in (-1, 1):
        for sy in (-1, 1):
            lathe([(.09, 0), (.09, .72), (.0, .73)], mat(tex="chinese_cedar_bark", scale=.8, tint=(.8, .65, .52)), 16, place(sx * .66, sy * .66))


def bed(rnd, v):
    w = mat(**RED)
    box(2.1, 1.35, .42, w, place(), .03)
    c = ((.28, .06, .07), (.08, .17, .2), (.4, .3, .12))[v % 3]
    sheet(lambda u, t: ((u - .5) * 1.55 + .22, (t - .5) * 1.3, .58 + .02 * math.sin(u * 23 + t * 9) + .025 * math.sin(t * 17 + u * 5) - .10 * (abs(t - .5) * 2) ** 8), 60, 50, lambda u, t: (.7, .62, .48) if u < .1 else (.62, .46, .16) if .1 < u < .13 or t < .05 or t > .95 else c)
    box(2.0, 1.25, .12, CLOTH((.62, .56, .45)), place(z=.42), .05)
    lathe([(.0, -.42), (.12, -.4), (.14, 0), (.12, .4), (.0, .42)], CLOTH((.72, .66, .54)), 24, place(-.78, 0, .62, 0, math.pi / 2))
    for s in (-1, 1):
        box(.1, 1.4, .8 if s < 0 else .55, w, place(s * 1.05), .03)


def bench(rnd, v, stone=False):
    m = mat(**(STONE if stone else WOOD))
    box(1.5, .45, .1, m, place(z=.45), .03)
    for s in (-1, 1):
        box(.16, .38, .46, m, place(s * .5), .02)


def drum(rnd, v):
    r = mat(tex="rough_wood", scale=1, tint=(1.5, .3, .22))
    lathe([(.55, .35), (.68, .6), (.7, .8), (.68, 1.0), (.55, 1.23)], r, 48)
    lathe([(.0, 1.25), (.5, 1.25), (.57, 1.2)], mat(color=(.78, .68, .5), rough=.6), 48)
    for i in range(26):
        a = TAU * i / 26
        lathe([(.025, 0), (.02, .02), (.0, .03)], BRONZE(), 8, place(.545 * math.cos(a), .545 * math.sin(a), 1.235))
    for i in range(4):
        a = TAU * (i + .5) / 4
        box(.12, .12, .75, mat(**WOOD), place(.66 * math.cos(a), .66 * math.sin(a), 0, a), .02)


def logs(rnd, v, n=(5, 4, 3), L=2.0, r=.13):
    b = [mat(tex="chinese_cedar_bark", scale=.8, tint=t) for t in ((.85, .7, .55), (1.0, .85, .7), (.7, .6, .5))]
    end = mat(color=(.55, .4, .24))
    for row, k in enumerate(n):
        for i in range(k):
            at = place(-L / 2 + rnd.uniform(-.06, .06), (i - (k - 1) / 2) * r * 2.05, r + row * r * 1.75, 0, 0, math.pi / 2)
            lathe([(r, 0), (r * .96, L)], rnd.choice(b), 14, at); lathe([(.0, -.005), (r * .97, -.004)], end, 14, at); lathe([(r * .94, L + .004), (.0, L + .005)], end, 14, at)


def crystals(rnd, v):
    c = ((.25, .75, .95), (.55, .35, .95), (.3, .9, .55))[v % 3]
    m = mat(tex="marble_01", scale=.5, tint=tuple(q * 1.1 for q in c), rough=.12)
    g = mat(color=c, glow=tuple(q * .55 for q in c), rough=.1)
    for i in range(9):
        a, d, h = i * 2.4, .13 * math.sqrt(i), rnd.uniform(.5, 1.25) * (1.1 - .09 * i)
        lathe([(.11, 0), (.13, h * .7), (.0, h)], rnd.choice((m, g)), 6, place(d * math.cos(a), d * math.sin(a), 0, a, -.5 * d * math.sin(a) * 2, .5 * d * math.cos(a) * 2), smooth=False)
    for i in range(7):
        a = i * .9
        rock_block(.22, .18, .14, mat(**STONE), place(.42 * math.cos(a), .42 * math.sin(a), 0, a), rnd)


def cairn(rnd, v):
    ms = stones(rnd)
    for i in range(7):
        k = .62 - i * .075
        rock_block(k, k * .82, .2, rnd.choice(ms), place(rnd.uniform(-.03, .03), rnd.uniform(-.03, .03), i * .17, rnd.uniform(0, 6)), rnd)


def caltrops(rnd, v):
    i = IRON()
    for k in range(34):
        a, d = k * 2.4, .115 * math.sqrt(k)
        o, spin = Vector((d * math.cos(a), d * math.sin(a), .035)), rnd.uniform(0, TAU)
        for q in ((0, 0, 1), (.94, 0, -.33), (-.47, .82, -.33), (-.47, -.82, -.33)):
            e = Matrix.Rotation(spin, 3, "Z") @ Vector(q)
            tube([o, o + e * .1], .011, i, [1, .1])


def bones(rnd, v):
    b = mat(tex="worn_rock_natural_01", scale=1.5, tint=(1.5, 1.6, 1.6))
    for i in range(9):
        a, x = rnd.uniform(0, TAU), rnd.uniform(-.55, .55)
        p, d = Vector((x, rnd.uniform(-.35, .35), .04)), Vector((math.cos(a), math.sin(a), 0)) * rnd.uniform(.12, .22)
        tube([p - d, p, p + d], .026, b, [1.5, .8, 1.5])
    tube([(-.3, .0, .05), (0, .05, .07), (.35, 0, .05)], .03, b)
    for i in range(6):
        x = -.22 + i * .09
        tube([(x + .02 * t, .05 + .2 * math.cos(t), .02 + .2 * abs(math.sin(t))) for t in np.linspace(0, math.pi, 10)], .012, b)
    lathe([(.0, 0), (.09, .02), (.12, .09), (.09, .18), (.0, .21)], b, 20, place(.5, .1))


def flags(rnd, v):
    w = mat(**WOOD)
    cols = ((.55, .07, .05), (.62, .42, .08), (.08, .2, .36), (.75, .7, .6), (.1, .3, .14))
    if v == 0:  # a line of prayer flags between two poles
        for s in (-1, 1):
            tube([(s * 1.3, 0, 0), (s * 1.3, 0, 2.0)], .035, w)
        tube([(x, 0, 1.95 - .35 * (1 - (x / 1.3) ** 2)) for x in np.linspace(-1.3, 1.3, 20)], .01, w)
        for i in range(11):
            x0, c = -1.2 + i * .22, cols[i % 5]
            z0 = 1.95 - .35 * (1 - (x0 / 1.3) ** 2)
            sheet(lambda u, t: (x0 + u * .18, .30 * t + .03 * math.sin(u * 5 + i), z0 - .16 * t), 6, 8, lambda u, t: c)
    else:  # small array flags stuck in the ground
        for i in range(5):
            a = TAU * i / 5
            x, y, c = .5 * math.cos(a), .5 * math.sin(a), cols[(i + v) % 5]
            tube([(x, y, 0), (x, y, 1.0)], .02, w)
            sheet(lambda u, t: (x + u * .42 * (1 - t * .55), y + .06 * math.sin(u * 6 + i) + t * .16, .96 - t * .3 - u * .1), 14, 8, lambda u, t: (.75, .55, .15) if t > .85 or u > .93 else c)


def mushrooms(rnd, v):
    cap = ((.42, .16, .06), (.6, .5, .36), (.5, .07, .04))[v % 3]
    for i in range(12):
        a, d, k = i * 2.4, .1 * math.sqrt(i) * rnd.uniform(.8, 1.3), rnd.uniform(.05, .13)
        h = rnd.uniform(.08, .2)
        at = place(d * math.cos(a), d * math.sin(a), 0, a, rnd.uniform(-.3, .3), rnd.uniform(-.3, .3))
        lathe([(k * .25, 0), (k * .2, h)], mat(color=(.72, .66, .52)), 12, at)
        lathe([(k, h - .01), (k * .96, h + k * .2), (k * .6, h + k * .5), (.0, h + k * .62)], mat(tex="rough_wood", scale=4, tint=tuple(c * 3.2 for c in cap), rough=.4), 24, at)


def cactus(rnd, v):
    m = mat(attr=True, rough=.6)
    for i in range(3 + v):
        a, d, r = i * 2.4, .3 * math.sqrt(i), rnd.uniform(.2, .34)
        V, C, F, N, K = [], [], [], 96, 18
        for j in range(K):
            t = j / (K - 1)
            for q in range(N):
                b = TAU * q / N
                rib = .86 + .14 * abs(math.cos(b * 8))
                rr = r * math.cos((t - .35) / .65 * math.pi / 2 if t > .35 else 0) * rib
                V.append((rr * math.cos(b), rr * math.sin(b), t * r * 1.8)); C.append(tuple(c * (.55 + .7 * (rib - .86) / .14) for c in (.13, .24, .09)))
        for j in range(K - 1):
            for q in range(N):
                F.append((j * N + q, j * N + (q + 1) % N, (j + 1) * N + (q + 1) % N, (j + 1) * N + q))
        add(V, F, m, np.array(C), smooth=True, at=place(d * math.cos(a), d * math.sin(a), -.05))
        for q in range(4):
            b = rnd.uniform(0, TAU)
            lathe([(.0, 0), (.05, .04), (.0, .07)], CLOTH((.75, .2, .28)), 8, place(d * math.cos(a) + .05 * math.cos(b), d * math.sin(a) + .05 * math.sin(b), r * 1.72))


def reeds(rnd, v, n=130, h=1.3, tone=(.20, .26, .07), head=False, r=.42, w=.022):
    P, C = [], []
    for i in range(n):
        a, d = i * 2.4, r * math.sqrt(i / n)
        p, la, L = Vector((d * math.cos(a), d * math.sin(a), 0)), a + rnd.uniform(-1, 1), h * rnd.uniform(.6, 1.1)
        out, k = rnd.uniform(.25, .7) * L, rnd.uniform(.6, 1.35)
        q = Vector((math.cos(la), math.sin(la), 0))
        s = Vector((-q.y, q.x, 0)) * w
        pts = [p + q * out * t ** 2 + Vector((0, 0, L * t * (1 - .35 * t))) for t in (0, .35, .7, 1)]
        for u, z, m in zip(pts, pts[1:], (1, .8, .35)):
            P += [u - s * m, u + s * m, z + s * m * .7, z - s * m * .7]; C += [tuple(c * k for c in tone)] * 4
        if head and i % 6 == 0:
            tube([p + Vector((0, 0, L * .7)), p + q * .1 + Vector((0, 0, L * 1.05))], .035, mat(color=(.16, .08, .035)))
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def litter(rnd, v, colors=((.5, .16, .03), (.62, .32, .05), (.36, .10, .03), (.55, .42, .1)), n=170, r=.75, size=.075):
    P, C = [], []
    for i in range(n):
        a, d = i * 2.4, r * math.sqrt(i / n) * rnd.uniform(.8, 1.2)
        p, b, L = Vector((d * math.cos(a), d * math.sin(a), rnd.uniform(.01, .05))), rnd.uniform(0, TAU), size * rnd.uniform(.6, 1.2)
        f, s, c = Vector((math.cos(b), math.sin(b), rnd.uniform(-.3, .3))) * L, Vector((-math.sin(b), math.cos(b), rnd.uniform(-.4, .4))) * L * .42, rnd.choice(colors)
        P += [p - f, p + s, p + f, p - s]; C += [tuple(q * rnd.uniform(.7, 1.2) for q in c)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def broken_arms(rnd, v):
    w, i = mat(**WOOD), IRON()
    for k in range(9 if v == 0 else 14):
        a, x, y = rnd.uniform(0, TAU), rnd.uniform(-.7, .7), rnd.uniform(-.5, .5)
        if v == 1:  # arrows standing in the ground
            t = (x + rnd.uniform(-.2, .2), y + rnd.uniform(-.1, .3), rnd.uniform(.5, .75))
            tube([(x, y, 0), t], .012, w)
            for e in (-1, 1):
                sheet(lambda u, q: (x + (t[0] - x) * (.75 + .25 * u) + e * q * .035, y + (t[1] - y) * (.75 + .25 * u) + q * .02, t[2] * (.75 + .25 * u)), 3, 3, lambda u, q: (.7, .68, .6))
        else:
            L = rnd.uniform(.35, .8)
            d = Vector((math.cos(a), math.sin(a), 0))
            p = Vector((x, y, .03 + k * .008))
            if k % 3:
                tube([p, p + d * L * .3], .02, w); tube([p + d * L * .3, p + d * L * .9, p + d * L], .034, i, [1, 1, .1])
                s = Vector((-d.y, d.x, 0)) * .09
                tube([p + d * L * .3 - s, p + d * L * .3 + s], .018, BRONZE())
            else:
                lathe([(.0, .06), (.08, .05), (.26, .0), (.27, .02), (.1, .09), (.0, .1)], mat(color=rnd.choice(((.3, .06, .04), (.1, .14, .2))), rough=.5), 28, place(*p))


def great_sword(rnd, v):
    i = mat(tex="worn_rock_natural_01", scale=1.2, tint=(.7, .85, .95), rough=.25, metal=.6)
    box(.3, .05, 1.5, i, place(0, 0, -.1, .3, .42, .1), .02); box(.6, .1, .1, BRONZE(), place(-.08, -.6, 1.3, .3, .42, .1), .02)
    tube([(-.09, -.62, 1.38), (-.14, -.8, 1.75)], .045, mat(**RED))
    ms = stones(rnd)
    for k in range(12):
        a = k * 2.4
        rock_block(.2, .16, .12, rnd.choice(ms), place(.12 * math.sqrt(k) * math.cos(a), .12 * math.sqrt(k) * math.sin(a), 0, a, .3), rnd)


def nest(rnd, v):
    m = [mat(tex="chinese_cedar_bark", scale=1, tint=t) for t in ((1.0, .8, .6), (.75, .62, .5))]
    for i in range(110):
        a, d = rnd.uniform(0, TAU), rnd.uniform(.5, .85)
        b, L = a + math.pi / 2 + rnd.gauss(0, .5), rnd.uniform(.2, .5)
        p, q = Vector((d * math.cos(a), d * math.sin(a), rnd.uniform(.05, .3))), Vector((math.cos(b), math.sin(b), rnd.uniform(-.2, .2))) * L
        tube([p - q, p + q], .016, rnd.choice(m))
    lathe([(.0, .05), (.6, .06)], mat(color=(.2, .13, .06)), 30)
    for i in range(3):
        a = i * 2.1
        lathe([(.0, 0), (.1, .06), (.12, .14), (.07, .26), (.0, .3)], mat(color=(.7, .72, .66), rough=.35), 24, place(.17 * math.cos(a), .17 * math.sin(a), .08, a, .7))


def puddle(rnd, v, tone=(.055, .07, .065), rough=.04):
    ang = np.linspace(0, TAU, 73)[:-1]
    r = .62 + .1 * np.sin(ang * 2 + v) + .08 * np.sin(ang * 3 + v * 2.1) + .04 * np.sin(ang * 7 + v)
    V, C, F = [(0, 0, .01)], [tone], []
    for k, c in ((.75, 1), (.93, 1.5), (1.0, 2.2)):
        V += [(k * q * math.cos(a), k * q * .75 * math.sin(a), .01) for a, q in zip(ang, r)]; C += [tuple(t * c for t in tone)] * 72
    F = [(0, 1 + i, 1 + (i + 1) % 72) for i in range(72)] + [(1 + j * 72 + i, 1 + j * 72 + 72 + i, 1 + j * 72 + 72 + (i + 1) % 72, 1 + j * 72 + (i + 1) % 72) for j in (0, 1) for i in range(72)]
    add(V, F, mat(attr=True, rough=rough), np.array(C), smooth=True)


def spring(rnd, v):
    puddle(rnd, 1, (.05, .24, .26))
    ms = stones(rnd)
    for i in range(15):
        a = TAU * i / 15
        rock_block(.26, .2, .18, rnd.choice(ms), place(.74 * math.cos(a), .58 * math.sin(a), 0, a), rnd)


def bonsai(rnd, v):
    box(.62, .42, .16, mat(color=((.12, .22, .3), (.4, .14, .07))[v % 2], rough=.3), place(), .04)
    box(.54, .34, .02, mat(color=(.07, .09, .03)), place(z=.155), 0)
    t = [(-.1, 0, .16), (.0, .04, .3), (-.06, 0, .45), (.08, -.04, .6)]
    tube(t, .035, mat(tex="chinese_cedar_bark", scale=2, tint=(.9, .75, .6)), [1.3, 1, .8, .5])
    for x, y, z, r in ((.1, -.05, .62, .2), (-.18, .06, .47, .16), (.2, .1, .42, .13)):
        P, C = [], []
        for i in range(500):
            a, d = rnd.uniform(0, TAU), r * math.sqrt(rnd.random())
            p, b, k = Vector((x + d * math.cos(a), y + d * math.sin(a), z + math.sqrt(max(0, r * r - d * d)) * .45)), rnd.uniform(0, TAU), rnd.uniform(.5, 1.4)
            f, s = Vector((math.cos(b), math.sin(b), rnd.uniform(-.3, .6))) * .03, Vector((-math.sin(b), math.cos(b), 0)) * .011
            P += [p - f, p + s, p + f, p - s]; C += [(.07 * k, .16 * k, .035 * k)] * 4
        add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def bare_tree(rnd, v, spread=1.0):
    """A leafless tree grown branch by branch."""
    m = mat(tex="chinese_cedar_bark", scale=.7, tint=(.95, .9, .86))
    def grow(p, d, L, r, n):
        pts, rs = [p], [1.0]
        for i in range(4):
            d = (d + Vector((rnd.gauss(0, .16), rnd.gauss(0, .16), rnd.gauss(.02, .1)))).normalized()
            pts.append(pts[-1] + d * L / 4); rs.append(1 - .11 * (i + 1))
        tube(pts, r, m, rs)
        if n:
            for k in range(3 if n > 2 else 2 + (rnd.random() < .5)):
                a, up = rnd.uniform(0, TAU), rnd.uniform(.45, 1.0)
                q = (d + Vector((math.cos(a), math.sin(a), rnd.uniform(-.15, .35))) * up * spread).normalized()
                grow(pts[-1 - (k == 2)], q, L * rnd.uniform(.62, .82), r * .56, n - 1)
    grow(Vector((0, 0, 0)), Vector((rnd.uniform(-.1, .1), rnd.uniform(-.1, .1), 1)), 1.9, .2, 6)


def willow(rnd, v):
    """Long hanging strands around a short crown."""
    m = mat(tex="chinese_cedar_bark", scale=.7, tint=(.8, .72, .6))
    tube([(0, 0, 0), (.1, .05, 1.5), (0, .1, 3.2)], .24, m, [1.3, 1, .7])
    P, C = [], []
    for i in range(300):
        a, d0 = i * 2.4, 2.3 * math.sqrt((i + 1) / 300)
        top = Vector((d0 * .72 * math.cos(a), d0 * .72 * math.sin(a), 5.6 - .32 * d0 * d0 * .6 + rnd.uniform(-.2, .2)))
        L, k0, out = rnd.uniform(1.2, 3.2) * (.45 + .3 * d0), rnd.uniform(.65, 1.35), rnd.uniform(.35, 1.0)
        for j in range(int(L * 15)):
            t = j / (L * 15)
            p = top + Vector((math.cos(a) * out * t ** .6 * 1.1, math.sin(a) * out * t ** .6 * 1.1, -L * t))
            b = a + rnd.gauss(0, 1.1)
            f, s = Vector((math.cos(b) * .6, math.sin(b) * .6, -.7)) * .13, Vector((-math.sin(b), math.cos(b), 0)) * .024
            P += [p, p + f * .5 + s, p + f, p + f * .5 - s]; k = k0 * rnd.uniform(.8, 1.2); C += [(.21 * k, .29 * k, .06 * k)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True, rough=.55), np.array(C))
    for i in range(14):
        a = i * 2.4
        tube([(0, .1, 3.0), (.6 * math.cos(a), .6 * math.sin(a), 4.4), (1.5 * math.cos(a), 1.5 * math.sin(a), 5.0)], .06, m, [1, .7, .3])


def pots(rnd, v):
    for i in range(3 + v):
        a, d, k = i * 2.4, .24 * math.sqrt(i), rnd.uniform(.75, 1.15)
        c = rnd.choice(((.36, .16, .08), (.10, .2, .24), (.5, .4, .26), (.18, .1, .07)))
        lathe([(.0, 0), (.13 * k, .0), (.23 * k, .2 * k), (.22 * k, .36 * k), (.12 * k, .46 * k), (.15 * k, .5 * k), (.12 * k, .5 * k), (.09 * k, .42 * k), (.0, .2)], mat(tex="worn_rock_natural_01", scale=2, tint=tuple(q * 2.2 for q in c), rough=.35), 32, place(d * math.cos(a), d * math.sin(a)))


def planter(rnd, v):
    box(1.4, .5, .4, mat(**STONE), place(), .03)
    reeds(rnd, v, 90, .5, (.12, .22, .06), r=.22)
    for i in range(26):
        lathe([(.0, 0), (.06, .02), (.03, .05), (.0, .04)], CLOTH(((.75, .12, .14), (.8, .5, .08), (.7, .6, .7))[(i + v) % 3]), 9, place(rnd.uniform(-.62, .62), rnd.uniform(-.17, .17), rnd.uniform(.55, .75)))


def gate_pillar(rnd, v):
    s, r = mat(**STONE), mat(**RED)
    box(1.2, 1.2, .5, s, place(), .05)
    lathe([(.42, .5), (.42, 3.4)], r, 40)
    tiled_roof(1.9, 1.9, .55, 3.4, (.075, .11, .115), 4, ridge=.1, lift=.25)


def plinth(rnd, v):
    s = mat(**STONE)
    box(1.35, 1.35, .3, s, place(), .04, .01, rnd); box(1.1, 1.1, .5, s, place(z=.3), .04, .01, rnd)


def guardian(rnd, v):
    """A squat stone lion on its block."""
    s = mat(**STONE)
    plinth(rnd, v)
    ball = lambda x, y, z, r, k=(1, 1, 1): lathe([(r * math.sin(t), -r * math.cos(t)) for t in np.linspace(0.02, math.pi - .02, 16)], s, 28, place(x, y, z) @ Matrix.Diagonal((*k, 1)))
    ball(-.12, 0, 1.15, .38, (1.15, .85, 1)); ball(.18, 0, 1.55, .3)
    for i in range(22):
        a, b = i * 2.4, .2 + .75 * (i % 11) / 11
        ball(.12 - .06 * math.cos(a) + .26 * math.cos(a) * b, .3 * math.sin(a) * b, 1.62 + .18 * (1 - b), .085)
    ball(.42, 0, 1.48, .16); ball(.5, .06, 1.55, .04); ball(.5, -.06, 1.55, .04)
    for y in (-.2, .2):
        ball(.36, y, .92, .13, (1.3, 1, 1)); tube([(.3, y, .9), (.2, y, 1.4)], .1, s); ball(-.4, y * 1.3, .98, .2)
    tube([(-.5, 0, 1.0), (-.68, 0, 1.35), (-.5, 0, 1.6)], .07, s, [1, 1.2, .5])


def flags1(rnd, v): flags(rnd, v + 1)
def arrows(rnd, v): broken_arms(rnd, 1)


def briar(rnd, v, n=11, r=.62, tone=(.12, .085, .05), leaf=(.10, .15, .035), thorns=True):
    """Arching canes with thorns or leaves, for ground a power has overgrown."""
    m, P, F, C = mat(color=tone, rough=.8), [], [], []
    for i in range(n):
        a, b, L = i * 2.4, rnd.uniform(0, TAU), rnd.uniform(.5, 1.05)
        p = Vector((r * .55 * math.sqrt(i / n) * math.cos(a), r * .55 * math.sqrt(i / n) * math.sin(a), 0))
        d, side, up = Vector((math.cos(b), math.sin(b), 0)), Vector((-math.sin(b), math.cos(b), 0)), rnd.uniform(.22, .5) if thorns else rnd.uniform(.03, .10)
        bend = rnd.uniform(-.35, .35)
        pts = [p + d * L * t + side * bend * t * t + Vector((0, 0, .02 + up * math.sin(math.pi * min(t * 1.05, 1)))) for t in np.linspace(0, 1, 9)]
        tube(pts, .021 if thorns else .012, m, list(np.linspace(1, .3, 9)))
        for k in range(1, 8):
            for q in range(3 if thorns else 2):
                w, at = rnd.uniform(0, TAU), pts[k].lerp(pts[k + 1], rnd.random()) if k < 8 else pts[k]
                o = (side * math.cos(w) + Vector((0, 0, 1)) * abs(math.sin(w)) + d * .3).normalized()
                if thorns and q < 2:
                    j, e, c = len(P), d * .013, (.30, .22, .13)
                    P += [at - e, at + e, at + o * .085]; F.append((j, j + 1, j + 2)); C += [c] * 3
                if q == 2 or not thorns:
                    j, e, z, c = len(P), o * rnd.uniform(.07, .12), d.cross(o).normalized() * .038, tuple(x * rnd.uniform(.6, 1.5) for x in leaf)
                    P += [at, at + e * .5 + z, at + e, at + e * .5 - z]; F.append((j, j + 1, j + 2, j + 3)); C += [c] * 4
    add(P, F, mat(attr=True), np.array(C))


def creeper(rnd, v): briar(rnd, v, 13, .75, (.10, .13, .05), (.12, .26, .045), False)


def shoots(rnd, v):
    for i in range(6):
        a, d, h = i * 2.4, .36 * math.sqrt(i / 6), rnd.uniform(.35, .95)
        p, lean = Vector((d * math.cos(a), d * math.sin(a), 0)), Vector((rnd.uniform(-.12, .12), rnd.uniform(-.12, .12), 1)) * h
        tube([p + lean * t for t in (0, .3, .6, 1)], .06, mat(color=(.20, .22, .07) if i % 2 else (.26, .20, .09), rough=.6), [1, .92, .6, .06])
    reeds(rnd, v, 26, .6, (.15, .26, .05), r=.45, w=.03)


def blades(rnd, v):
    steel, grip = mat(color=(.62, .68, .76), rough=.25, metal=.9), mat(color=(.13, .05, .03))
    for i in range(3):
        p, q = Vector((rnd.uniform(-.35, .35), rnd.uniform(-.35, .35), 0)), Vector((rnd.uniform(-.5, .5), rnd.uniform(-.5, .5), 1)).normalized()
        s = Vector((-q.y, q.x, .001)).normalized() * .045
        add([p - s, p + s, p + s + q * .8, p - s + q * .8, p + q * .4 + s.cross(q) * .3], [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)], steel)
        tube([p + q * .8 - s * 2.6, p + q * .8 + s * 2.6], .025, mat(color=(.5, .36, .1), rough=.4, metal=.7))
        tube([p + q * .82, p + q * 1.05], .022, grip)
