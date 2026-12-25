"""Models of what people, beasts and weather leave behind: tracks, spills, goods under canvas, things put down for the
night. Same rules as models.py: metres, standing on z = 0."""
from models_trades import *


def stain(c, a):
    """A see-through dark or light on whatever ground lies below."""
    m = mat(color=c, rough=.95, shine=.1).copy(); m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = a
    return m


def strewn(rnd, n, r, L, w, colors, z=.05, long=1.0):
    """Many thin blades in a loose round patch, all in one mesh."""
    P, C = [], []
    for i in range(n):
        a, d, b = rnd.uniform(0, TAU), r * math.sqrt(rnd.random()) * rnd.uniform(.75, 1.15), rnd.uniform(0, TAU); p = Vector((d * long * cos(a), d * sin(a), rnd.uniform(.005, z))); f = Vector((cos(b), sin(b), rnd.uniform(-.08, .1))) * L * rnd.uniform(.5, 1.1); s = Vector((-sin(b), cos(b), 0)) * w
        P += [p - s, p + s, p + f + s * .5, p + f - s * .5]; k = rnd.uniform(.7, 1.25); C += [tuple(q * k for q in rnd.choice(colors))] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def leafage(rnd, n, sx, sy, z, size, colors):
    """A roof of broad leaves, each with a lighter middle."""
    P, C, F = [], [], []
    for i in range(n):
        p, b, L = Vector((rnd.uniform(-sx, sx) / 2, rnd.uniform(-sy, sy) / 2, z + rnd.uniform(-.12, .12))), rnd.uniform(0, TAU), size * rnd.uniform(.6, 1.2); f, s, up = Vector((cos(b), sin(b), rnd.uniform(-.5, .1))) * L, Vector((-sin(b), cos(b), rnd.uniform(-.2, .2))) * L * .6, Vector((0, 0, L * .12)); c, k, q = rnd.choice(colors), rnd.uniform(.65, 1.25), len(P)
        P += [p, p + f * .3 + s, p + f * .75 + s * .7, p + f, p + f * .75 - s * .7, p + f * .3 - s, p + f * .5 + up]; C += [tuple(e * k for e in c)] * 6 + [tuple(e * k * 1.5 for e in c)]; F += [(q + j, q + (j + 1) % 6, q + 6) for j in range(6)]
    add(P, F, mat(attr=True), np.array(C), smooth=True)


def ribbon(points, w, m, z=.012):
    """A flat band along points [(x, y, width factor)]."""
    P = []
    for i, (x, y, k) in enumerate(points):
        a, b = points[max(0, i - 1)], points[min(len(points) - 1, i + 1)]; d = Vector((b[0] - a[0], b[1] - a[1], 0)).normalized(); s = Vector((-d.y, d.x, 0)) * w * k; p = Vector((x, y, z)); P += [p - s, p + s]
    return add(P, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(points) - 1)], m)


# --- gates, gardens, shrines

def boulder(rx, ry, rz, m, at=None):
    """A stone the water has rounded, lying half in the ground."""
    o = lathe([(sin(pi * i / 44), -cos(pi * i / 44)) for i in range(45)], m, 72, (at or place()) @ Matrix.Diagonal((rx, ry, rz, 1))); t = bpy.data.textures.new("n", "CLOUDS"); t.noise_scale = .55; d = o.modifiers.new("d", "DISPLACE"); d.texture, d.strength, d.texture_coords = t, .22, "GLOBAL"
    return o


def guardian_lion(rnd, v):
    """A stone lion lying on its plinth with raised head; it looks towards -y, a ball or a cub between its paws."""
    s, d = marble((1.25, 1.05)[v]), stone((.62, .55)[v], .15); box(.98, 1.62, .3, d, place(), .04); box(.84, 1.48, .1, stone((.8, .7)[v], .1), place(z=.3), .03); z = .4
    def lump(x, y, h, rx, ry, rz, m=s, a=0): ball(1, m, place(x, y, z + h, a) @ Matrix.Diagonal((rx, ry, rz, 1)))
    lump(0, .18, .2, .23, .46, .2); lump(0, .46, .2, .25, .2, .2)
    for x in (-1, 1):
        lump(x * .24, .4, .14, .12, .22, .16, a=x * .25); lump(x * .28, .2, .05, .07, .17, .06); lump(x * .2, -.48, .07, .075, .24, .08); lump(x * .2, -.68, .06, .095, .09, .07)
        [lump(x * .2 + (j - 1) * .05, -.75, .05, .026, .04, .04) for j in range(3)]; lump(x * .13, -.33, .6, .055, .05, .06); lump(x * .07, -.52, .5, .035, .03, .03, d)
    lathe([(.0, .1), (.33, .16), (.36, .28), (.3, .42), (.0, .5)], s, 60, place(0, -.2, z), flute=.1)
    for r, h, n in ((.33, .3, 17), (.24, .42, 13)):
        for x, y, a in ring(n, r, .1 * n): lathe([(.0, 0), (.055, .0), (.06, .03), (.04, .05), (.03, .035), (.0, .06)], s, 16, place(x, y * .95 - .2, z + h, a, 0, .35))
    lump(0, -.36, .46, .17, .17, .15); lump(0, -.52, .42, .1, .09, .08); lump(0, -.6, .45, .045, .035, .035, d); tube([(-.07, -.575, z + .4), (0, -.605, z + .38), (.07, -.575, z + .4)], .012, d)
    tube([(.1, .62, z + .1), (.3, .66, z + .08), (.38, .5, z + .1), (.33, .32, z + .16)], .045, s, [1, 1, .9, .7]); [lump(.32 + .05 * cos(a), .27 + .06 * sin(a), .2, .05, .055, .05) for x, y, a in ring(5, 1)]
    tube([(0, .6 - .09 * i, z + .4 - .012 * (i - 4) ** 2 * .3) for i in range(8)], .02, d)
    if v: lump(0, -.68, .08, .07, .1, .08); lump(0, -.79, .12, .05, .05, .05)
    else: ball(.1, d, place(0, -.72, z + .08)); [tube([(.105 * cos(t) * cos(a), -.72 + .105 * cos(t) * sin(a), z + .08 + .105 * sin(t)) for t in np.linspace(.1, 3, 14)], .008, s) for a in (0, 1.05, 2.1)]


def straw_sandals(rnd, v, n=5):
    """Pairs of sandals and cloth shoes left at a door."""
    for i in range(n):
        x, y, a, cloth = (i - (n - 1) / 2) * .34, rnd.uniform(-.06, .06), rnd.gauss(0, .16), (i + v) % 3 == 0; c = ((.62, .46, .2), (.5, .36, .15), (.7, .54, .27))[i % 3]
        for side in (-1, 1):
            at = place(x + side * .07, y + rnd.uniform(-.03, .03), 0, a + side * rnd.uniform(-.02, .12)); m = CLOTH(((.05, .06, .09), (.2, .05, .05), (.12, .13, .11))[(i + v) % 3]) if cloth else None
            o = sheet(lambda u, w: ((w - .5) * .1 * (1 - .35 * abs(u - .62)) * math.sqrt(max(.02, 1 - (2 * u - 1) ** 6)), (u - .5) * .27, .022), 40, 9, lambda u, w: tuple(q * (.72 + .28 * (int(u * 22) % 2)) for q in c)); o.matrix_world = at
            if cloth: lathe([(.055, .02), (.06, .05), (.045, .07), (.036, .072), (.034, .03)], m, 22, at @ place(0, -.04) @ Matrix.Diagonal((.85, 1.9, 1, 1)))
            else: tube([tuple(at @ Vector(p)) for p in ((-.042, .0, .03), (-.015, .06, .05), (0, .09, .03), (.015, .06, .05), (.042, .0, .03))], .008, CLOTH(((.45, .06, .05), (.1, .1, .12), (.12, .2, .28))[(i + v) % 3]))


def sacred_rock(rnd, v):
    """A rock with a thick straw rope round it and white folded papers."""
    rx, ry = ((.74, .62), (.6, .7))[v]; ms = stones(rnd); boulder(rx + .05, ry + .05, 1.25, ms[v], place(z=.35))
    for k in (0, pi): tube([((rx + .035 * cos(t * 16 + k)) * cos(t), (ry + .035 * cos(t * 16 + k)) * sin(t), .74 + .035 * sin(t * 16 + k)) for t in np.linspace(0, TAU, 220)], .05, mat(tex="rough_wood", scale=3, tint=(1.7, 1.35, .8)))
    for x, y, a in ring(7, 1, .3):
        at = place(x * (rx + .05), y * (ry + .05), .7, a - pi / 2, -.75)
        for i in range(4): box(.12, .15, .008, paint((.9, .9, .86), .8), at @ place(.05 * (-1) ** i, .08 + i * .13, .01 * i, .5 * (-1) ** i), 0)
        for q in range(5): tube([tuple(at @ Vector((-.16 + .02 * q, .0, 0))), tuple(at @ Vector((-.17 + .025 * q, .26, -.03)))], .008, rope())
    for x, y, i in heap(9, .13): rock_block(.2, .16, .12, ms[i % 4], place(x * .9 + (rx + .3) * (-1) ** i, y - ry * .8, 0, i), rnd)


def stone_basin(rnd, v):
    """A hollowed stone that a bamboo spout fills, with a ladle across it."""
    ms = stones(rnd); s = stone((1.05, .85)[v], .5)
    lathe([(.42, 0), (.47, .2), (.45, .42), (.40, .46), (.29, .46), (.26, .38), (.26, .3)], s, 30 if v else 8, place(0, 0, 0, .3), smooth=bool(v), flute=.04 if v else 0); cyl(.285, .02, mat(color=(.03, .085, .085), rough=.03), place(z=.38))
    [lathe([(r, .402), (r + .006, .405), (r + .012, .402)], mat(color=(.3, .42, .42), rough=.1), 40, place(.02, .12)) for r in (.03, .07, .12)]
    c = mat(tex="bamboo_wall", scale=1.5, tint=(.75, .95, .4)); post(.12, .95, .8, .055, c); tube([(.12, 1.02, .74), (.03, .2, .58)], .042, c); tube([(.031, .21, .582), (.028, .185, .578)], .034, hole()); tube([(.03, .18, .57), (.022, .14, .4)], .016, mat(color=(.6, .72, .74), rough=.05)); [lathe([(.043, 0), (.05, .012), (.043, .024)], c, 20, place(.12 - .09 * t, 1.02 - .82 * t, .74 - .16 * t, 0, 1.4)) for t in (.3, .65)]
    tube([(-.52, -.1, .5), (.1, -.06, .49)], .013, wood(1.3)); lathe([(.05, 0), (.06, .07), (.052, .07), (.045, .02)], cane(), 20, place(.15, -.055, .46))
    for x, y, a in ring(11, .68, .2): rock_block(rnd.uniform(.2, .34), rnd.uniform(.16, .26), rnd.uniform(.1, .2), rnd.choice(ms), place(x * rnd.uniform(.9, 1.1), y * rnd.uniform(.9, 1.1), 0, a), rnd)
    for x, y, i in heap(60, .06): ball(rnd.uniform(.025, .045), stone(rnd.uniform(.7, 1.3), 0), place(x * 1.15, y * 1.15), .6)


def stepping_stones(rnd, v, n=6):
    """Flat stones a pace apart, in a gentle bend."""
    ms = stones(rnd)
    for i in range(n):
        t = i / (n - 1) - .5; k = rnd.uniform(.85, 1.15); a = rnd.uniform(0, TAU); q = [(.32 * k * (1 + .13 * sin(j * 1.7 + a) + .08 * sin(j * 2.9 + v)) * cos(TAU * j / 11), .27 * k * (1 + .12 * cos(j * 1.3 + a)) * sin(TAU * j / 11)) for j in range(11)]
        o = add([(x, y, z) for z in (0, .12) for x, y in q], [tuple(range(11))[::-1], tuple(range(11, 22))] + [(j, (j + 1) % 11, 11 + (j + 1) % 11, 11 + j) for j in range(11)], rnd.choice(ms), at=place((.3, -.35, .12)[v] * cos(t * 4) + rnd.uniform(-.06, .06), t * n * .74, 0, a)); m = o.modifiers.new("b", "BEVEL"); m.width, m.segments = .045, 4


def gourd_trellis(rnd, v, fruit="gourd"):
    """A frame of canes at the height of a raised hand, grown over with vines."""
    sx, sy, z = 2.8, 2.0, 2.0; c = cane()
    for x in (-1, 0, 1):
        for y in (-1, 1): post(x * sx * .47, y * sy * .46, z + .05, .04, c)
    for i in range(9): x = (i / 8 - .5) * sx; tube([(x, -sy / 2 - .1, z), (x + rnd.uniform(-.04, .04), sy / 2 + .1, z)], .022, c)
    for i in range(7): y = (i / 6 - .5) * sy; tube([(-sx / 2 - .1, y, z + .04), (sx / 2 + .1, y + rnd.uniform(-.04, .04), z + .04)], .02, c)
    leafage(rnd, 640, sx, sy, z + .12, .17 if fruit == "gourd" else .13, ((.06, .135, .025), (.08, .17, .035), (.045, .105, .02), (.15, .18, .035)))
    for i in range(11):
        x, y, a = rnd.uniform(-.44, .44) * sx, rnd.uniform(-.42, .42) * sy, rnd.uniform(0, TAU)
        if fruit == "gourd": m = paint(((.36, .42, .14), (.5, .38, .13), (.26, .36, .1))[i % 3], .35); lathe([(.0, 0), (.09, .03), (.11, .1), (.05, .19), (.065, .26), (.03, .31), (.012, .36), (.0, .36)], m, 24, place(x, y, z + .3, a, 1.45))
        else: [ball(.034, paint((.13, .035, .16), .3), place(x + p * .6, y + q * .8, z + .27 - .02 * j)) for p, q, j in heap(16, .04)]
    if fruit == "gourd": [ball(.045, paint((.92, .88, .62), .7), place(rnd.uniform(-.48, .48) * sx, rnd.uniform(-.45, .45) * sy, z + .3), .4) for i in range(14)]


# --- work and goods

def plank_stack(rnd, v):
    """Sawn boards in layers with laths between them, so that they dry."""
    L, W = 2.7, 1.0; n = (5, 3)[v]
    for j in range(n):
        [box(.07, W + .06, .035, dark(), place((q - 1) * L * .4, 0, j * .1), .004) for q in range(3)]
        for i in range(5):
            if j == n - 1 and i in (4,) and not v: continue
            box(L + rnd.uniform(-.16, .1), W / 5 - .02, .06, mat(tex="weathered_planks", scale=.6, tint=tuple(q * rnd.uniform(.9, 1.15) for q in (2.5, 1.95, 1.3))), place(rnd.uniform(-.05, .05), (i - 2) * W / 5, j * .1 + .037, rnd.uniform(-.008, .008)), .006)
    if v: [box(1.9, .17, .05, mat(tex="weathered_planks", scale=.6, tint=(2.5, 1.95, 1.3)), place(.1, -.68 - .05 * i, .02 + .05 * i, .08 - .12 * i), .006) for i in range(2)]
    [ribbon([(x, y, 1) for y in np.linspace(-W / 2 - .02, W / 2 + .02, 8)], .022, rope(), n * .1 + .006) for x in (-.8, .85)]


def sawhorse(rnd, v):
    """A beam on two trestles, half sawn through, in its shavings."""
    strewn(rnd, 420, .75, .09, .014, ((.72, .55, .32), (.62, .45, .24), (.8, .64, .4)), .03, 1.3)
    for x in (-.6, .6): box(.1, .8, .09, wood(.9), place(x, 0, .62), .01); [tube([(x + e * .03, q * .3, .64), (x + e * .16, q * .42, 0)], .035, dark()) for q in (-1, 1) for e in (-1, 1)]
    w = mat(tex="weathered_planks", scale=.6, tint=(2.5, 1.95, 1.3))
    if v: [box(2.1, .2, .05, w, place(.05, (i - 1) * .22, .71, .02 * i), .006) for i in range(3)]; box(.34, .09, .09, wood(.8), place(.2, .1, .76, .5), .02); box(.05, .1, .05, IRON(), place(.24, .12, .84, .5), .01)
    else: box(2.3, .24, .22, w, place(.05, 0, .71), .012)
    at = place(.28, -.12, .95, 1.75) if not v else place(-.4, -.05, .78, .35); o = add([(-.42, -.02, 0), (.42, -.02, 0), (.42, .06, 0), (-.42, .11, 0)], [(0, 1, 2, 3)], paint((.34, .36, .38), .4, .6), at=at); [tube([tuple(at @ Vector((e * .43, -.05, 0))), tuple(at @ Vector((e * .45, .26, 0)))], .018, wood(1.2)) for e in (-1, 1)]; tube([tuple(at @ Vector((-.45, .2, .01))), tuple(at @ Vector((.45, .2, .01)))], .014, wood(1.0)); tube([tuple(at @ Vector((-.45, .26, .01))), tuple(at @ Vector((.45, .26, .01)))], .007, rope())


def cut_bamboo(rnd, v):
    """Felled canes in a tied heap."""
    ms = [mat(tex="bamboo_wall", scale=1.2, tint=t) for t in (((.55, .85, .28), (.7, .95, .4), (.9, .95, .45)) if not v else ((1.1, .95, .5), (.95, .8, .4), (.8, .85, .4)))]
    for j, k in enumerate((8, 7, 5, 3)):
        for i in range(k):
            y, z, L, a = (i - (k - 1) / 2) * .115 + rnd.uniform(-.015, .015), .055 + j * .092, rnd.uniform(1.35, 1.75), rnd.uniform(-.03, .03); m, o = rnd.choice(ms), rnd.uniform(-.12, .12); p, q = (o - L, y - a * L, z), (o + L, y + a * L, z); tube([p, q], .052, m, [1.05, .8])
            for t in np.arange(rnd.uniform(.05, .2), 1, .17): lathe([(.05 - .008 * t, -.012), (.06 - .008 * t, 0), (.05 - .008 * t, .012)], dark() if i % 2 else m, 16, place(p[0] + 2 * L * t, y - a * L + 2 * a * L * t, z, 0, 0, pi / 2))
            [tube([(e, f, z), (e + .012 * d, f, z)], .04, hole()) for e, f, d in ((p[0] - .003, p[1], -1), (q[0] + .003, q[1], 1))]
    for x in (-.85, .8): [tube([(x + e * .035, -.5, .04), (x + e * .035, -.32, .3), (x + e * .035, 0, .41), (x + e * .035, .32, .3), (x + e * .035, .5, .04)], .017, rope()) for e in (-1, 0, 1)]
    if not v: strewn(rnd, 160, .8, .13, .012, ((.17, .27, .045), (.3, .33, .07), (.4, .36, .12)), .03, 1.6)


def brick_stack(rnd, v):
    """New bricks piled for building, some already carried off."""
    ts = (((.55, .6, .64), (.45, .5, .54), (.62, .66, .7)), ((1.0, .5, .34), (.85, .42, .28), (1.12, .6, .42)))[v]; ms = [mat(tex="worn_rock_natural_01", scale=1.4, tint=t) for t in ts]
    box(1.22, .9, .42, ms[1], place(), .01)
    for j in range(2):
        for i in range(5):
            for k in range(7):
                if j and (i + k * .6 > 5.6 or rnd.random() < .06): continue
                box(.23, .115, .075, rnd.choice(ms), place((i - 2) * .245, (k - 3) * .128, .42 + j * .082, rnd.gauss(0, .025)), .01)
    for i in range(9): a = rnd.uniform(0, TAU); box(.23, .115, .075, rnd.choice(ms), place(.8 + rnd.uniform(-.1, .3), rnd.uniform(-.6, .5), .004 * i, a), .01)


def covered_goods(rnd, v):
    """Chests and bales under a roped canvas."""
    lumps = ((-.55, .2, .5, .5, .85), (.35, .25, .55, .45, .6), (-.1, -.42, .75, .32, .45), (.75, -.3, .3, .35, .7)) if v != 1 else ((-.4, 0, .75, .6, .75), (.6, .1, .4, .55, .95))
    c = ((.22, .175, .1), (.12, .145, .115), (.165, .12, .085))[v]
    def high(x, y): return max((h / (1 + math.exp((abs(x - a) - p) * 14)) / (1 + math.exp((abs(y - b) - q) * 14)) for a, b, p, q, h in lumps), default=0) * .9 + .1 * sum(h / (1 + math.exp((abs(x - a) - p * 1.3) * 5)) / (1 + math.exp((abs(y - b) - q * 1.3) * 5)) for a, b, p, q, h in lumps)
    def at(u, w):
        x, y = (u - .5) * 2.75, (w - .5) * 2.05; edge = max(abs(u - .5), abs(w - .5)) * 2; z = high(x, y); a = math.atan2(y, x)
        fold = .045 * sin(a * 17 + 3 * sin(a * 3)) * max(0, edge - .55) * 2; return (x * (1 + fold * .6), y * (1 + fold * .6), .03 + z + fold * (.6 if z > .1 else .3) + .012 * sin(x * 23 + y * 9))
    sheet(at, 150, 120, lambda u, w: tuple(q * (.8 + .35 * (.5 + .5 * sin(u * 31 + 5 * sin(w * 6)) * sin(w * 23))) * (.6 if int(w * 5.02) != int(w * 5.02 + .02) else 1) for q in c))
    for x0, y0, x1, y1 in ((-1.35, -.35, 1.35, -.2), (-1.35, .4, 1.35, .35), (-.55, -1, -.45, 1), (.5, -1, .55, 1)): tube([(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, .075 + high(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)) for t in np.linspace(0, 1, 60)], .017, rope())
    for x, y in ((-1.3, -.4), (1.3, .4), (1.28, -.85), (-1.25, .9)): rock_block(.26, .2, .16, stone(.9, .2), place(x, y, .03, x), rnd)


def travel_packs(rnd, v):
    """Packs, a rolled blanket, a hat and a staff put down for a rest."""
    for i, (x, y, a, k) in enumerate((((-.3, .1, .3, 1), (.38, .2, -.5, .85)), ((-.35, .15, .2, .9), (.2, .3, 1.2, 1), (.55, -.2, -.3, .8)))[v]):
        c = ((.19, .12, .065), (.1, .12, .095), (.22, .18, .12))[(i + v) % 3]; at = place(x, y, 0, a); ball(1, CLOTH(c), at @ place(0, 0, .2 * k) @ Matrix.Diagonal((.27 * k, .22 * k, .24 * k, 1))); ball(1, CLOTH(tuple(q * .75 for q in c)), at @ place(0, -.16 * k, .24 * k) @ Matrix.Diagonal((.2 * k, .12 * k, .14 * k, 1)))
        b = CLOTH(((.2, .06, .045), (.07, .11, .15), (.27, .22, .13))[i]); tube([tuple(at @ Vector((-.3 * k, .1, .42 * k))), tuple(at @ Vector((.3 * k, .1, .42 * k)))], .095 * k, b); [tube([tuple(at @ Vector((e * .16 * k, .1 + .1 * k * cos(t), .42 * k + .1 * k * sin(t)))) for t in np.linspace(0, TAU, 16)], .012, dark()) for e in (-1, 1)]; [tube([tuple(at @ Vector((e * .13 * k, y_, z_))) for y_, z_ in ((.02, .44 * k), (-.14 * k, .4 * k), (-.28 * k, .22 * k))], .015, dark()) for e in (-1, 1)]
    at = place((-.1, -.35)[v], -.42, .04, 0, .12); lathe([(.36, 0), (.2, .1), (.03, .2), (.0, .21)], mat(tex="rough_wood", scale=3, tint=(1.55, 1.2, .65)), 44, at, flute=.012); [lathe([(r, z), (r + .007, z + .004), (r + .014, z)], rope(), 44, at) for r, z in ((.3, .037), (.2, .102), (.1, .162))]
    tube([(-.95, -.25, .03), (.95, -.62, .04)], .024, wood(1.1)); lathe([(.0, 0), (.07, .02), (.085, .08), (.035, .15), (.05, .2), (.015, .25), (.0, .26)], paint((.33, .19, .06), .35), 22, place(.72, .42 - .9 * v, .08, 1.0, 1.45))


def bedroll(rnd, v):
    """A sleeping mat with its blanket thrown back."""
    c = ((.075, .11, .15), (.2, .07, .05), (.13, .14, .09))[v]
    sheet(lambda u, t: ((t - .5) * .84, (u - .5) * 1.95, .035 + .008 * sin(u * 80)), 120, 40, lambda u, t: tuple(q * (.75 + .3 * (int(u * 60) % 2)) for q in (.56, .43, .23)))
    top = (.72, .5, .8)[v]; sheet(lambda u, t: ((t - .5) * (.96 + .05 * sin(u * 9)) + .05 * sin(u * 5 + v), -.98 + u * 1.95 * top + .05 * sin(t * 6 + v), .09 + .045 * sin(u * 13 + t * 4) * sin(t * 9 + v) + .05 * (1 - (2 * t - 1) ** 4) + (.07 * math.exp(-((u - .97) * 18) ** 2))), 110, 70, lambda u, t: tuple(q * 1.9 for q in c) if .8 < u < .84 or .9 < u < .92 else tuple(q * (.75 + .45 * (.5 + .5 * sin(u * 13 + t * 4))) for q in c))
    lathe([(.0, -.27), (.085, -.27), (.1, -.2), (.1, .2), (.085, .27), (.0, .27)], CLOTH((.62, .57, .46)), 26, place(rnd.uniform(-.05, .05), .8, .12, rnd.uniform(-.12, .12), 0, pi / 2))


def straw_mat(rnd, v):
    """Woven mats: with cloth edges, worn through, two over one another."""
    def one(x, y, a, sx, sy, worn, edge, z):
        w = soft_noise((90, 160), 6, 11 + v); hole_ = lambda u, t: worn and w[int(t * 89), int(u * 159)] > .66 or worn and max(abs(u - .5), abs(t - .5)) * 2 > .72 + .5 * w[int(t * 89), int(u * 159)]
        U, T = 160, 90; P = [((i / (U - 1) - .5) * sx, (j / (T - 1) - .5) * sy, z + .006 * sin(i * 1.3) + .012 * sin(i * .06 + j * .05)) for j in range(T) for i in range(U)]; C = []
        for j in range(T):
            for i in range(U): u, t = i / (U - 1), j / (T - 1); k = .74 + .2 * ((i // 2 + (j // 6) % 2) % 2) + .3 * (w[j, i] - .5); C.append(edge if min(t, 1 - t) < .055 else tuple(q * k for q in (.64, .52, .28)))
        add(P, [(j * U + i, j * U + i + 1, j * U + U + i + 1, j * U + U + i) for j in range(T - 1) for i in range(U - 1) if not hole_(i / (U - 1), j / (T - 1))], mat(attr=True), np.array(C), smooth=True, at=place(x, y, 0, a))
    if v == 0: one(0, 0, 0, 1.9, .95, False, (.07, .1, .09), .02)
    elif v == 1: one(0, 0, 0, 1.8, .95, True, (.5, .4, .2), .02); strewn(rnd, 60, .8, .16, .005, STRAW, .03)
    else: one(-.15, .3, .06, 1.8, .85, False, (.3, .07, .05), .02); one(.12, -.38, -.09, 1.8, .85, False, (.12, .16, .22), .045)


def loose_straw(rnd, v): strewn(rnd, 1100, (.8, 1.0, .65)[v], .3, .007, STRAW, .06, (1.0, 1.5, 1.2)[v])


# --- broken, spilled, lost

def fallen_beams(rnd, v, burnt=False):
    """Roof timbers that came down crosswise, whole or burnt to coal."""
    m = [mat(tex="chinese_cedar_bark", scale=1.2, tint=t, rough=.7) for t in ((.16, .15, .15), (.1, .095, .095), (.24, .22, .21))] if burnt else [wood(1.5), wood(1.15), wood(1.9)]
    if burnt: strewn(rnd, 4200, 1.05, .05, .016, ((.03, .028, .027), (.05, .047, .045), (.13, .125, .12)), .02)
    for i in range((7, 6)[v]):
        a = (.15, 1.35, .6, -.5, 1.0, .3, 1.7)[i] + rnd.uniform(-.15, .15) + v * .8; L = rnd.uniform(1.3, 2.9) * (.85 if burnt else 1); x, y = rnd.uniform(-.45, .45), rnd.uniform(-.4, .4); o = box(L, rnd.uniform(.15, .22), .17, rnd.choice(m), place(x, y, .02 + i * .085, a, 0, rnd.uniform(-.07, .07)), .015)
        for e in (-1, 1): [box(rnd.uniform(.1, .24), .045, .05, m[0] if burnt else wood(1.35), place(x, y, .02 + i * .085, a) @ place(e * L / 2, (q - 1) * .055, .05 + .03 * (q % 2), rnd.uniform(-.2, .2)), .004) for q in range(3)]
        if burnt and i % 2: [box(.09, .075, .02, glow((1, .22, .03), .5) if (q + i) % 4 == 0 else m[2], place(x, y, .185 + i * .085, a) @ place((q - 3) * .11, rnd.uniform(-.04, .04), .005, .3 * q), .01) for q in range(7)]
    for i in range(16): b = rnd.uniform(0, TAU); r = rnd.uniform(.3, 1.2); box(rnd.uniform(.2, .55), .04, .025, rnd.choice(m), place(r * cos(b), r * sin(b), .01, rnd.uniform(0, TAU)), .004)


def treasure_heap(rnd, v):
    """Coins, ingots, cups and stones poured out in a heap."""
    P, C, F = [], [], []; top = lambda d: .42 * math.exp(-(d / .5) ** 2)
    for i in range(1500):
        a, d = rnd.uniform(0, TAU), 1.05 * rnd.random() ** .62; x, y = d * cos(a), d * sin(a) * .85; z = top(d) + rnd.uniform(0, .025) + .006; n = Vector((cos(a) * d * top(d) * 6 + rnd.gauss(0, .3), sin(a) * d * top(d) * 6 + rnd.gauss(0, .3), 1)).normalized(); s = n.cross(Vector((0, 1, .1))).normalized(); t = n.cross(s); r = rnd.uniform(.032, .044); q = len(P); c = ((.62, .36, .06), (.5, .27, .04), (.72, .47, .12), (.45, .45, .46))[min(3, int(rnd.random() * (3.1 + v * .8)))]
        P += [Vector((x, y, z)) + s * r * cos(TAU * j / 10) + t * r * sin(TAU * j / 10) for j in range(10)]; C += [tuple(e * rnd.uniform(.75, 1.1) for e in c)] * 10; F.append(tuple(range(q, q + 10)))
    add(P, F, mat(attr=True, rough=.3, metal=.75), np.array(C)); lathe([(.0, .4), (.3, .29), (.6, .1), (.85, .0)], paint((.5, .32, .07), .5, .6), 40, place() @ Matrix.Diagonal((1, .85, .95, 1)))
    for i in range(9): a, d = i * 2.4, .17 * math.sqrt(i + 1); at = place(d * cos(a), d * sin(a) * .85, top(d) + .02, rnd.uniform(0, TAU), rnd.uniform(-.2, .2)); o = sheet(lambda u, t: ((u - .5) * .2, (t - .5) * .1 * (1 - .3 * abs(2 * u - 1)), .03 + .05 * (2 * u - 1) ** 2 + .035 * math.exp(-((2 * u - 1) ** 2 + (2 * t - 1) ** 2) * 5)), 16, 10, lambda u, t: (1, .7, .2), gold() if i % 3 else paint((.45, .47, .5), .3, .8)); o.matrix_world = at
    for i in range(16): a, d = i * 2.4 + 1, .24 * math.sqrt(i * .9 + .5); lathe([(.0, 0), (.03, .03), (.022, .05), (.0, .052)], paint(((.6, .02, .05), (.02, .4, .2), (.05, .12, .6), (.4, .1, .5))[i % 4], .08), 7, place(d * cos(a), d * sin(a) * .85, top(d) + .02, i, .4), smooth=False)
    lathe([(.0, 0), (.06, .0), (.015, .03), (.015, .1), (.07, .15), (.08, .24), (.07, .24), (.055, .16), (.0, .13)], gold(), 26, place(.38, .22, .22, .6, 1.2)); bowl(place(-.42, .12, .2, 0, .5), .13, (.12, .5, .34)); [ball(.02, paint((.88, .86, .8), .15), place(-.3 + .28 * cos(t), -.28 + .15 * sin(t), .28 - .09 * sin(t + 1))) for t in np.linspace(0, TAU * .9, 34)]


def scattered_papers(rnd, v):
    """Written sheets that a draught or a search has thrown about."""
    for i in range((15, 10)[v]):
        a, d = i * 2.4 + v, .24 * math.sqrt(i) * rnd.uniform(.85, 1.2); k, b = rnd.uniform(.85, 1.1), rnd.uniform(0, TAU); bend, w = rnd.uniform(-.05, .09), rnd.uniform(.88, 1.0); o = sheet(lambda u, t: ((u - .5) * .3, (t - .5) * .42, .012 + .005 * i + bend * abs(2 * u - 1) ** 3 + .012 * sin(t * 5 + i)), 46, 56, lambda u, t: (.1, .09, .08) if .1 < u < .9 and .08 < t < .5 + .42 * ((i * 7 + int(u * 7)) % 5) / 4 and .3 < (u * 7) % 1 < .72 and sin(t * 90 + int(u * 7) * 5 + i) > -.35 else (.84 * w, .77 * w, .6 * w)); o.matrix_world = place(d * cos(a) * 1.2, d * sin(a), 0, b)
    if v:  # a scroll, half unrolled
        sheet(lambda u, t: ((u - .5) * 1.1, (t - .5) * .34 + .05 * sin(u * 3), .07 + .01 * sin(u * 8)), 90, 30, lambda u, t: (.36, .1, .07) if abs(t - .5) > .44 else (.1, .16, .15) if (u - .35) ** 2 * 6 + (t - .45) ** 2 * 3 < .05 + .03 * sin(u * 40) else (.3, .3, .26) if t > .55 + .2 * abs(sin(u * 9)) and t < .7 + .15 * abs(sin(u * 9)) else (.8, .72, .54)); [tube([(x, -.2 + .05 * sin(p), .09), (x, .22 + .05 * sin(p), .09)], .04, CLOTH((.7, .62, .45))) or tube([(x, -.25 + .05 * sin(p), .09), (x, .27 + .05 * sin(p), .09)], .018, dark()) for x, p in ((-.55, 0), (.55, 3))]


def broken_pots(rnd, v):
    """Jars in pieces."""
    cs = ((.33, .15, .08), (.1, .2, .2), (.42, .3, .2)) if not v else ((.62, .66, .68), (.2, .32, .45), (.3, .13, .08))
    for i in range(30):
        a, d = i * 2.4, .13 * math.sqrt(i) * rnd.uniform(.7, 1.3); r, c, wide, t0, tall = rnd.uniform(.14, .26), cs[i % 3], rnd.uniform(.35, .9), rnd.uniform(.5, 1.3), rnd.uniform(.35, .8); up = rnd.random() < .6
        o = sheet(lambda u, t: (r * sin(t0 + tall * t + .12 * sin(u * 9 + i)) * cos((u - .5) * wide * (1 - .5 * t)) - r, r * sin(t0 + tall * t) * sin((u - .5) * wide * (1 - .5 * t)), r * cos(t0 + tall * t)), 14, 12, lambda u, t: tuple(q * 1.1 for q in c) if t < .12 else tuple(q * .7 for q in c), mat(attr=True, rough=.35)); s = o.modifiers.new("s", "SOLIDIFY"); s.thickness = .018; o.matrix_world = place(d * cos(a) * 1.15, d * sin(a), .04, rnd.uniform(0, TAU), rnd.uniform(-.3, .3), -.9 if up else 1.9)
    lathe([(.0, .0), (.14, .0), (.22, .12), (.24, .24), (.215, .24), (.19, .12), (.0, .03)], clay(cs[0]), 34, place(-.12, .1, .1, .7, 1.15), flute=.05); lathe([(.075, 0), (.1, .03), (.085, .1), (.07, .1), (.08, .03)], clay(cs[1]), 26, place(.36, -.2, .02, 0, .25))


def spilled_grain(rnd, v):
    """A sack that has burst, and what ran out of it."""
    c = ((.5, .36, .15), (.62, .58, .47))[v]; n = 150; w = soft_noise((n, n), 7, 5 + v); yy, xx = np.mgrid[0:n, 0:n] / (n - 1) * 2 - 1; d = np.sqrt((xx * 1.0) ** 2 + (yy * 1.15) ** 2) + (w - .5) * .55; z = np.clip(.8 - d, 0, 1) ** 1.3 * .2 + np.random.default_rng(2).random((n, n)) * .012; col = np.array(c) * (.75 + .5 * np.random.default_rng(3).random((n, n)))[..., None]; field(z, .0085, mat(attr=True), col, d < .8)
    P, C, F = [], [], []
    for i in range(900): a, r = rnd.uniform(0, TAU), rnd.uniform(.35, 1.0); p = Vector((r * .75 * cos(a), r * .65 * sin(a), .012)); b = rnd.uniform(0, TAU); f, s = Vector((cos(b), sin(b), 0)) * .013, Vector((-sin(b), cos(b), 0)) * .006; P += [p - f, p + s, p + f, p - s]; C += [tuple(q * rnd.uniform(.8, 1.15) for q in c)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))
    at = place(-.62, .3, .17, -.5); s = CLOTH((.5, .41, .27)); ball(1, s, at @ Matrix.Diagonal((.42, .27, .19, 1))); lathe([(.12, 0), (.2, .12), (.17, .13), (.09, .02)], s, 26, at @ place(.36, 0, .0, 0, 0, pi / 2), flute=.12); ball(1, paint(c, .9), at @ place(.45, 0, -.02) @ Matrix.Diagonal((.16, .13, .1, 1))); [tube([tuple(at @ Vector((x, .27 * math.sqrt(max(0, 1 - (x / .42) ** 2)) * cos(t), .195 * math.sqrt(max(0, 1 - (x / .42) ** 2)) * sin(t)))) for t in np.linspace(.2, 2.9, 14)], .006, dark()) for x in (-.2, -.05, .1)]


def fallen_tiles(rnd, v, tint=((.3, .33, .37), (.23, .25, .28), (.38, .4, .43))):
    """Roof tiles on the ground, half of them in pieces."""
    ms = [mat(tex="worn_rock_natural_01", scale=1.6, tint=t, moss=.2) for t in tint]
    for i in range(38):
        a, d = i * 2.4 + v, .15 * math.sqrt(i) * rnd.uniform(.8, 1.25); whole = rnd.random() < .5; L, w = .3 if whole else rnd.uniform(.1, .2), .11 if whole else rnd.uniform(.06, .1); up = 1 if rnd.random() < .7 else -1; o = sheet(lambda u, t: ((t - .5) * 2 * w, (u - .5) * L + (0 if whole else .035 * sin(t * 3 + i)), up * .055 * (1 - (2 * t - 1) ** 2) + (.0 if up > 0 else .055)), 14, 14, lambda u, t: (1, 1, 1), rnd.choice(ms)); s = o.modifiers.new("s", "SOLIDIFY"); s.thickness = .016; o.matrix_world = place(d * cos(a) * 1.15, d * sin(a), .015 + max(0, .16 - .2 * d), rnd.uniform(0, TAU), rnd.uniform(-.25, .25), rnd.uniform(-.25, .25))
    for i in range(3): lathe([(.0, 0), (.085, 0), (.085, .03), (.06, .035), (.05, .025), (.0, .03)], ms[1], 26, place(rnd.uniform(-.7, .7), rnd.uniform(-.6, .6), .05, 0, .2))


def cold_campfire(rnd, v):
    """A ring of stones round grey ash."""
    strewn(rnd, 2200, .66, .035, .012, ((.06, .056, .052), (.12, .115, .11), (.2, .19, .18)), .012); n = 90; w = soft_noise((n, n), 9, v + 1); yy, xx = np.mgrid[0:n, 0:n] / (n - 1) * 2 - 1; d = np.hypot(xx, yy); field(.03 + np.clip(.95 - d, 0, 1) * .09 + w * .03, .0088, mat(attr=True), np.array((.5, .49, .47)) * (.25 + 1.25 * w ** 1.6 * np.clip(1.25 - d, 0, 1))[..., None] ** 1.1, d < .97)
    ms = stones(rnd); [rock_block(rnd.uniform(.17, .25), rnd.uniform(.14, .2), rnd.uniform(.12, .17), rnd.choice(ms), place(x * rnd.uniform(.94, 1.06), y * rnd.uniform(.94, 1.06), 0, a), rnd) for x, y, a in ring(10, .47, v)]
    c = mat(tex="chinese_cedar_bark", scale=2, tint=(.14, .13, .13)); [tube([(r0 * cos(a), r0 * sin(a), .1 + .02 * i), (r1 * cos(a + b), r1 * sin(a + b), .13 + .02 * i)], .032, c, [1, .6]) for i, (r0, r1, a, b) in enumerate(((.05, .4, .3, .2), (.08, .45, 2.2, -.3), (.04, .36, 4.0, .3), (.3, .32, 1.2, 2.5), (.1, .55, 5.4, .1)))]
    if v: tube([(.55, .5, .04), (.95, -.35, .04)], .045, wood(.9)); bowl(place(-.7, -.35, 0), .08, (.35, .22, .12))


def cart_tracks(rnd, v):
    """Two wheel ruts, a horse's prints between them; dark but see-through, so they lie on any ground."""
    bend = (.0, .5)[v]; path = lambda t, side: (side * .62 + bend * (4 * t * t - .33) + .025 * sin(t * 9 + side), t * 4.4)
    for side in (-1, 1):
        for w, a in ((.13, .13), (.085, .2), (.045, .28)): ribbon([(*path(t, side), (1 + .18 * sin(t * 31 + side)) * min(1, 6 * (.5 - abs(t)) + .05)) for t in np.linspace(-.5, .5, 60)], w, stain((.06, .042, .028), a), .01 + .01 * (.13 - w))
        ribbon([(path(t, side)[0] + .15 * side, path(t, side)[1], abs(sin(t * 23)) * min(1, 6 * (.5 - abs(t)))) for t in np.linspace(-.5, .5, 90)], .025, stain((.5, .4, .28), .3), .02)
    for i in range(10): t = i / 9 * .9 - .45; x, y = path(t, 0); tube([(x + (-1) ** i * .11 + .055 * cos(q), y + .065 * sin(q), .006) for q in np.linspace(-.9, pi + .9, 14)], .012, stain((.04, .03, .02), .5))


def footprints(rnd, v):
    """A line of steps: boots, bare feet, a great beast's paws."""
    m, soft = stain((.035, .027, .02), .42), stain((.05, .04, .03), .2); n = (9, 9, 7)[v]; mark = lambda x, y, rx, ry, a=0: [ball(1, q, place(x, y, 0, a) @ Matrix.Diagonal((rx * k, ry * k, .012 / k, 1))) for q, k in ((soft, 1.35), (m, 1))]
    for i in range(n):
        t = i / (n - 1) - .5; s = (-1) ** i; x, y, a = .35 * sin(t * 3 + v) + s * (.13, .11, .24)[v], t * 4.2, -.35 * cos(t * 3 + v) - s * .12; at = place(x, y, 0, a)
        put = lambda dx, dy, rx, ry, b=0: mark(*(at @ Vector((dx, dy, 0)))[:2], rx, ry, a + b)
        if v == 0: put(0, .06, .055, .1); put(0, -.11, .042, .05)
        elif v == 1: put(.0, .04, .05, .07); put(-.005 * s, -.08, .036, .05); [put(s * (.045 - .022 * j), .135 - .01 * j * j * .6, .015 - .0015 * j, .017) for j in range(5)]
        else: put(0, -.04, .13, .11); [(put((j - 1.5) * .1, .14 - .035 * abs(j - 1.5), .045, .06, -(j - 1.5) * .2), put((j - 1.5) * .125, .25 - .05 * abs(j - 1.5), .012, .035, -(j - 1.5) * .25)) for j in range(4)]


def ground_crack(rnd, v):
    """The ground torn open, with finer cracks to its sides."""
    black, lip = hole(), stain((.05, .04, .03), .28)
    def run(x, y, a, L, w, deep):
        P = []; n = max(5, int(L / .08))
        for i in range(n + 1):
            t = i / n; P.append((x, y, rnd.uniform(.55, 1.25) * max(.03, sin(pi * t) ** .7 if not deep else (1 - t) ** .8))); a += rnd.gauss(0, .4) - .1 * (a - a0); x += .08 * cos(a); y += .08 * sin(a)
            if deep < 2 and i % (5 if not deep else 6) == 3: a1 = a + rnd.choice((-1, 1)) * rnd.uniform(.6, 1.2); kids.append((x, y, a1, L * rnd.uniform(.2, .42), w * .42, deep + 1))
        ribbon(P, w * 1.9, lip, .008); ribbon(P, w, black, .012)
    todo = [(-1.7, -.2, 0, 3.4, .085, 0), (-1.0, -.8, .9, 2.4, .07, 0), (-1.2, .5, -.5, 2.8, .1, 0)][v:v + 1]
    while todo:
        kids = []
        for q in todo: a0 = q[2]; run(*q)
        todo = kids


def pine_needles(rnd, v):
    """Brown needles with cones among them."""
    strewn(rnd, 1500, (.8, 1.0)[v], .13, .0035, ((.42, .2, .06), (.34, .15, .05), (.5, .3, .1), (.2, .22, .06)), .035, 1.25)
    for i in range((7, 5)[v]):
        at = place(rnd.uniform(-.65, .65), rnd.uniform(-.5, .5), .04, rnd.uniform(0, TAU), 1.4); lathe([(.0, -.07), (.03, -.06), (.042, -.02), (.034, .04), (.0, .075)], paint((.16, .08, .035), .9), 16, at)
        for j in range(34): t = j / 33; r = .046 * math.sqrt(max(.03, 1 - (1.7 * t - .75) ** 2)); a = j * 2.4; box(.022, .014, .006, paint(((.3, .17, .08), (.22, .12, .055))[j % 2], .9), at @ place(r * cos(a), r * sin(a), -.06 + .125 * t, a, 0, -.5), 0)


def moss_patch(rnd, v):
    """A cushion of moss that creeps over ground, floor or stone."""
    n = 230; r = np.random.default_rng(7 + v); w = soft_noise((n, n), 5, 21 + v); fine = soft_noise((n, n), 26, 4 + v); yy, xx = np.mgrid[0:n, 0:n] / (n - 1) * 2 - 1; d = np.sqrt(xx ** 2 + (yy * (1.1, 1.5, 1.2)[v]) ** 2) + (w - .5) * 1.25 + (fine - .5) * .5; k = (.55 + .95 * fine * w * 1.8 + .3 * r.random((n, n)))[..., None]; a, b = np.array((.075, .115, .022)), np.array((.18, .2, .045)); m = np.clip(w * 2 - .6, 0, 1)[..., None]
    field(np.clip(.78 - d, 0, .3) * .22 + fine * .05 + r.random((n, n)) * .008, .0088, mat(attr=True, rough=1.0, shine=.1), (a * (1 - m) + b * m) * k, d < .78)


# --- the sea's edge

def starfish(at, r, c, rnd): P = [(r * (1 if i % 8 == 0 else .33 + .2 * abs(cos(pi * (i % 8) / 8))) * cos(TAU * i / 40), r * (1 if i % 8 == 0 else .33 + .2 * abs(cos(pi * (i % 8) / 8))) * sin(TAU * i / 40), .008) for i in range(40)]; add(P + [(0, 0, r * .3)] + [(r * .5 * cos(TAU * i / 5), r * .5 * sin(TAU * i / 5), r * .2) for i in range(5)], [(i, (i + 1) % 40, 41 + ((i + 4) // 8) % 5) for i in range(40)] + [(41 + i, 41 + (i + 1) % 5, 40) for i in range(5)] + [(i * 8 + 4, 41 + (i + 1) % 5, 41 + i) for i in range(5)], paint(c, .9), smooth=True, at=at); [ball(r * .045, paint(tuple(min(1, q * 1.7) for q in c), .9), at @ place(r * t * cos(TAU * i / 5), r * t * sin(TAU * i / 5), r * .3 * (1 - t) + .008)) for i in range(5) for t in (.2, .4, .58, .74)]


def seashells(rnd, v):
    """Shells and a starfish at the tide line."""
    cs = ((.8, .62, .5), (.86, .8, .7), (.62, .36, .28), (.55, .5, .52), (.82, .7, .4))
    for i in range(16):
        a, d = i * 2.4 + v, .17 * math.sqrt(i) * rnd.uniform(.85, 1.3); at, c, r = place(d * cos(a) * 1.25, d * sin(a), .01, rnd.uniform(0, TAU), rnd.uniform(-.15, .15)), cs[i % 5], rnd.uniform(.06, .11)
        if i in (0, 9): starfish(at, r * 1.7, ((.7, .24, .08), (.55, .16, .2))[(v + i) % 2], rnd)
        elif i % 3: o = sheet(lambda u, t: (r * t * sin((u - .5) * 2.5) * 1.05, r * t * cos((u - .5) * 2.5) - r * .4, r * .42 * sin(pi * min(1, t * .9 + .1)) * (1 - .6 * abs(2 * u - 1) ** 3) + .006 * sin(u * 60)), 60, 12, lambda u, t: tuple(q * (.72 + .28 * (sin(u * 60) > 0)) * (1.1 - .25 * (int(t * 5) % 2)) for q in c), mat(attr=True, rough=.4)); o.matrix_world = at
        else: [lathe([(r * k * .5, 0), (r * k * .62, r * k * .3), (r * k * .42, r * k * .5)], paint(tuple(q * (1 - .1 * (j % 2)) for q in c), .35), 22, at @ place(0, j * r * .3 - r * .6, r * .3, 0, -pi / 2 + .12)) for j, k in enumerate((1.25, 1.0, .76, .54, .34, .18))]
    for x, y, i in heap(50, .1): ball(rnd.uniform(.008, .016), paint(cs[i % 5], .6), place(x * 1.2, y))


def seaweed(rnd, v):
    """Weed the tide has left in a line."""
    cs = ((.10, .085, .02), (.075, .11, .025), (.16, .10, .03), (.05, .075, .02))
    for i in range(46):
        x, y, a = rnd.gauss(0, .65), rnd.gauss(0, .2) + .12 * sin(i), rnd.gauss(0, .7) + pi * (i % 2); P = []; n = rnd.randint(9, 17); f = rnd.uniform(2, 5)
        for j in range(n): P.append((x, y, (1 - j / n) ** .5 * (.75 + .4 * abs(sin(j * 1.9 + i))) + .1)); a += .28 * sin(j * f * .3 + i); x += .055 * cos(a); y += .055 * sin(a)
        ribbon(P, rnd.uniform(.016, .034), paint(tuple(q * rnd.uniform(.4, .9) for q in rnd.choice(cs)), .3), .01 + .0022 * i)
        if i % 3 == 0: [ball(.016, paint((.24, .18, .05), .25), place(p[0], p[1], .03 + .0022 * i)) for p in P[1::4]]
    if v: starfish(place(.5, .3, .02, .4), .14, (.62, .2, .07), rnd)
