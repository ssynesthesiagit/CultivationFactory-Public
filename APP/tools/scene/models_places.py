"""More of our own prop models, by place: gardens and sects, graveyards, dungeons, caves, marsh, snow, desert, harbour,
market, battlefield, spirit places, and trees grown leaf by leaf. Same rules as models.py: metres, standing on z = 0."""
from models import *

cos, sin, pi = math.cos, math.sin, math.pi


def wood(t=1.0): return mat(tex="weathered_planks", scale=.7, tint=(1.02 * t, .8 * t, .64 * t))
def dark(): return mat(tex="weathered_planks", scale=.8, tint=(.56, .43, .34))
def bark(t=1.0): return mat(tex="chinese_cedar_bark", scale=.7, tint=(.9 * t, .82 * t, .74 * t))
def stone(t=1.0, moss=.3): return mat(tex="worn_rock_natural_01", scale=.6, tint=(.66 * t, .78 * t, .9 * t), moss=moss)
def red(): return mat(**RED)
def gold(): return mat(color=(.75, .5, .13), rough=.35, metal=.85)
def paint(c, rough=.5, metal=0.0): return mat(color=c, rough=rough, metal=metal)
def hole(): return mat(color=(.006, .006, .007), shine=0.0)
def glow(c, k=.8): return mat(color=c, glow=tuple(q * k for q in c), rough=.2)
def rope(): return mat(tex="rough_wood", scale=3, tint=(1.4, 1.1, .7))
def clay(c): return mat(tex="worn_rock_natural_01", scale=2, tint=tuple(q * 2.2 for q in c), rough=.35)
def ring(n, r, a0=0.0): return [(r * cos(a0 + TAU * i / n), r * sin(a0 + TAU * i / n), a0 + TAU * i / n) for i in range(n)]
def heap(n, step): return [(step * math.sqrt(i) * cos(i * 2.4), step * math.sqrt(i) * sin(i * 2.4), i) for i in range(n)]
def cyl(r, h, m, at=None, sides=28, top=None): return lathe([(.0, 0), (r, 0), (r if top is None else top, h), (.0, h)], m, sides, at, smooth=False)
def ball(r, m, at, squash=1.0): return lathe([(r * sin(pi * i / 10), r * squash * -cos(pi * i / 10)) for i in range(11)], m, 20, at)
def post(x, y, h, r, m, y1=None, x1=None): return tube([(x, y, 0), (x if x1 is None else x1, y if y1 is None else y1, h)], r, m)
def flat(sx, sy, color, z=.012, wave=.01): return sheet(lambda u, t: ((u - .5) * sx, (t - .5) * sy, z + wave * sin(u * 23) * sin(t * 17)), 60, 60, color)


# ---- sect, palace, garden
def steps(rnd, v, n=4, wide=2.6, deep=.38, kind="stone"):
    for i in range(n):
        m = stone(1 + .06 * i) if kind == "stone" else wood(.9 + .08 * i) if kind == "wood" else mat(tex="marble_01", scale=.5, tint=(.8 + .05 * i,) * 3)
        box(wide, deep + .05, .16 * (i + 1), m, place(0, (i - (n - 1) / 2) * deep), .02)
    if kind != "wood":
        for s in (-1, 1): box(.28, n * deep + .1, .16 * n + .12, stone(.85), place(s * (wide / 2 + .14)), .04)


def dais(rnd, v, r=2.0, sides=48, tint=(1, 1, 1), levels=2):
    for i in range(levels):
        k = r - i * .28
        lathe([(.0, i * .16), (k, i * .16), (k, i * .16 + .13), (k - .04, i * .16 + .16), (.0, i * .16 + .16)], mat(tex="marble_01" if i % 2 else "worn_rock_natural_01", scale=.5, tint=tuple(t * (.62 + .1 * i) for t in tint), moss=0 if i % 2 else .2), sides, smooth=False)


def array_plate(rnd, v, c=(.25, .8, 1.0), r=1.45, slab=True):
    if slab: lathe([(.0, 0), (r, 0), (r, .1), (r - .05, .14), (.0, .14)], stone(.75, .15), 56, smooth=False)
    z, g = .15 if slab else .02, glow(c)
    def loop(k, w=.018, n=64): tube([(k * cos(TAU * i / n), k * sin(TAU * i / n), z) for i in range(n + 1)], w, g)
    for k in (.94, .84, .5, .18): loop(r * k)
    for i in range(8):
        a, b = TAU * i / 8, TAU * (i + 3) / 8
        tube([(r * .84 * cos(a), r * .84 * sin(a), z), (r * .84 * cos(b), r * .84 * sin(b), z)], .013, g)
    for x, y, a in ring(24, r * .89):
        for k in range(2 + int(rnd.random() * 2)):
            o = (k - 1) * .035
            tube([(x + o * cos(a) - .03 * sin(a), y + o * sin(a) + .03 * cos(a), z), (x + o * cos(a) + .03 * sin(a), y + o * sin(a) - .03 * cos(a), z)], .007, g)


def sword(p, d, L=1.0, glint=(.62, .68, .76)):
    """A sword with its hilt at p, blade along d."""
    p, d = Vector(p), Vector(d).normalized()
    s = d.cross(Vector((.3, .1, 1))).normalized() * .032
    n = s.cross(d).normalized() * .009
    add([p - s, p + s, p + s * .8 + d * L * .88, p + d * L, p - s * .8 + d * L * .88, p + n, p + n + d * L * .88], [(0, 5, 6, 4), (5, 1, 2, 6), (4, 6, 3), (6, 2, 3)], paint(glint, .25, .9))
    tube([p - s * 2.6, p + s * 2.6], .02, gold()); tube([p, p - d * .22], .018, paint((.12, .05, .03))); ball(.028, gold(), place(*(p - d * .23)))


def sword_mound(rnd, v, n=16):
    for x, y, i in heap(9, .26): rock_block(.6, .5, .32 - i * .015, stone(rnd.uniform(.7, 1.1)), place(x, y, 0, i), rnd)
    for x, y, i in heap(n, .24):
        t = Vector((x * .5 + rnd.uniform(-.3, .3), y * .5 + rnd.uniform(-.3, .3), 1))
        sword(Vector((x, y, .2)) + t * .75, -t, .85, rnd.choice(((.62, .68, .76), (.45, .35, .28), (.7, .74, .8))))


def dragon_pillar(rnd, v, body=(.36, .1, .07), scale=(.75, .5, .13)):
    s = stone()
    lathe([(.62, 0), (.62, .15), (.5, .22), (.5, .3)], s, 8, power=4, smooth=False); cyl(.36, 3.4, paint(body), place(z=.3), 40)
    P = [((.44 + .02 * sin(t * 9)) * cos(t), (.44 + .02 * sin(t * 9)) * sin(t), .4 + t / 17 * 3.4) for t in np.linspace(0, 17, 170)]
    P += [(.44 * cos(17) * k, .44 * sin(17) * k, 3.8 + .12 * k) for k in (1.3, 1.7, 2.0)]
    tube(P, .095, paint(scale, .35, .7), [.3 + .7 * min(1, i / 60) for i in range(len(P))])
    for i in range(6, 168, 4):
        x, y, z = P[i]; box(.05, .05, .1, paint(scale, .3, .8), place(x * 1.2, y * 1.2, z, i), .01)
    x, y, z = P[-1]; ball(.17, paint(scale, .35, .7), place(x, y, z)); lathe([(.55, 0), (.6, .1), (.5, .2), (.0, .2)], s, 8, power=4, at=place(z=3.7), smooth=False)


def crane_statue(rnd, v):
    b = BRONZE(); lathe([(.5, 0), (.5, .12), (.38, .2)], stone(), 6, power=6, smooth=False)
    tube([(0, .05, .2), (0, .05, .95)], .03, b); ball(.26, b, place(0, 0, 1.15) @ Matrix.Diagonal((.75, 1.5, 1, 1)))
    tube([(0, -.3, 1.25), (0, -.5, 1.55), (0, -.42, 1.85), (0, -.55, 2.05), (0, -.85, 2.02)], .06, b, [1.2, .8, .7, .9, .15])
    for s in (-1, 1): sheet(lambda u, t, s=s: (s * (.12 + u * .95), .25 - t * .55 + u * u * .35, 1.25 + u * .45 - t * .1), 14, 8, lambda u, t: (.3, .3, .3), b)


def turtle(rnd, v, slab=True):
    s, d = stone(1, .3), stone(.7, .2)
    box(1.7, 2.3, .15, s, place(), .04); ball(.85, d, place(0, .05, .4) @ Matrix.Diagonal((.85, 1.1, .55, 1)))
    ball(.26, s, place(0, -1.12, .5)); tube([(0, -.7, .4), (0, -1.1, .5)], .17, s)
    for x in (-1, 1):
        for y in (-.62, .72): ball(.24, s, place(x * .66, y, .25))
    if slab: box(.85, .22, 1.9, d, place(0, .1, .75), .03); box(1.0, .34, .3, s, place(0, .1, 2.6), .08)


def round_roof(rnd, v, r=2.6, sides=6, tint=(.10, .13, .15), z=2.7):
    """A pavilion from above: raised eaves, ridges, a finial."""
    m = mat(tex="grey_roof_tiles", scale=.8, tint=tuple(t * 6 for t in tint))
    up = r * .65
    prof = [(r * (1 - q), z + up * q ** 1.45) for q in np.linspace(0, .97, 26)]
    lathe([(p[0] + (.03 if i % 2 else 0), p[1]) for i, p in enumerate(prof)], m, sides, power=14, lift=.17 * r, smooth=False)
    for x, y, a in ring(sides, 1.0):
        tube([((q) * cos(a), (q) * sin(a), z + up * (1 - q / r) ** 1.45 + .05 * r + .16 * r * (q / r) ** 2) for q in np.linspace(.1, r, 14)], .027 * r, m)
    lathe([(k * r / 2.6, z + up + q * r / 2.6) for k, q in ((.22, -.05), (.26, .1), (.12, .25), (.2, .4), (.0, .7))], gold(), 24)


def umbrella(rnd, v, c=((.62, .09, .06), (.7, .12, .08)), r=1.35):
    post(0, 0, 2.3, .035, wood())
    def f(u, t): a, q = u * TAU, t; return (q * r * cos(a), q * r * sin(a), 2.4 - q * q * .42 - .02 * abs(sin(a * 12)))
    sheet(f, 145, 14, lambda u, t: tuple(k * (.8 + .25 * abs(sin(u * pi * 24))) for k in (c[1] if .55 < t < .72 else c[0])))
    for i in range(24): tube([(.05 * cos(TAU * i / 24), .05 * sin(TAU * i / 24), 2.42), (r * cos(TAU * i / 24), r * sin(TAU * i / 24), 2.0)], .008, wood())


def fountain(rnd, v, r=1.4, kind="stone"):
    s = stone(1.05, .25) if kind == "stone" else mat(tex="marble_01", scale=.5, tint=(.85, .87, .9)); water = mat(color=(.06, .17, .2), rough=.04)
    lathe([(r, 0), (r, .5), (r - .06, .56), (r - .22, .56), (r - .24, .3)], s, 56); cyl(r - .22, .42, water)
    lathe([(.3, 0), (.18, .3), (.14, .9), (.5, 1.08), (.55, 1.16), (.46, 1.16), (.44, 1.1)], s, 40); cyl(.45, 1.13, water, None, 32)
    lathe([(.12, 1.1), (.08, 1.4), (.24, 1.5), (.1, 1.52), (.0, 1.75)], s, 24)
    foam = paint((.75, .85, .9), .2)
    for x, y, a in ring(10, .5): tube([(x, y, 1.15), (x * 1.35, y * 1.35, 1.0), (x * 1.6, y * 1.6, .44)], .014, foam)


def water_vat(rnd, v, c=(.12, .2, .3), plants=True):
    lathe([(.3, 0), (.52, .25), (.58, .55), (.52, .72), (.58, .78), (.5, .8), (.47, .7)], clay(c), 40); cyl(.49, .68, mat(color=(.03, .09, .09), rough=.04))
    if plants:
        for x, y, i in heap(6, .16): lathe([(.0, .7), (.12, .69), (.13, .71)], paint((.12, .26 + .03 * (i % 3), .07)), 18, place(x, y))
        for x, y, i in heap(2, .2):
            for a in range(7): ball(.05, CLOTH((.8, .4, .5)), place(x + .06 * cos(a * .9), y + .06 * sin(a * .9), .78) @ Matrix.Diagonal((.6, .6, 1.2, 1)))


def herb_bed(rnd, v, leaf=(.10, .28, .08), bloom=(.7, .3, .8), sx=2.7, sy=1.2):
    for s in (-1, 1): box(sx + .1, .1, .24, wood(), place(0, s * sy / 2), .01); box(.1, sy, .24, wood(), place(s * sx / 2), .01)
    box(sx, sy, .15, mat(tex="chinese_cedar_bark", scale=1.2, tint=(.4, .3, .22)), place(), .01)
    P, F, C = [], [], []
    for i in range(int(sx / .3)):
        for j in range(int(sy / .3)):
            x, y = (i + .5) * .3 - sx / 2 + rnd.uniform(-.03, .03), (j + .5) * .3 - sy / 2 + rnd.uniform(-.03, .03)
            for k in range(11):
                a, L = k * 2.4 + i, rnd.uniform(.1, .2); q = len(P); d, s = Vector((cos(a), sin(a), .9)) * L, Vector((-sin(a), cos(a), 0)) * .03; o = Vector((x, y, .15))
                P += [o, o + d * .6 + s, o + d, o + d * .6 - s]; F.append((q, q + 1, q + 2, q + 3)); t = rnd.uniform(.7, 1.3); C += [tuple(c * t for c in leaf)] * 4
            if rnd.random() < .55: ball(.035, CLOTH(bloom), place(x, y, .38))
    add(P, F, mat(attr=True), np.array(C))


def drawers(rnd, v, sx=1.7, sy=.5, h=1.9, nx=8, nz=7, tint=1.0):
    w = wood(tint); box(sx, sy, h, dark(), place(), .02); box(sx + .1, sy + .08, .07, w, place(z=h), .02)
    for i in range(nx):
        for j in range(nz): box(sx / nx - .03, .04, h / nz - .04, w, place((i + .5) * sx / nx - sx / 2, -sy / 2, .03 + j * h / nz), .008)
    for x, y, i in heap(4, .28): lathe([(.0, 0), (.09, 0), (.12, .1), (.06, .18), (.07, .2), (.0, .2)], clay(rnd.choice(((.1, .2, .25), (.4, .3, .2), (.35, .12, .06)))), 20, place(x, y * .3, h + .07))


def desk(rnd, v, kind="ink", sx=1.7, sy=.75):
    m = red() if kind in ("ink", "map") else wood()
    box(sx, sy, .07, m, place(z=.72), .015)
    for x in (-1, 1):
        for y in (-1, 1): box(.08, .08, .72, m, place(x * (sx / 2 - .08), y * (sy / 2 - .08)), .01)
    paper = lambda x, y, a, w=.3, h=.42, c=(.86, .8, .64): box(w, h, .006, CLOTH(c), place(x, y, .79, a), 0)
    if kind == "ink":
        paper(-.2, 0, .1, .7, .38); box(.2, .14, .04, paint((.05, .05, .055)), place(.4, .1, .79), .01); paper(.55, -.12, -.3)
        for i in range(3): tube([(.55 + i * .05, .2, .81), (.62 + i * .05, -.02, .81)], .01, wood())
        for i in range(12): box(.03, .1, .002, paint((.03, .03, .03)), place(-.45 + i * .045, rnd.uniform(-.1, .1), .797), 0)
    elif kind == "map":
        paper(0, 0, .03, 1.2, .62, (.72, .6, .4))
        for i in range(9): ball(.03, paint(rnd.choice(((.6, .08, .05), (.08, .2, .5)))), place(rnd.uniform(-.5, .5), rnd.uniform(-.25, .25), .81))
        for i in range(3): tube([(rnd.uniform(-.5, .4), rnd.uniform(-.2, .2), .8), (rnd.uniform(-.5, .5), rnd.uniform(-.2, .2), .8)], .006, paint((.5, .06, .05)))
    elif kind == "alchemy":
        for x, y, i in heap(9, .2):
            c = rnd.choice(((.1, .5, .2), (.6, .1, .1), (.15, .3, .7), (.7, .5, .1))); lathe([(.0, 0), (.07, .02), (.08, .1), (.03, .16), (.03, .24), (.0, .24)], mat(color=c, rough=.1), 18, place(x * 1.2, y * .55, .79))
        lathe([(.1, 0), (.17, .1), (.18, .2), (.15, .2), (.12, .1)], BRONZE(), 28, place(-.6, .1, .79)); paper(.55, -.05, .3)
    elif kind == "food":
        for x, y, i in heap(10, .2): lathe([(.05, 0), (.11, .06), (.12, .07), (.0, .05)], paint((.8, .82, .84), .2), 24, place(x * 1.25, y * .5, .79)); ball(.07, CLOTH(rnd.choice(((.6, .3, .1), (.7, .6, .4), (.2, .4, .1), (.6, .12, .06)))), place(x * 1.25, y * .5, .86), .5)
        lathe([(.0, 0), (.1, .02), (.13, .12), (.05, .2), (.0, .2)], clay((.1, .2, .16)), 24, place(.0, .0, .79))
    elif kind == "tea":
        box(.7, .4, .03, dark(), place(z=.79), .01); lathe([(.0, 0), (.09, .02), (.11, .1), (.05, .15), (.0, .17)], clay((.3, .12, .07)), 28, place(-.05, 0, .82)); tube([(.04, 0, .9), (.14, 0, .97)], .016, clay((.3, .12, .07)))
        for x, y, a in ring(5, .24): lathe([(.03, 0), (.045, .05), (.0, .03)], paint((.8, .84, .84), .2), 18, place(x, y * .6, .82))


def stone_table(rnd, v, board=False, stools=4, m=None):
    s = stone(1.05, .2); lathe([(.32, 0), (.2, .15), (.17, .5), (.34, .64), (.62, .66), (.64, .74), (.0, .74)], s, 44)
    for x, y, a in ring(stools, 1.08, pi / 4): lathe([(.2, 0), (.26, .2), (.2, .42), (.0, .42)], s, 28, place(x, y))
    if board:
        box(.62, .62, .05, mat(tex="weathered_planks", scale=.5, tint=(1.2, .9, .5)), place(z=.74), .005)
        for i in range(10): o = (i - 4.5) * .06; box(.56, .005, .002, paint((.05, .04, .03)), place(0, o, .79), 0); box(.005, .56, .002, paint((.05, .04, .03)), place(o, 0, .79), 0)
        for i in range(34): lathe([(.0, 0), (.024, .005), (.0, .016)], paint((.03, .03, .035) if i % 2 else (.85, .85, .82), .3), 12, place((rnd.randrange(10) - 4.5) * .06, (rnd.randrange(10) - 4.5) * .06, .792))


def zither(rnd, v):
    box(1.3, .3, .08, dark(), place(z=.55), .03); box(1.2, .22, .03, mat(tex="weathered_planks", scale=.5, tint=(.7, .35, .22)), place(z=.62), .02)
    for i in range(7): tube([(-.58, -.08 + i * .027, .66), (.58, -.08 + i * .027, .66)], .003, paint((.85, .8, .7)))
    for s in (-1, 1): box(.08, .34, .55, wood(), place(s * .45), .02)


def board(rnd, v, papers=6, roof=True, sx=1.9):
    w = wood()
    for s in (-1, 1): post(s * sx / 2, 0, 2.1, .06, w)
    box(sx - .1, .06, 1.1, wood(.8), place(0, 0, .8) @ Matrix.Rotation(-.35, 4, "X"), .01)
    for i in range(papers): box(.24, .02, .34, CLOTH(rnd.choice(((.85, .78, .6), (.8, .66, .3), (.7, .14, .1)))), place(-sx * .38 + i * sx * .15, -.02 - .04, rnd.uniform(.9, 1.4), 0, 0, rnd.uniform(-.1, .1)) @ Matrix.Rotation(-.35, 4, "X"), 0)
    if roof:
        for s in (-1, 1): sheet(lambda u, t, s=s: ((u - .5) * (sx + .4), s * t * .42, 2.35 - t * .22), 20, 6, lambda u, t: (.3, .22, .16), dark())


def rug(rnd, v, sx=2.0, sy=1.3, a=(.42, .06, .05), b=(.65, .45, .15), round_=False):
    def c(u, t):
        x, y = (u - .5) * 2, (t - .5) * 2; e = max(abs(x) if not round_ else math.hypot(x, y), abs(y) if not round_ else 0)
        if e > .93: return tuple(k * .7 for k in b)
        if .78 < e < .86: return b
        k = sin(x * sx * 6) * sin(y * sy * 6); return b if k > .72 else tuple(q * (.85 + .3 * (k > 0)) for q in a)
    if round_: return sheet(lambda u, t: ((u - .5) * sx * min(1, 1 / max(1e-6, math.hypot((u - .5) * 2, (t - .5) * 2))), (t - .5) * sx * min(1, 1 / max(1e-6, math.hypot((u - .5) * 2, (t - .5) * 2))), .015), 120, 120, c)
    sheet(lambda u, t: ((u - .5) * sx, (t - .5) * sy, .012 + .008 * sin(u * 19 + t * 5) * sin(t * 13)), 160, 110, c)


def pelt(rnd, v, c=(.34, .22, .12)):
    def f(u, t):
        a = u * TAU; r = .62 + .28 * abs(cos(a * 2 + .4)) ** 5 + .10 * sin(a * 3); return (t * r * cos(a) * .8, t * r * sin(a) * 1.15, .03 + .02 * (1 - t))
    sheet(f, 90, 16, lambda u, t: tuple(q * (.75 + .5 * (1 - t)) for q in c)); P, C = [], []
    for i in range(5200):
        a, t = rnd.uniform(0, TAU), math.sqrt(rnd.random()); x, y, z = f(a / TAU, t); d = Vector((cos(a) * .05, sin(a) * .06, .012)); s = Vector((-sin(a), cos(a), 0)) * .004; p = Vector((x, y, z)); k = rnd.uniform(.6, 1.35)
        P += [p - s, p + s, p + d]; C += [tuple(q * k for q in c)] * 3
    add(P, np.arange(len(P)).reshape(-1, 3), mat(attr=True), np.array(C))


def lantern(x, y, z, c=(.95, .25, .08), r=.2):
    lathe([(.4 * r, z - 1.2 * r), (.95 * r, z - .7 * r), (1.1 * r, z), (.95 * r, z + .7 * r), (.4 * r, z + 1.2 * r)], glow(c, .55), 20, place(x, y)); cyl(.45 * r, .1 * r, gold(), place(x, y, z + 1.2 * r))


def lantern_post(rnd, v, c=(.95, .25, .08), arms=2, h=2.5):
    w = red(); box(.5, .5, .14, stone(), place(), .03); post(0, 0, h, .06, w)
    for i in range(arms):
        a = TAU * i / arms; x, y = .55 * cos(a), .55 * sin(a); tube([(0, 0, h - .1), (x * .6, y * .6, h + .05), (x, y, h - .02)], .03, w); lantern(x, y, h - .4, c)


def lantern_line(rnd, v, n=6, L=4.2):
    for s in (-1, 1): post(s * L / 2, 0, 2.6, .045, wood())
    f = lambda t: ((t - .5) * L, 0, 2.55 - 1.4 * t * (1 - t)); tube([f(t) for t in np.linspace(0, 1, 20)], .012, rope())
    for i in range(n): x, y, z = f((i + .7) / (n + .4)); lantern(x, y, z - .24, rnd.choice(((.95, .25, .08), (.95, .6, .15), (.95, .25, .08))), .17)


def candles(rnd, v, n=9, stand=False):
    if stand:
        i_ = IRON(); post(0, 0, 1.25, .03, i_)
        for x, y, a in ring(3, .28): tube([(0, 0, .15), (x, y, 0)], .025, i_)
        for r, z, k in ((.42, 1.05, 8), (.2, 1.3, 4)):
            tube([(r * cos(a), r * sin(a), z) for a in np.linspace(0, TAU, 40)], .016, i_)
            for x, y, a in ring(k, r): cyl(.03, .16, CLOTH((.8, .74, .58)), place(x, y, z)); ball(.026, glow((1, .6, .2), 1), place(x, y, z + .2), 1.6)
        return
    for x, y, i in heap(n, .13):
        r, h = rnd.uniform(.04, .07), rnd.uniform(.08, .32); lathe([(.0, 0), (r * 1.7, 0), (r * 1.3, .02), (r, .04), (r, h), (.0, h - .02)], CLOTH((.82, .76, .6)), 18, place(x, y)); ball(.022, glow((1, .6, .2), 1), place(x, y, h + .04), 1.7)


def torch(rnd, v, h=1.7):
    i_ = IRON(); post(0, 0, h, .035, i_)
    for x, y, a in ring(3, .3): tube([(0, 0, .3), (x, y, 0)], .025, i_)
    lathe([(.05, h - .05), (.2, h + .15), (.17, h + .16), (.0, h + .06)], i_, 24)
    for x, y, i in heap(9, .06): lathe([(.0, 0), (.06, .06), (.03, .2), (.0, .3)], glow((1.0, .42 + .04 * (i % 3), .08), 1), 10, place(x, y, h + .08, 0, rnd.uniform(-.4, .4), rnd.uniform(-.4, .4)))


def dummy(rnd, v, kind="straw"):
    w = wood(); post(0, 0, 1.7, .06, w); box(.7, .7, .08, w, place(), .02)
    if kind == "straw":
        s = mat(tex="thatch_roof_angled", scale=1.2, tint=(3.0, 2.3, 1.15)); lathe([(.12, .7), (.24, .85), (.27, 1.2), (.2, 1.45), (.08, 1.5)], s, 24); ball(.16, s, place(0, 0, 1.68)); tube([(-.62, 0, 1.3), (.62, 0, 1.3)], .075, s)
        for z in (.9, 1.2): tube([(.26 * cos(a), .26 * sin(a), z) for a in np.linspace(0, TAU, 24)], .015, rope())
    else:
        cyl(.15, 1.75, wood(1.1))
        for z, a in ((1.35, .5), (1.35, -.5), (1.05, 0), (.5, .2)): tube([(0, 0, z), (.62 * cos(a - pi / 2), .62 * sin(a - pi / 2), z)], .03, wood())


def target(rnd, v):
    w = wood()
    for x in (-.5, .5): tube([(x, .3, 0), (x * .3, 0, 1.6)], .035, w)
    tube([(0, -.6, 0), (0, 0, 1.6)], .035, w); at = place(0, .12, 1.05) @ Matrix.Rotation(1.0, 4, "X")
    for i, c in enumerate(((.75, .66, .45), (.75, .12, .08), (.8, .74, .6), (.1, .2, .45), (.75, .1, .06))): cyl(.62 - i * .12, .1 + i * .006, CLOTH(c), at, 40)
    for i in range(3): p = at @ Vector((rnd.uniform(-.3, .3), rnd.uniform(-.3, .3), .1)); tube([p, p + Vector((.05, -.35, .4))], .009, wood(1.3))


def stakes(rnd, v, n=9, step=.55, h=1.0):
    for x, y, i in heap(n, step): k = h * rnd.uniform(.65, 1.15); cyl(.12, k, bark(), place(x, y)); cyl(.115, .01, mat(tex="weathered_planks", scale=1, tint=(1.1, .85, .6)), place(x, y, k))


def weights(rnd, v):
    s = stone(.9, .1)
    for x, y, i in heap(4, .36): box(.32, .2, .3, s, place(x, y, 0, i), .03); tube([(x - .1 * cos(i), y - .1 * sin(i), .3), (x, y, .42), (x + .1 * cos(i), y + .1 * sin(i), .3)], .03, s)


def archway(rnd, v, gates=1, W=3.4, body=None):
    r = red(); xs = [(-.5 + i / gates) * W for i in range(gates + 1)]
    for x in xs: box(.7, .7, .4, stone(), place(x), .05); cyl(.2, 3.3, r, place(x, 0, .2))
    box(W + .6, .24, .35, r, place(z=2.9), .03); box(W + .2, .16, .5, mat(color=(.06, .16, .22)), place(z=3.3), .02); box(W * .4, .2, .45, gold(), place(z=3.32), .02)
    tiled_roof(W + 1.5, 1.7, .55, 3.8, (.075, .11, .115), 4, ridge=.8, lift=.35)


def seated_figure(rnd, v, m=(.75, .5, .13), metal=.8, base=True, size=1.0):
    p = mat(color=m, rough=.35, metal=metal) if metal else stone(1.0, .35); s = lambda x, y, z: place(x * size, y * size, z * size)
    if base: lathe([(.95 * size, 0), (.95 * size, .15), (.75 * size, .28), (.82 * size, .42), (.0, .42)], stone(), 8, power=5, smooth=False)
    b = .42 / size if base else 0
    ball(.62 * size, p, s(0, 0, b + .22) @ Matrix.Diagonal((1.2, .95, .42, 1))); ball(.42 * size, p, s(0, .08, b + .72) @ Matrix.Diagonal((1, .72, 1.15, 1))); ball(.24 * size, p, s(0, 0, b + 1.38)); ball(.1 * size, p, s(0, .02, b + 1.65))
    for x in (-1, 1): tube([(x * .4 * size, .08 * size, (b + 1.0) * size), (x * .56 * size, -.1 * size, (b + .62) * size), (x * .1 * size, -.45 * size, (b + .42) * size)], .12 * size, p)


# ---- graveyard and tomb
def headstone(rnd, v, kind=0, broken=False, moss=.45):
    s = stone(.9, moss); box(.78, .4, .12, s, place(), .03, .01, rnd); h = (.95, 1.15, .8, 1.3)[(kind + v) % 4]
    at = place(0, .03, .1, 0, rnd.uniform(-.12, .06), rnd.uniform(-.08, .08))
    if broken:
        rock_block(.58, .16, h * .45, s, at, rnd); rock_block(.55, h * .5, .14, s, place(.12, -.62, 0, .4), rnd)
        for x, y, i in heap(5, .12): rock_block(.12, .1, .08, s, place(x + .3, y - .3, 0, i), rnd)
        return
    box(.6, .16, h, s, at, .03)
    if (kind + v) % 2: tube([(-.27, .03, h + .1), (0, .03, h + .26), (.27, .03, h + .1)], .085, s)
    for i in range(4): box(.03, .02, .1, paint((.08, .08, .09)), at @ place(0, -.08, h * .25 + i * h * .16), 0)


def grave(rnd, v, kind="mound"):
    soil = mat(tex="chinese_cedar_bark", scale=1.1, tint=(.42, .34, .28))
    if kind == "mound":
        lathe([(.0, .5), (.35, .46), (.7, .28), (.95, .06), (1.0, 0)], mat(tex="chinese_cedar_bark", scale=1.0, tint=(.45, .42, .3), moss=.8), 44, place(0, .4)); headstone_at = place(0, -.72)
        for i in range(12): a = pi * (i + .5) / 12; rock_block(.28, .2, .2, stone(), place(1.02 * cos(a), .4 + 1.0 * sin(a), 0, a), rnd)
        box(.62, .16, .95, stone(.9, .4), headstone_at, .03); box(.8, .5, .1, stone(), place(0, -1.05), .03)
    elif kind == "open":
        flat(1.0, 2.0, lambda u, t: (.012, .010, .009) if .1 < u < .9 and .05 < t < .95 else (.10, .075, .055), .02, 0)
        for i in range(60): a, s_ = rnd.uniform(0, TAU), rnd.choice((-1, 1)); rock_block(.2, .16, .12, soil, place(s_ * rnd.uniform(.5, .62) if i % 2 else rnd.uniform(-.5, .5), rnd.uniform(-1, 1) if i % 2 else s_ * rnd.uniform(1.0, 1.1), 0, a), rnd)
        for x, y, i in heap(26, .1): rock_block(.24, .2, .2, soil, place(1.05 + x * .6, y * 1.6, max(0, .3 - math.hypot(x, y) * .5), i), rnd)
        tube([(1.05, .3, .3), (1.35, .9, .55)], .025, wood()); box(.2, .26, .03, IRON(), place(1.0, .2, .28, .4), .01)
    else:
        box(.95, 2.0, .16, mat(tex="chinese_cedar_bark", scale=1.0, tint=(.4, .36, .28), moss=.5), place(), .08); w = wood(.8); post(0, .95, 1.1, .045, w); tube([(-.3, .95, .8), (.3, .95, .8)], .035, w)


def coffin(rnd, v, open_=False, m=None):
    w = red() if m == "red" else mat(tex="marble_01", scale=.5, tint=(.4, .62, .52)) if m == "jade" else dark()
    def shape(z, k, h, mm, at=None): V = [(x * k, y * k, zz) for zz in (z, z + h) for x, y in ((-.3, -1.05), (.3, -1.05), (.4, .45), (.32, 1.05), (-.32, 1.05), (-.4, .45))]; add(V, [tuple(range(6))[::-1], tuple(range(6, 12))] + [(i, (i + 1) % 6, (i + 1) % 6 + 6, i + 6) for i in range(6)], mm, at=at)
    shape(0, 1, .5, w)
    if open_:
        shape(.5, .88, .004, paint((.02, .015, .015))); shape(0, 1.05, .1, w, place(.85, .1, 0, .22)); b = paint((.72, .66, .5))
        ball(.11, b, place(0, .72, .52)); tube([(0, .6, .52), (0, -.1, .52)], .03, b)
        for i in range(5): tube([(-.17, .45 - i * .1, .52), (0, .5 - i * .1, .57), (.17, .45 - i * .1, .52)], .016, b)
        for s in (-1, 1): tube([(s * .08, -.12, .52), (s * .1, -.8, .52)], .026, b); tube([(s * .2, .5, .52), (s * .24, .0, .52)], .02, b)
    else: shape(.5, 1.05, .1, w); shape(.6, .86, .06, w); [ball(.025, gold(), place(x * .36, y, .62)) for x in (-1, 1) for y in (-.8, 0, .4, .9)]


def sarcophagus(rnd, v, ajar=False, tint=1.0):
    s, d = stone(tint, .2), stone(tint * .8, .1); box(1.3, 2.4, .15, d, place(), .04); box(1.05, 2.1, .65, s, place(z=.15), .04)
    for y in (-.7, 0, .7): box(1.12, .3, .3, d, place(0, y, .3), .03)
    at = place(.28, .12, .8, .16) if ajar else place(z=.8)
    if ajar: box(.8, 1.85, .01, hole(), place(z=.8), 0)
    box(1.2, 2.25, .16, s, at, .05); box(.7, 1.7, .1, d, at @ place(z=.16), .06); ball(.22, s, at @ place(0, .62, .26) @ Matrix.Diagonal((1, 1.1, .6, 1))); box(.42, .95, .14, s, at @ place(0, -.15, .24), .07)


def skeleton(rnd, v, armour=False):
    b = paint((.72, .66, .5)); ball(.11, b, place(0, .78, .1)); ball(.05, paint((.05, .04, .03)), place(-.04, .72, .17), .5); ball(.05, paint((.05, .04, .03)), place(.05, .72, .17), .5)
    tube([(0, .66, .06), (.02, .3, .07), (0, 0, .06)], .028, b); tube([(-.16, .02, .06), (0, -.05, .09), (.16, .02, .06)], .045, b)
    for i in range(6): tube([(-.03, .56 - i * .06, .06), (-.17, .5 - i * .06, .13), (-.12, .44 - i * .06, .03)], .013, b); tube([(.03, .56 - i * .06, .06), (.17, .5 - i * .06, .13), (.12, .44 - i * .06, .03)], .013, b)
    k = .25 + .2 * v
    tube([(.14, 0, .05), (.2 + k * .3, -.42, .07), (.16, -.85, .04)], .025, b); tube([(-.14, 0, .05), (-.16, -.44, .06), (-.3 - k * .2, -.82, .04)], .025, b); tube([(.18, .58, .05), (.36, .32, .05), (.5, .5 - k, .04)], .02, b); tube([(-.18, .58, .05), (-.4, .36, .05), (-.34, .05, .04)], .02, b)
    if armour: sword((.55, .35, .05), (.15, -1, 0), .8, (.42, .35, .3)); lathe([(.26, 0), (.24, .06), (.0, .11)], IRON(), 24, place(-.6, .2)); ball(.14, IRON(), place(0, .84, .1), .7)


def skulls(rnd, v, n=16):
    b = [paint(c) for c in ((.72, .66, .5), (.6, .52, .38), (.78, .73, .6))]; hole = paint((.03, .025, .02))
    for x, y, i in heap(n, .13):
        z = max(.09, .34 - math.hypot(x, y) * .55); a = rnd.uniform(0, TAU); ball(.115, rnd.choice(b), place(x, y, z, a) @ Matrix.Diagonal((.85, 1.1, 1, 1)))
        for s in (-1, 1): ball(.03, hole, place(x + .085 * cos(a - pi / 2 + s * .42), y + .1 * sin(a - pi / 2 + s * .42), z + .045))
    for i in range(12): a, d = rnd.uniform(0, TAU), rnd.uniform(.3, .6); t = rnd.uniform(0, TAU); tube([(d * cos(a), d * sin(a), .03), (d * cos(a) + .28 * cos(t), d * sin(a) + .28 * sin(t), .04)], .02, rnd.choice(b))


def ribcage(rnd, v, L=5.0, H=2.0):
    b = mat(tex="worn_rock_natural_01", scale=1, tint=(1.4, 1.55, 1.55)); tube([(0, -L / 2 + L * t, .25 + .35 * sin(t * pi)) for t in np.linspace(0, 1, 24)], .14, b, [.4 + .7 * sin(t * pi) for t in np.linspace(0, 1, 24)])
    for i in range(9):
        t = .12 + i * .085; y, k = -L / 2 + L * t, sin(t * pi) * H * .62 + .2
        for s in (-1, 1):
            if rnd.random() < .12: continue
            tube([(s * .08, y, .5), (s * k * .8, y + .1, .55 + k * .55), (s * k * 1.08, y + .15, .35 + k * .35), (s * k * .85, y + .1, .02)], .075, b, [1, .95, .75, .3])
    ball(.45, b, place(0, L / 2 + .3, .35) @ Matrix.Diagonal((.75, 1.25, .8, 1)))
    for s in (-1, 1): tube([(s * .25, L / 2 + .1, .55), (s * .7, L / 2 - .2, .8), (s * .95, L / 2 + .3, .7)], .08, b, [1, .7, .1]); ball(.11, paint((.03, .025, .02)), place(s * .2, L / 2 + .5, .58))


def paper_money(rnd, v, c=((.82, .7, .35), (.85, .82, .74), (.75, .2, .12)), n=70, r=.9):
    for i in range(n): a, d = i * 2.4, r * math.sqrt((i + .5) / n); box(.13, .1, .003, CLOTH(rnd.choice(c)), place(d * cos(a), d * sin(a), rnd.uniform(.005, .05), rnd.uniform(0, TAU), rnd.uniform(-.4, .4), rnd.uniform(-.3, .3)), 0)


def tablets(rnd, v):
    for i in range(3): box(2.0, .32, .3 * (i + 1), red(), place(0, i * .32 - .32), .02)
    for i in range(3):
        for j in range(9): box(.13, .05, .3, dark(), place(-.86 + j * .215, i * .32 - .3, .3 * (i + 1)), .015); box(.07, .056, .2, gold(), place(-.86 + j * .215, i * .32 - .3, .3 * (i + 1) + .05), 0)
    lathe([(.08, 0), (.14, .08), (.12, .1), (.0, .06)], BRONZE(), 24, place(0, -.62, 0))


# ---- dungeon
def bars(rnd, v, L=1.5, h=2.2, frame=True, spikes=False, sill=False):
    i_ = IRON()
    if sill: [box(L / 12 - .02, .34, .16, stone(rnd.uniform(.75, .95), .1), place(-L / 2 + (i + .5) * L / 12), .02, .01, rnd) for i in range(12)]
    for i in range(int(L / .17)): x = -L / 2 + .085 + i * .17; tube([(x, 0, 0 if not spikes else .1), (x, 0, h)], .02, i_)
    for z in (.3, h * .55, h - .05): box(L, .09, .05, i_, place(0, 0, z), .008)
    if frame: box(L + .3, .34, .22, stone(.8, .1), place(z=h), .03); [box(.16, .34, h, stone(.8, .1), place(s * (L / 2 + .08)), .03) for s in (-1, 1)]


def cage(rnd, v, r=.6, h=1.7, square=False):
    i_ = IRON(); pts = [(x, y) for x, y, a in ring(16, r)] if not square else [(r * a, r * b) for a, b in [(-1, k / 3) for k in range(-3, 4)] + [(1, k / 3) for k in range(-3, 4)] + [(k / 3, -1) for k in range(-2, 3)] + [(k / 3, 1) for k in range(-2, 3)]]
    for x, y in pts: tube([(x, y, .06), (x, y, h * .85)] + ([(x * .5, y * .5, h * .97), (0, 0, h)] if not square else []), .018, i_)
    for z in (.06, h * .45, h * .85): tube([(k[0], k[1], z) for k in ([(r * cos(a), r * sin(a)) for a in np.linspace(0, TAU, 40)] if not square else [(-r, -r), (r, -r), (r, r), (-r, r), (-r, -r)])], .025, i_)
    (cyl(r, .05, wood(.7)) if not square else box(2 * r, 2 * r, .06, wood(.7), place(), .01))
    if square: [tube([(x, -r, h * .85), (x, r, h * .85)], .018, i_) for x in np.linspace(-r, r, 7)[1:-1]]
    else: tube([(.06 * cos(a), 0, h + .06 + .06 * sin(a)) for a in np.linspace(0, TAU, 14)], .014, i_)


def chain(pts, m, s=.06):
    pts = [Vector(p) for p in pts]
    for a, b in zip(pts, pts[1:]):
        n = max(1, int((b - a).length / (s * 1.35)))
        for i in range(n):
            p, d = a + (b - a) * (i + .5) / n, (b - a).normalized(); u = d.cross(Vector((0, 0, 1)) if i % 2 else Vector((.3, .2, .1))).normalized()
            tube([p + d * s * cos(t) + u * s * .55 * sin(t) for t in np.linspace(0, TAU, 12)], s * .17, m)


def chains(rnd, v, n=2):
    i_ = IRON()
    for k in range(n): a = k * 2.1 + v; chain([(rnd.uniform(-.1, .1), rnd.uniform(-.1, .1), .04)] + [((.18 + .12 * j) * cos(a + j * .75), (.18 + .12 * j) * sin(a + j * .75), .04) for j in range(5)], i_); q = a + 3.1; tube([(.72 * cos(q) + .09 * cos(t), .72 * sin(q) + .09 * sin(t), .05) for t in np.linspace(0, TAU, 20)], .024, i_)


def stocks(rnd, v):
    w = wood(.85)
    for s in (-1, 1): box(.16, .16, 1.35, w, place(s * .75), .02); box(.2, .7, .1, w, place(s * .75), .02)
    box(1.4, .14, .22, w, place(0, 0, .9), .015); box(1.4, .14, .22, w, place(0, 0, 1.13), .015)
    for x, r in ((0, .1), (-.4, .055), (.4, .055)): tube([(x, -.09, 1.12), (x, .09, 1.12)], r, paint((.02, .02, .02)))


def rack(rnd, v):
    w = wood(.8)
    for s in (-1, 1): box(.14, 2.4, .14, w, place(s * .5, 0, .6), .015); [box(.12, .12, .62, w, place(s * .5, y), .01) for y in (-1, 1)]
    for i in range(7): box(.95, .09, .05, w, place(0, -.75 + i * .25, .66), .01)
    for y in (-1.12, 1.12): tube([(-.62, y, .75), (.62, y, .75)], .09, w); [tube([(s * .62, y - .22, .75), (s * .62, y + .22, .75)], .02, IRON()) for s in (-1, 1)]; chain([(-.15, y * .95, .85), (-.15, y * .62, .74)], IRON()); chain([(.15, y * .95, .85), (.15, y * .62, .74)], IRON())


def pit(rnd, v, r=1.0, spikes=0, square=False, rim=True, fill=None):
    c = paint(fill) if fill else hole()
    if square: box(2 * r, 2 * r, .012, c, place(), 0)
    else: cyl(r, .012, c, None, 40)
    if rim:
        n = 18 if not square else 0
        for x, y, a in ring(n, r + .08): rock_block(.42, .26, .14, stone(rnd.uniform(.75, 1.05), .2), place(x, y, 0, a + pi / 2), rnd)
        if square: [box(2 * r + .36, .2, .12, stone(.9, .15), place(0, s * (r + .08)), .03) for s in (-1, 1)]; [box(.2, 2 * r + .3, .12, stone(.95, .15), place(s * (r + .08)), .03) for s in (-1, 1)]
    for x, y, i in heap(spikes, r * .82 / max(1, math.sqrt(spikes))): lathe([(.05, .012), (.0, .5)], IRON() if v % 2 else wood(), 10, place(x, y))


def trapdoor(rnd, v, open_=False):
    box(1.4, 1.4, .06, wood(.7), place(), .01); w = wood()
    if open_:
        box(1.16, 1.16, .015, hole(), place(z=.06), 0); [box(.08, 1.16, .08, w, place(x, 0, .0), .01) for x in (-.24, .24)]; [box(.5, .07, .05, w, place(0, -.45 + i * .3, .04), .01) for i in range(4)]
        for i in range(5): box(.22, 1.12, .05, w, place(.72 + .05, 0, .1 + i * .0) @ place(i * .06, 0, i * .22, 0, 0, -1.2), .008)
    else:
        for i in range(5): box(.215, 1.1, .05, w, place(-.45 + i * .225, 0, .06), .008)
        for y in (-.35, .35): box(1.1, .1, .02, IRON(), place(0, y, .11), .005)
        tube([(.42 + .08 * cos(t), .08 * sin(t), .13) for t in np.linspace(0, TAU, 18)], .014, IRON())


def grate(rnd, v, r=.62):
    box(2 * r + .24, 2 * r + .24, .06, stone(.8, .1), place(), .02); box(2 * r, 2 * r, .01, hole(), place(z=.06), 0)
    for i in range(7): o = -r + .09 + i * (2 * r - .18) / 6; box(.05, 2 * r, .04, IRON(), place(o, 0, .065), .008); box(2 * r, .05, .03, IRON(), place(0, o, .07), .008)


def lever(rnd, v):
    box(.5, .5, .5, stone(.9, .1), place(), .04); box(.3, .08, .06, IRON(), place(z=.5), .01); tube([(0, 0, .5), (.28, 0, 1.05)], .028, IRON()); ball(.06, paint((.6, .08, .05), .4), place(.29, 0, 1.08))


def plate(rnd, v, c=None):
    box(1.3, 1.3, .03, paint((.05, .05, .05)), place(), 0); box(1.2, 1.2, .07, stone(1.1, .1), place(), .025)
    for r in (.36, .2): tube([(r * cos(a), r * sin(a), .072) for a in np.linspace(0, TAU, 5 if r > .3 else 24)], .016, glow(c) if c else paint((.12, .13, .14)))


def altar(rnd, v, blood=True, c=(.35, .012, .012), cloth=None):
    s = stone(.8, .15); box(2.1, 1.1, .2, s, place(), .04); box(1.6, .8, .6, stone(.65, .1), place(z=.2), .04); box(1.9, 1.0, .16, s, place(z=.8), .05)
    if cloth: sheet(lambda u, t: ((u - .5) * .8, (t - .5) * 1.35, .975 - max(0, abs(t - .5) - .36) * 2.6), 40, 60, lambda u, t: tuple(q * (.8 + .3 * (abs(u - .5) < .4)) for q in cloth))
    if blood:
        m = mat(color=c, rough=.08)
        for i in range(12): a = rnd.uniform(0, TAU); lathe([(.0, 0), (rnd.uniform(.05, .3), .003), (.0, .006)], m, 26, place(rnd.uniform(-.5, .5), rnd.uniform(-.25, .25), .962))
        for i in range(5): x = rnd.uniform(-.6, .6); tube([(x, -.45, .965), (x, -.52, .9), (x, -.53, .5)], .018, m)
        sword((.45, .1, .99), (-1, -.4, 0), .42)
    for sx in (-1, 1): cyl(.05, .24, CLOTH((.5, .06, .05)), place(sx * .78, .3, .96)); ball(.03, glow((1, .6, .2), 1), place(sx * .78, .3, 1.24), 1.6)


def cauldron(rnd, v, brew=(.2, .75, .15)):
    i_ = IRON(); lathe([(.0, .2), (.35, .24), (.52, .5), (.5, .8), (.42, .9), (.48, .96), (.4, .96), (.37, .8)], i_, 40); cyl(.4, .84, glow(brew, .35))
    for x, y, i in heap(7, .13): ball(.05 + .02 * (i % 3), glow(tuple(min(1, q * 1.4) for q in brew), .4), place(x, y, .84), .5)
    for x, y, a in ring(3, .4): tube([(x * .8, y * .8, .35), (x * 1.15, y * 1.15, 0)], .045, i_)
    for i in range(9): a = i * .7; tube([(.1 * cos(a), .1 * sin(a), .05), (.62 * cos(a), .62 * sin(a), .04)], .05, bark(.5))
    for x, y, i in heap(9, .14): ball(.05, glow((1, .3, .05), .8), place(x, y, .06))


def stack(rnd, v, kind="crate", n=(3, 2, 1)):
    z = 0
    for lv, k in enumerate(n):
        for i in range(k):
            x = (i - (k - 1) / 2) * .82 + rnd.uniform(-.04, .04); y = rnd.uniform(-.06, .06) + (.42 if kind == "crate" and lv == 0 and i % 2 else 0)
            if kind == "crate":
                s = .74; at = place(x, y, z, rnd.uniform(-.15, .15)); box(s, s, s, wood(rnd.uniform(.85, 1.2)), at, .01)
                for q in (-1, 1): [box(s + .03, .09, .05, dark(), at @ place(0, q * (s / 2 - .04), zz), .008) for zz in (0, s - .04)]; box(.09, s, .05, dark(), at @ place(q * (s / 2 - .04), 0, s - .02), .008)
            elif kind == "barrel":
                at = place(x, 0, z + .36, 0, pi / 2); lathe([(.0, -.5), (.27, -.5), (.35, -.2), (.36, 0), (.35, .2), (.27, .5), (.0, .47)], wood(rnd.uniform(.85, 1.15)), 30, at)
                for q in (-.36, -.14, .14, .36): lathe([(.33 - abs(q) * .06, q - .025), (.365 - abs(q) * .1, q - .025), (.365 - abs(q) * .1, q + .025), (.33 - abs(q) * .06, q + .025)], IRON(), 30, at)
            elif kind == "jar":
                c = ((.3, .13, .07), (.12, .1, .08), (.34, .24, .14))[(i + lv + v) % 3]; at = place(x * .62, y * 2, z * .8); lathe([(.0, 0), (.14, 0), (.24, .2), (.23, .36), (.12, .46), (.13, .5), (.0, .5)], clay(c), 28, at); lathe([(.15, .46), (.14, .53), (.0, .56)], CLOTH((.55, .08, .05)), 20, at)
        z += .74 if kind == "crate" else .6 if kind == "barrel" else .56


def bottle_rack(rnd, v):
    w = wood(.85); [box(.06, .45, 1.7, w, place(x), .01) for x in (-.8, 0, .8)]
    for z in np.linspace(.1, 1.6, 6):
        box(1.62, .42, .03, w, place(0, 0, z), .005)
        for i in range(9): c = rnd.choice(((.05, .14, .06), (.2, .04, .05), (.1, .08, .05))); tube([(-.72 + i * .18, .15, z + .07), (-.72 + i * .18, -.12, z + .07), (-.72 + i * .18, -.16, z + .07), (-.72 + i * .18, -.3, z + .07)], .052, paint(c, .15), [1, 1, .4, .4])


def armour_stand(rnd, v, c=(.45, .07, .05)):
    w = wood(); post(0, 0, 1.6, .04, w); box(.6, .5, .06, w, place(), .01); m, t = paint(c, .4), gold()
    for i in range(5): lathe([(.24 + i * .035, 1.4 - i * .16), (.27 + i * .035, 1.24 - i * .16)], m if i % 2 == 0 else IRON(), 26, place() @ Matrix.Diagonal((1.15, .75, 1, 1)))
    for s in (-1, 1): [box(.3 - .03 * k, .3, .03, m, place(s * (.3 + .1 * k), 0, 1.42 - .1 * k, 0, 0, s * .5), .012) for k in range(3)]
    ball(.15, IRON(), place(0, 0, 1.72)); lathe([(.24, 1.66), (.15, 1.76)], m, 26); lathe([(.02, 1.85), (.03, 2.0), (.0, 2.05)], t, 10); ball(.05, CLOTH((.7, .08, .05)), place(0, 0, 2.02), 2)


def web(rnd, v, r=1.1, corner=False):
    m = paint((.75, .76, .76), .4); A = np.linspace(0, pi / 2, 7) if corner else [TAU * i / 13 + rnd.uniform(-.1, .1) for i in range(13)]; o = Vector((-r / 2, -r / 2, 0)) if corner else Vector((0, 0, 0)); R = [r * rnd.uniform(.85, 1.1) * (1.25 if corner else 1) for _ in A]
    P = lambda i, k: o + Vector((cos(A[i]) * R[i] * k, sin(A[i]) * R[i] * k, .05 + .15 * k))
    for i in range(len(A)): tube([P(i, 0), P(i, 1)], .006, m)
    for k in np.linspace(.12, .95, 11):
        for i in range(len(A) - (1 if corner else 0)): j = (i + 1) % len(A); a, b = P(i, k), P(j, k); tube([a, (a + b) / 2 * .97 + o * .03, b], .004, m)


def eggs(rnd, v, c=(.62, .6, .48), n=11):
    for x, y, i in heap(n, .2): k = rnd.uniform(.8, 1.2); lathe([(.0, 0), (.13 * k, .06 * k), (.17 * k, .2 * k), (.12 * k, .36 * k), (.0, .43 * k)], mat(tex="marble_01", scale=1, tint=c, rough=.3), 20, place(x, y, 0, 0, rnd.uniform(-.25, .25), rnd.uniform(-.25, .25)))
    web(rnd, v, .9)


def broken(rnd, v, kind="table"):
    w = wood(.9)
    if kind == "table":
        box(.9, .85, .06, w, place(-.35, 0, .16, .2, 0, .3), .01); box(.75, .8, .06, w, place(.5, .1, .1, -.3, .2, -.12), .01)
        for i in range(4): a = i * 1.7; tube([(.8 * cos(a), .6 * sin(a), .05), (.8 * cos(a) + .5 * cos(a * 3), .6 * sin(a) + .5 * sin(a * 3), .06)], .04, w)
    elif kind == "chair":
        box(.45, .45, .05, w, place(0, 0, .1, .4, .2), .01); [tube([(rnd.uniform(-.4, .4), rnd.uniform(-.4, .4), .03), (rnd.uniform(-.5, .5), rnd.uniform(-.5, .5), .05)], .025, w) for i in range(6)]
    elif kind == "wheel":
        wheel_at(0, 0, .1, .62, w)
    elif kind in ("crate", "boards"):
        for i in range(9 if kind == "crate" else 14): box(rnd.uniform(.45, .8) * (1 if kind == "crate" else 1.6), .13, .035, w if i % 3 else dark(), place(rnd.uniform(-.3, .3) * (1 if kind == "crate" else 2.2), rnd.uniform(-.3, .3), .03 + i * .018, rnd.uniform(-1.5, 1.5) if kind == "crate" else rnd.uniform(-.7, .7), rnd.uniform(-.12, .12), rnd.uniform(-.1, .1)), .006)
    elif kind == "barrel":
        for i in range(11): a = i * .9; box(.62, .11, .03, w if i % 4 else dark(), place(.24 * cos(a) * (i % 3), .2 * sin(a) * (i % 2 + .4), .03 + i * .014, a * 1.3 + .4, rnd.uniform(-.2, .2)), .012)
        for x, y, r in ((.18, .1, .3), (-.24, -.12, .27)): tube([(x + r * cos(TAU * k / 28), y + r * sin(TAU * k / 28), .2 + .05 * sin(TAU * k / 28)) for k in range(29)], .018, IRON())
    for i in range(12): box(rnd.uniform(.1, .3), .04, .02, w, place(rnd.uniform(-.8, .8), rnd.uniform(-.6, .6), 0, rnd.uniform(0, 6)), 0)


def fallen_cloth(rnd, v, looks=(((.60, .50, .35), (.5, .08, .05)), ((.42, .45, .40), (.1, .2, .32)), ((.66, .56, .42), (.42, .3, .08))), W=3.9, D=3.3, stripes=0):
    """A tent or an awning that came down: cloth in folds over its poles and what stood below."""
    a, b = looks[v % len(looks)]; q = [(rnd.uniform(-.36, .36) * W, rnd.uniform(-.3, .3) * D, rnd.uniform(.3, .55), rnd.uniform(.16, .5)) for i in range(7)]; p = rnd.uniform(0, 6)
    fold = lambda x, y: (abs(sin(2.6 * x + 2.4 * sin(1.7 * y + p) + p)) + abs(sin(3.4 * y + 2.1 * sin(2.1 * x + p * 2)))) / 2
    def spot(u, t):
        a_, r = (u - .5) * 2, (t - .5) * 2; pull = 1 - .2 * abs(sin(2.5 * a_ + p)) * r * r - .1 * abs(sin(5 * a_ + p)); side = 1 - .2 * abs(sin(2.2 * r + p * 3)) * a_ * a_
        return a_ * W / 2 * side + .12 * sin(5 * r + p), r * D / 2 * pull + .1 * sin(4 * a_ + p * 2)
    def f(u, t):
        x, y = spot(u, t); edge = min(1, 9 * min(u, 1 - u, t, 1 - t))
        return x, y, .03 + edge * (.24 * fold(x, y) + sum(h * math.exp(-((x - m) ** 2 + (y - n) ** 2) / r ** 2) for m, n, r, h in q))
    sheet(f, 170, 140, lambda u, t: tuple(c * (.55 + .5 * fold(*spot(u, t)) ** .7) for c in ((a if int(u * stripes) % 2 else b) if stripes else b if min(u, 1 - u, t, 1 - t) < .045 else a)))
    for i in range(5): x, y, t = rnd.uniform(-.5, .5) * W, rnd.uniform(-.5, .5) * D, rnd.uniform(0, 3); tube([(x, y, .1), (x + 1.3 * cos(t), y + 1.3 * sin(t), rnd.uniform(.3, .62))], .045, wood())


def wheel_at(x, y, z, r, m, at=None):
    at = at or place(x, y, z)
    t = lambda pts, k: [at @ Vector(p) for p in pts]
    tube(t([(r * cos(a), r * sin(a), 0) for a in np.linspace(0, TAU, 40)], 0), .05, m); cyl(.1, .16, m, at @ place(z=-.08), 18)
    for i in range(10): a = TAU * i / 10; tube(t([(0, 0, 0), (r * cos(a), r * sin(a), 0)], 0), .025, m)


# ---- cave, volcano, ice
def spikes(rnd, v, n=11, h=1.4, r=.2, m=None, spread=.3, sides=9, lean=.12):
    for x, y, i in heap(n, spread):
        k = h * rnd.uniform(.5, 1.1) * (1.15 - .05 * i); q = r * rnd.uniform(.7, 1.2); a = rnd.uniform(0, TAU)
        mm = m or stone(rnd.uniform(.6, .9), .1)
        lathe([(q * 1.5, 0), (q, k * .18), (q * .72, k * .45), (q * .4, k * .75), (.0, k)], mm, sides, place(x, y, 0, a, rnd.uniform(-lean, lean) + lean * y, rnd.uniform(-lean, lean) + lean * x), smooth=sides > 8, flute=.12 if sides > 8 else 0)


def stalagmites(rnd, v): spikes(rnd, v, 9 + 3 * v, 1.5, .2)
def ice_spikes(rnd, v): spikes(rnd, v, 11, 1.7, .16, mat(tex="marble_01", scale=.5, tint=(.62, .86, 1.05), rough=.08), .22, 6, .35)
def obsidian(rnd, v): spikes(rnd, v, 10, 1.4, .18, mat(color=(.022, .02, .028), rough=.12), .22, 5, .4)
def big_crystal(rnd, v, c=(.3, .7, 1.0)):
    a, b = mat(tex="marble_01", scale=.5, tint=c, rough=.1), glow(c, .45)
    for x, y, i in heap(13, .26): h = 2.2 * rnd.uniform(.5, 1.1) * (1.1 - .05 * i); lathe([(.2, 0), (.24, h * .72), (.0, h)], b if i % 3 == 0 else a, 6, place(x, y, 0, i, -.35 * y, .35 * x), smooth=False)
    for x, y, a_ in ring(12, .95): rock_block(.4, .3, .22, stone(.7, .1), place(x, y, 0, a_), rnd)


def toadstools(rnd, v, c=(.5, .08, .05), spots=(.85, .8, .7), lit=False, n=6, k=1.0):
    for x, y, i in heap(n, .24 * k):
        h, r = k * rnd.uniform(.3, .9) * (1.1 - .08 * i), k * rnd.uniform(.16, .34); cap = glow(c, .5) if lit else mat(color=c, rough=.4)
        tube([(x, y, 0), (x * 1.08, y * 1.08, h)], .05 * k, CLOTH((.72, .66, .52))); at = place(x * 1.08, y * 1.08, h, 0, rnd.uniform(-.15, .15), rnd.uniform(-.15, .15)); lathe([(r, 0), (r * .96, r * .16), (r * .7, r * .42), (r * .3, r * .56), (.0, r * .6)], cap, 30, at)
        if spots:
            for j in range(9): a, d = j * 2.4, r * .8 * math.sqrt((j + .5) / 9); ball(r * .07, CLOTH(spots), at @ place(d * cos(a), d * sin(a), r * .6 * (1 - (d / r) ** 2) ** .8), .5)


def ore(rnd, v, c=(.8, .55, .15), metal=.8, n=30):
    for x, y, i in heap(n, .13): z = max(0, .35 - math.hypot(x, y) * .5); rock_block(.3, .24, .2, paint(c, .3, metal) if i % 4 == 0 else stone(rnd.uniform(.45, .75), 0), place(x, y, z, i, rnd.uniform(-.4, .4)), rnd)


def rails(rnd, v, L=3.05):
    for i in range(7): box(.16, 1.0, .07, wood(.7), place(-L / 2 + (i + .5) * L / 7), .01)
    for y in (-.32, .32): box(L, .06, .09, IRON(), place(0, y, .07), .005)


def mine_cart(rnd, v, full=True):
    i_ = IRON(); V = [(x * .75, y * .45, .35) for x in (-1, 1) for y in (-1, 1)] + [(x * .95, y * .6, 1.0) for x in (-1, 1) for y in (-1, 1)]
    add(V, [(0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5), (0, 2, 3, 1)], wood(.8)); [box(.06, 1.26, .66, i_, place(x, 0, .36, 0, 0, x * .3), .01) for x in (-.8, .8)]
    tube([(-.95, -.6, 1.0), (.95, -.6, 1.0), (.95, .6, 1.0), (-.95, .6, 1.0), (-.95, -.6, 1.0)], .035, i_); [wheel_at(0, 0, 0, .2, i_, place(x, y, .2, 0, pi / 2)) for x in (-.5, .5) for y in (-.36, .36)]
    if full: [rock_block(.32, .28, .24, paint((.7, .5, .15), .3, .8) if i % 5 == 0 else stone(rnd.uniform(.5, .8), 0), place(x * 1.3, y * .8, .85 - math.hypot(x, y) * .15, i), rnd) for x, y, i in heap(20, .14)]
    else: box(1.7, 1.0, .01, paint((.03, .03, .03)), place(z=.6), 0)


def timber_frame(rnd, v, W=3.0):
    b = bark(.9); [post(s * W / 2, 0, 2.4, .14, b, 0, s * W / 2 * .93) for s in (-1, 1)]; tube([(-W / 2 - .2, 0, 2.5), (W / 2 + .2, 0, 2.5)], .16, b); [tube([(s * W / 2 * .95, 0, 1.7), (s * W / 2 * .6, 0, 2.4)], .08, b) for s in (-1, 1)]


def vent(rnd, v, c=(1.0, .28, .03), r=.75):
    for x, y, a in ring(15, r): rock_block(.46, .36, rnd.uniform(.25, .5), mat(tex="worn_rock_natural_01", scale=.8, tint=(.22, .2, .2)), place(x, y, 0, a), rnd)
    for x, y, a in ring(11, r * .72, .2): rock_block(.36, .28, .3, mat(tex="worn_rock_natural_01", scale=.8, tint=(.3, .22, .2)), place(x, y, 0, a), rnd)
    cyl(r * .85, .16, glow(c, 1.0)); [lathe([(.0, 0), (.13, .02), (.0, .05)], paint((.05, .03, .03)), 9, place(x, y, .16)) for x, y, i in heap(9, .15)]


def boulders(rnd, v, t=(.7, .8, .9), n=9, k=1.0, moss=.35):
    for x, y, i in heap(n, .5 * k): q = k * rnd.uniform(.6, 1.15) * (1.2 - .07 * i); rock_block(q, q * .8, q * .62, mat(tex="worn_rock_natural_01", scale=rnd.uniform(.5, .8), tint=tuple(c * rnd.uniform(.85, 1.1) for c in t), moss=moss), place(x, y, 0, i), rnd)


def mound(rnd, v, c=(.85, .9, .98), r=1.2, h=.5, rough=.8, bits=0):
    n = 90; y, x = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]; d = np.hypot(x, y); z = np.clip(1 - d ** 2 * 1.15, 0, 1) ** 1.4 * h * (.8 + .5 * soft_noise((n, n), 5, 3 + v)) ; keep = z > .012
    P = [(x[j, i] * r, y[j, i] * r, z[j, i]) for j in range(n) for i in range(n)]; F = [(j * n + i, j * n + i + 1, j * n + n + i + 1, j * n + n + i) for j in range(n - 1) for i in range(n - 1) if keep[j, i] and keep[j + 1, i + 1] and keep[j, i + 1] and keep[j + 1, i]]
    k = soft_noise((n, n), 14, 9 + v); add(P, F, mat(attr=True, rough=rough), np.array([tuple(q * (.85 + .3 * k[j, i]) for q in c) for j in range(n) for i in range(n)]), smooth=True)
    for x_, y_, i in heap(bits, .22): rock_block(.16, .13, .1, stone(.7, 0), place(x_, y_, h * .5, i), rnd)


def snowman(rnd, v):
    s = paint((.85, .9, .97), .7); [ball(r, s, place(0, 0, z)) for r, z in ((.5, .42), (.36, 1.05), (.24, 1.55))]; [tube([(q * .3, 0, 1.15), (q * .8, -.05, 1.35), (q * .95, .1, 1.5)], .02, bark()) for q in (-1, 1)]
    lathe([(.04, 0), (.0, .26)], CLOTH((.85, .35, .05)), 10, place(0, -.2, 1.55, 0, pi / 2)); lathe([(.32, 1.68), (.3, 1.71), (.18, 1.72), (.16, 1.95), (.0, 1.96)], mat(tex="thatch_roof_angled", scale=1.5, tint=(3.0, 2.3, 1.15)), 26); tube([(.27 * cos(a), .27 * sin(a), 1.32) for a in np.linspace(0, TAU, 24)], .05, CLOTH((.6, .07, .05)))


def ice_pillar(rnd, v, c=(.62, .86, 1.05)): lathe([(.62, 0), (.44, .3), (.3, .9), (.27, 1.6), (.34, 2.3), (.5, 2.9), (.0, 3.0)], mat(tex="marble_01", scale=.5, tint=c, rough=.08), 14, flute=.2); spikes(rnd, v, 7, .7, .1, mat(tex="marble_01", scale=.5, tint=c, rough=.08), .28, 6, .3)


def sled(rnd, v):
    w = wood(); [tube([(s * .35, -1.0, .35), (s * .35, -.85, .08), (s * .35, .0, .04), (s * .35, 1.0, .05)], .035, w) for s in (-1, 1)]; [box(.78, .14, .04, w, place(0, -.7 + i * .2, .26), .01) for i in range(9)]
    [tube([(s * .35, y, .05), (s * .35, y, .28)], .025, w) for s in (-1, 1) for y in (-.6, .1, .8)]; sacks_at = heap(4, .22); [ball(.24, CLOTH(((.45, .32, .18), (.3, .2, .14), (.5, .4, .28))[i % 3]), place(x, .35 + y, .42), .7) for x, y, i in sacks_at]; tube([(-.3, -1.0, .33), (0, -1.7, .1), (.3, -1.0, .33)], .015, rope())


# ---- marsh, coast, harbour, ship
def lily_pads(rnd, v, n=12, flowers=3, r=1.0):
    for i in range(n):
        a, d, k = i * 2.4, r * math.sqrt((i + .5) / n), rnd.uniform(.13, .27); c = (.10 * rnd.uniform(.8, 1.4), .24 * rnd.uniform(.8, 1.25), .06); cut = rnd.uniform(0, TAU); q = [(0, 0, .02)] + [(k * cos(cut + t), k * sin(cut + t), .02 + .012 * sin(t * 5)) for t in np.linspace(.22, TAU - .22, 28)]
        add(q, [(0, j, j + 1) for j in range(1, 28)], mat(color=c, rough=.35), at=place(d * cos(a), d * sin(a)))
        if i % max(1, n // max(1, flowers)) == 1:
            for j in range(16): t, L = j * 2.4, .05 + .06 * (j / 16); lathe([(.0, 0), (.028, .05), (.0, .12)], CLOTH((.85, .55 + .02 * j, .66)), 8, place(d * cos(a) + L * cos(t), d * sin(a) + L * sin(t), .04, t, 0, .9 * j / 16))


def pier(rnd, v, L=6.1, W=1.52, broken_=False):
    n = int(L / .25)
    for i in range(n):
        if broken_ and rnd.random() < .28: continue
        box(.225, W + rnd.uniform(-.1, .06), .05, wood(rnd.uniform(.8, 1.2)), place(-L / 2 + (i + .5) * L / n, rnd.uniform(-.03, .03), .5, rnd.uniform(-.03, .03) * (4 if broken_ else 1)), .008)
    for s in (-1, 1): box(L, .1, .1, dark(), place(0, s * W * .4, .4), .01); [cyl(.1, rnd.uniform(.8, 1.05), bark(.8), place(x, s * (W / 2 + .04))) for x in np.linspace(-L / 2 + .2, L / 2 - .2, 4)]


def moorings(rnd, v, n=3):
    for x, y, i in heap(n, .42): h = rnd.uniform(.8, 1.3); cyl(.15, h, bark(.8), place(x, y)); [tube([(x + (.17 + .01 * j) * cos(a), y + (.17 + .01 * j) * sin(a), h * .7 + j * .05) for a in np.linspace(0, TAU, 20)], .022, rope()) for j in range(3)]


def net(rnd, v, r=.95):
    m = rope(); H = lambda x, y: .06 + .24 * math.exp(-(x * x + y * y) * 2.2) + .06 * sin(x * 9) * sin(y * 8 + 1)
    for i in range(24):
        for s in (0, 1):
            o = (i - 11.5) / 12 * r; L = math.sqrt(max(0, r * r - o * o)); P = [((t if s else o + .06 * sin(t * 9)), (o + .06 * sin(t * 7) if s else t)) for t in np.linspace(-L, L, 24)]; tube([(x, y, H(x, y)) for x, y in P], .009, m)
    [ball(.07, CLOTH((.6, .3, .1)), place(r * .9 * cos(i * .9), r * .9 * sin(i * .9), .09)) for i in range(7)]


def fish(p, a, k=1.0, c=(.42, .48, .52)):
    at = place(*p, a); ball(.09 * k, paint(c, .2, .3), at @ Matrix.Diagonal((2.1, .75, .55, 1))); add([(-.16 * k, 0, .01), (-.3 * k, .08 * k, .01), (-.26 * k, 0, .012), (-.3 * k, -.08 * k, .01)], [(0, 1, 2), (0, 2, 3)], paint(tuple(q * .8 for q in c), .3), at=at)


def fish_rack(rnd, v):
    w = wood(); [tube([(x, s * .5, 0), (x, 0, 1.6)], .035, w) for x in (-1, 1) for s in (-1, 1)]
    for y, z in ((0, 1.6), (-.3, .95), (.3, .95)): tube([(-1.15, y, z), (1.15, y, z)], .025, w); [fish((x, y - .02, z - .12), pi / 2 + rnd.uniform(-.2, .2), 1.0) for x in np.linspace(-.9, .9, 10)]


def basket_of(rnd, v, c=((.7, .08, .05),), r=.4, n=30, size=.075, kind="ball"):
    b = mat(tex="bamboo_wall", scale=1.5, tint=(.9, .75, .5)); lathe([(r * .75, 0), (r, .28), (r * 1.05, .33), (r * .96, .33), (r * .9, .26)], b, 36); cyl(r * .93, .24, dark())
    for x, y, i in heap(n, r * .8 / math.sqrt(n)):
        z = .26 + .12 * (1 - (math.hypot(x, y) / r) ** 2)
        if kind == "ball": ball(size, CLOTH(rnd.choice(c)), place(x, y, z))
        elif kind == "fish": fish((x, y, z), rnd.uniform(0, TAU), .8)
        else: tube([(x - size * cos(i), y - size * sin(i), z), (x + size * cos(i), y + size * sin(i), z + .03)], size * .35, CLOTH(rnd.choice(c)))


def anchor(rnd, v):
    i_ = IRON(); tube([(0, -.7, .1), (0, .75, .12)], .06, i_); tube([(.62 * cos(a), -.2 + .55 * sin(a) - .0, .1) for a in np.linspace(pi * 1.02, TAU * .99, 20)], .06, i_, [.4] + [1] * 18 + [.4]); tube([(-.35, .55, .12), (.35, .55, .12)], .045, wood(.7)); tube([(.12 * cos(t), .87 + .12 * sin(t), .12) for t in np.linspace(0, TAU, 20)], .025, i_); chain([(0, 1.0, .08), (.3, 1.2, .06), (.7, 1.0, .06), (.8, .5, .06)], i_, .08)


def traps(rnd, v):
    b = mat(tex="bamboo_wall", scale=1.5, tint=(.85, .7, .45))
    for x, y, i in heap(4, .42):
        at = place(x, y, .0 if i < 3 else .42, i)
        for z in (0, .2, .4): tube([at @ Vector((.3 * cos(a), .3 * sin(a), z)) for a in np.linspace(0, TAU, 22)], .016, b)
        for k in range(12): a = TAU * k / 12; tube([at @ Vector((.3 * cos(a), .3 * sin(a), 0)), at @ Vector((.3 * cos(a), .3 * sin(a), .4)), at @ Vector((.1 * cos(a), .1 * sin(a), .42))], .011, b)


def sampan(rnd, v, canopy=True, L=5.2, W=1.7):
    boat(rnd, v, L, W)
    if canopy:
        sheet(lambda u, t: ((u - .5) * 2.0, W * .5 * cos(t * pi), .55 + 1.05 * sin(t * pi) ** .7), 50, 30, lambda u, t: (1, 1, 1), mat(tex="bamboo_wall", scale=1.0, tint=(.85, .68, .42))); [tube([((k - .5) * 2.0, W * .51 * cos(t), .56 + 1.06 * sin(t) ** .7) for t in np.linspace(0, pi, 20)], .025, wood()) for k in (0, .33, .66, 1)]


def junk(rnd, v, L=13.5, W=3.8, sails=True, sail=(.52, .2, .1)):
    w = [mat(tex="weathered_planks", scale=.5, tint=t) for t in ((.8, .6, .46), (.62, .46, .36))]; half = lambda t: W / 2 * min(1, (.35 + 3.2 * t)) * min(1, (.55 + 2.4 * (1 - t))); up = lambda t: 1.5 + 1.3 * abs(2 * t - 1) ** 3
    T = np.linspace(0, 1, 40)
    for s in (-1, 1):
        for k in range(6): tube([(-L / 2 + L * t, s * half(t) * (1 - k * .05), up(t) + .35 - k * .2) for t in T], .12, w[k % 2])
    V = [(-L / 2 + L * t, s * half(t) * .94, up(t) - .1) for t in T for s in (-1, 1)]; add(V, [(2 * i, 2 * i + 2, 2 * i + 3, 2 * i + 1) for i in range(39)], w[1])
    for i in range(46): t = (i + .5) / 46; box(L / 46 - .02, half(t) * 1.86, .05, wood(rnd.uniform(.85, 1.15)), place(-L / 2 + L * t, 0, up(t) - .1), .006)
    box(2.4, W * .74, 1.5, mat(tex="weathered_planks", scale=.6, tint=(.7, .42, .3)), place(L * .33, 0, 1.75), .04); planks(2.8, W * .86, 3.25, rnd, along="y", at=(L * .33, 0)); box(1.3, 1.1, .16, dark(), place(-L * .12, 0, 1.45), .02)
    for x, h, b in ((-L * .27, 7.0, 3.2), (L * .05, 8.6, 4.2)):
        tube([(x, 0, 1.2), (x, 0, h)], .15, w[1], [1, .6])
        if sails:
            sheet(lambda u, t, x=x, h=h, b=b: (x + .2 + .5 * sin(u * pi) * (1 - .4 * t) + (t - .5) * .5, (u - .42) * b * (1 - .25 * t), 2.4 + t * (h - 3.0)), 40, 30, lambda u, t: tuple(q * (.75 + .35 * (int(t * 7) % 2)) for q in sail)); [tube([(x + .25 + (q - .5) * .5, -.42 * b * (1 - .25 * q), 2.4 + q * (h - 3.0)), (x + .7 * (1 - .4 * q) + (q - .5) * .5, .08 * b, 2.4 + q * (h - 3.0)), (x + .25 + (q - .5) * .5, .58 * b * (1 - .25 * q), 2.4 + q * (h - 3.0))], .04, w[0]) for q in np.linspace(0, 1, 7)]


def raft(rnd, v, L=3.0, n=8):
    for i in range(n): y = (i - (n - 1) / 2) * .23; tube([(-L / 2 + rnd.uniform(-.15, .15), y, .13), (L / 2 + rnd.uniform(-.15, .15), y, .13)], .115, bark(rnd.uniform(.8, 1.1)))
    for x in (-L * .33, L * .33): tube([(x, -n * .115, .26), (x, n * .115, .26)], .05, bark(.7)); [tube([(x - .08, (i - (n - 1) / 2) * .23, .3), (x + .08, (i - (n - 1) / 2) * .23, .3)], .02, rope()) for i in range(n)]


def crane(rnd, v):
    w = wood(); box(1.5, 1.5, .25, wood(.8), place(), .03); post(0, 0, 3.4, .14, w); tube([(-.9, 0, 2.2), (2.4, 0, 3.7)], .1, w); tube([(0, 0, 3.4), (2.3, 0, 3.7)], .02, rope()); tube([(2.35, 0, 3.65), (2.35, 0, 1.0)], .02, rope()); box(.7, .7, .6, wood(1.1), place(2.35, 0, .4), .01); wheel_at(0, 0, 0, .55, w, place(-.35, 0, 1.2, 0, pi / 2)); [tube([(.7 * a, .7 * b, .2), (0, 0, 1.6)], .06, w) for a in (-1, 1) for b in (-1, 1)]


def mast(rnd, v): cyl(.24, 5.0, wood(.9), None, 28, .16); lathe([(.4, 0), (.4, .12), (.27, .2)], dark(), 24); tube([(-.15, -1.7, 4.0), (.0, 1.7, 4.0)], .07, wood()); [tube([(0, 0, 4.6), (1.0 * a, 1.2 * b, 0)], .014, rope()) for a in (-1, 1) for b in (-1, 1)]; [tube([(.27 * cos(a), .27 * sin(a), .8 + a * .01) for a in np.linspace(0, 40, 160)], .02, rope())]


def ship_wheel(rnd, v):
    w = wood(); box(.5, .5, .8, w, place(), .03); at = place(0, -.32, 1.15) @ Matrix.Rotation(1.15, 4, "X"); wheel_at(0, 0, 0, .55, w, at); [tube([at @ Vector((.5 * cos(a), .5 * sin(a), 0)), at @ Vector((.78 * cos(a), .78 * sin(a), 0))], .025, w) for a in np.linspace(0, TAU, 9)[:-1]]


def capstan(rnd, v): lathe([(.55, 0), (.55, .1), (.28, .2), (.22, .5), (.3, .8), (.42, .86), (.42, 1.02), (.0, 1.05)], wood(.9), 30, flute=.05); [tube([(.3 * cos(a), .3 * sin(a), .94), (1.15 * cos(a), 1.15 * sin(a), .94)], .035, wood()) for a in np.linspace(0, TAU, 7)[:-1]]; [tube([(.27 * cos(a), .27 * sin(a), .3 + a * .012) for a in np.linspace(0, 25, 100)], .028, rope())]


def hatch(rnd, v): box(1.5, 1.5, .22, wood(.8), place(), .03); box(1.25, 1.25, .01, hole(), place(z=.22), 0); [box(.07, 1.25, .05, wood(), place(o, 0, .2), .006) for o in np.linspace(-.52, .52, 7)]; [box(1.25, .07, .04, wood(), place(0, o, .215), .006) for o in np.linspace(-.52, .52, 7)]


def hammock(rnd, v): [post(s * 1.35, 0, 1.6, .06, wood()) for s in (-1, 1)]; sheet(lambda u, t: ((u - .5) * 2.1, (t - .5) * .8 * sin(u * pi) ** .5, .75 + .65 * (2 * u - 1) ** 2 - .12 * sin(t * pi)), 50, 20, lambda u, t: (.6, .52, .38) if int(t * 9) % 2 else (.35, .42, .45)); [tube([(s * 1.05, 0, 1.3), (s * 1.35, 0, 1.5)], .02, rope()) for s in (-1, 1)]


def driftwood(rnd, v): m = mat(tex="chinese_cedar_bark", scale=.8, tint=(1.3, 1.25, 1.15)); tube([(-1.1, -.1, .12), (-.4, .1, .16), (.4, .0, .14), (1.1, .2, .2)], .12, m, [.4, 1, .9, .3]); [tube([(x, .05, .14), (x + .25 * s, .4 * s, .25), (x + .5 * s, .55 * s, .22)], .05, m, [1, .6, .2]) for x, s in ((-.3, 1), (.3, -1), (.6, 1))]


# ---- market and village
def stall_with(rnd, v, goods="fruit", a=(.62, .1, .06), b=(.56, .49, .36), sx=2.7):
    w = wood(); [post(x * sx / 2, y, 2.2 if y > 0 else 1.9, .045, w) for x in (-1, 1) for y in (-.35, .95)]; box(sx, 1.0, .06, w, place(0, -.55, .8), .01); [box(.08, .9, .8, w, place(x * (sx / 2 - .1), -.55), .01) for x in (-1, 1)]
    sheet(lambda u, t: ((u - .5) * (sx + .4), -.1 + t * 1.25, 2.0 + .3 * t - .06 * sin(u * TAU * 4) * (1 - t)), 80, 20, lambda u, t: a if int(u * 9) % 2 else b)
    for i in range(6):
        for j in range(2):
            x, y = -sx / 2 + .28 + i * (sx - .56) / 5, -.32 - j * .45; k = i + j
            if goods in ("fruit", "herb", "spice"):
                C = {"fruit": ((.7, .08, .05), (.85, .45, .06), (.3, .5, .08), (.8, .7, .1), (.45, .06, .25), (.7, .3, .25)), "herb": ((.12, .3, .07), (.35, .4, .1), (.5, .4, .2), (.2, .25, .1), (.6, .5, .25), (.4, .15, .3)), "spice": ((.75, .3, .04), (.6, .08, .04), (.8, .6, .1), (.35, .2, .08), (.5, .45, .3), (.15, .3, .1))}[goods][k % 6]
                lathe([(.13, 0), (.19, .1), (.17, .1)], mat(tex="bamboo_wall", scale=1.5, tint=(.9, .75, .5)), 22, place(x, y, .86))
                if goods == "spice": lathe([(.17, .09), (.0, .22)], CLOTH(C), 22, place(x, y, .86))
                else: [ball(.055, CLOTH(tuple(q * rnd.uniform(.8, 1.2) for q in C)), place(x + p, y + q_, .97 + .03 * (n < 3))) for p, q_, n in heap(8, .055)]
            elif goods == "fish": fish((x, y, .9), pi / 2 + rnd.uniform(-.3, .3), 1.3, rnd.choice(((.42, .48, .52), (.6, .3, .22), (.3, .38, .42))))
            elif goods == "cloth": c = ((.6, .08, .07), (.1, .25, .5), (.75, .55, .15), (.15, .4, .3), (.45, .2, .5), (.8, .75, .65))[k % 6]; tube([(x, y - .19, .95), (x, y + .19, .95)], .09, CLOTH(c)); box(.17, .3, .03, CLOTH(tuple(q * .85 for q in c)), place(x + .13, y, .86), .01)
            elif goods == "pottery": c = ((.36, .16, .08), (.10, .2, .24), (.5, .4, .26), (.6, .62, .62))[k % 4]; lathe([(.0, 0), (.08, .0), (.14, .13), (.08, .26), (.1, .3), (.05, .28), (.0, .1)], clay(c), 24, place(x, y, .86))
            elif goods == "weapons": sword((x, y + .22, .88), (rnd.uniform(-.2, .2), -1, 0), .5) if j == 0 else (tube([(x - .15, y, .89), (x + .15, y + .1, .89)], .015, wood()), lathe([(.13, 0), (.0, .06)], IRON(), 20, place(x + .1, y, .87)))


def fallen_stall(rnd, v, goods="fruit", a=(.62, .1, .06), b=(.56, .49, .36)):
    """A stall knocked over: boards and goods on the ground, its striped cloth across them."""
    for i in range(9): box(rnd.uniform(.9, 2.2), .16, .05, wood(rnd.uniform(.85, 1.15)), place(rnd.uniform(-.6, .6), rnd.uniform(-.9, .3), .04 + i * .03, rnd.uniform(-.6, .6), rnd.uniform(-.1, .1)), .008)
    fallen_cloth(rnd, 0, ((a, b),), 2.5, 1.5, 9)
    for i in range(34):
        x, y = rnd.uniform(-1.5, 1.5), rnd.uniform(-1.15, .2) - .35; c = rnd.choice({"fruit": ((.7, .08, .05), (.85, .45, .06), (.3, .5, .08)), "herb": ((.12, .3, .07), (.35, .4, .1)), "spice": ((.75, .3, .04), (.8, .6, .1)), "cloth": ((.6, .08, .07), (.1, .25, .5), (.75, .55, .15))}.get(goods, ((.42, .4, .36),)))
        if goods in ("fruit", "herb", "spice"): ball(.055, CLOTH(c), place(x, y, .05))
        elif i % 4 == 0 and goods == "fish": fish((x, y, .05), rnd.uniform(0, 6), 1.2, (.42, .48, .52))
        elif i % 5 == 0 and goods == "cloth": tube([(x, y, .08), (x + .3, y + rnd.uniform(-.2, .2), .08)], .08, CLOTH(c))
        elif goods == "pottery": box(rnd.uniform(.06, .16), rnd.uniform(.05, .12), .03, clay((.36, .16, .08)), place(x, y, .02, rnd.uniform(0, 6), rnd.uniform(-.4, .4)), .01)
        elif i % 5 == 0 and goods == "weapons": sword((x, y, .06), (rnd.uniform(-1, 1), rnd.uniform(-1, 1), 0), .5)


def cloth_bolts(rnd, v):
    box(1.5, .7, .06, wood(), place(z=.5), .01); [box(.07, .6, .5, wood(), place(x), .01) for x in (-.65, .65)]
    C = ((.6, .08, .07), (.1, .25, .5), (.75, .55, .15), (.15, .4, .3), (.45, .2, .5), (.8, .75, .65), (.3, .1, .08))
    for i in range(11): z, n = (.63, 6) if i < 6 else (.8, 5); x = ((i if i < 6 else i - 6) - (n - 1) / 2) * .22; tube([(x, -.32, z), (x, .32, z)], .1, CLOTH(C[(i * 3 + v) % 7]))


def birdcages(rnd, v):
    g = mat(tex="bamboo_wall", scale=1.5, tint=(1.0, .8, .45)); [post(s * .8, 0, 1.9, .04, wood()) for s in (-1, 1)]; tube([(-.95, 0, 1.9), (.95, 0, 1.9)], .035, wood())
    for x in (-.5, 0.02, .52):
        for i in range(12): a = TAU * i / 12; tube([(x + .2 * cos(a), .2 * sin(a), 1.2), (x + .2 * cos(a), .2 * sin(a), 1.5), (x + .1 * cos(a), .1 * sin(a), 1.62), (x, 0, 1.66)], .008, g)
        cyl(.21, .03, g, place(x, 0, 1.19)); ball(.06, CLOTH(((.8, .6, .1), (.2, .5, .7), (.7, .2, .1))[int(x * 2 + 1)]), place(x, 0, 1.3), 1.3); tube([(x, 0, 1.66), (x, 0, 1.9)], .008, rope())


def signpost(rnd, v, n=3): post(0, 0, 2.2, .06, wood()); [box(.85, .05, .2, wood(1.2 - .1 * i), place(.3 * cos(i * 2.2), .3 * sin(i * 2.2), 1.9 - i * .3, i * 2.2, .5), .01) for i in range(n)]; [rock_block(.2, .16, .14, stone(), place(x, y, 0, a), rnd) for x, y, a in ring(6, .2)]


def stove(rnd, v, kind="noodle"):
    b = mat(tex="medieval_blocks_05", scale=.8, tint=(.9, .7, .55))
    if kind == "oven":
        lathe([(.85, 0), (.85, .5), (.78, .8), (.55, 1.1), (.2, 1.25), (.0, 1.26)], mat(tex="clay_plaster", scale=.7, tint=(.95, .7, .5)), 36); box(.5, .3, .5, paint((.03, .02, .02)), place(0, -.75, .3), .08); [ball(.05, glow((1, .3, .05), .9), place(x, -.85 + y * .3, .32)) for x, y, i in heap(6, .08)]; cyl(.14, .5, b, place(.2, .3, 1.0)); return
    box(1.5, .8, .75, b, place(), .03)
    for s in (-1, 1): lathe([(.3, 0), (.31, .08), (.27, .08), (.2, .02)], IRON(), 32, place(s * .37, 0, .75)); cyl(.27, .05, paint((.62, .5, .3) if s > 0 else (.75, .74, .68), .15), place(s * .37, 0, .75))
    if kind == "noodle": [tube([(.37 + .18 * cos(a * 3 + i), .18 * sin(a * 2 + i), .82) for a in np.linspace(0, 6, 20)], .01, CLOTH((.85, .75, .5))) for i in range(5)]
    else: [lathe([(.24, z), (.26, z), (.26, z + .1), (.24, z + .1)], mat(tex="bamboo_wall", scale=1.5, tint=(1, .8, .5)), 28, place(-.37, 0, .76)) for z in (0, .11, .22)]; [ball(.06, CLOTH((.85, .82, .75)), place(-.37 + x, y, 1.08), .7) for x, y, i in heap(7, .08)]
    box(.12, .3, .2, paint((.03, .02, .02)), place(-.37, -.38, .2), .02); [ball(.05, glow((1, .3, .05), .9), place(s * .37 + x * .5, -.44, .22)) for s in (-1, 1) for x in (-.1, .1)]


def wagon(rnd, v, cover=(.72, .64, .48), burnt=False, goods=None):
    w = dark() if burnt else wood(); L, W = 3.0, 1.45; box(L, W, .1, w, place(z=.65), .02); [box(L, .06, .42, w, place(0, s * W / 2, .7), .01) for s in (-1, 1)]; [wheel_at(0, 0, 0, .52, w, place(x, s * (W / 2 + .15), .52, 0, pi / 2)) for x in (-.95, .95) for s in (-1, 1)]
    [tube([(-L / 2, s * .4, .6), (-L / 2 - 1.5, s * .32, .55)], .045, w) for s in (-1, 1)]
    if cover: sheet(lambda u, t: ((u - .5) * L * .98 + .06 * (2 * u - 1) * sin(t * pi), W * .54 * cos(t * pi), .95 + 1.15 * sin(t * pi) ** .6 + .03 * cos(u * 6 * pi)), 70, 30, lambda u, t: tuple(q * (.88 + .12 * cos(u * 12 * pi)) for q in cover))
    if burnt: [tube([(k, W / 2 * cos(t), .95 + 1.1 * sin(t) ** .6) for t in np.linspace(0, pi * rnd.uniform(.5, 1), 16)], .03, w) for k in (-1.2, -.4, .5, 1.2)]; [rock_block(.2, .18, .1, paint((.03, .03, .03)), place(rnd.uniform(-1.3, 1.3), rnd.uniform(-.6, .6), .75), rnd) for _ in range(20)]


def palanquin(rnd, v, c=(.5, .07, .05)): box(1.1, 1.3, .12, red(), place(z=.35), .02); box(1.0, 1.2, 1.2, mat(color=c, rough=.7), place(z=.47), .03); [tube([(s * .62, -2.0, .75), (s * .62, 2.0, .75)], .045, wood(1.1)) for s in (-1, 1)]; [box(.1, .1, 1.3, red(), place(a * .5, b * .6, .4), .01) for a in (-1, 1) for b in (-1, 1)]; round_roof(rnd, v, 1.25, 4, (.30, .19, .04), z=1.6); None


def trough(rnd, v, fill=(.06, .15, .17)): w = wood(.85); [box(1.8, .07, .45, w, place(0, s * .3, .1), .01) for s in (-1, 1)]; [box(.07, .6, .45, w, place(s * .88, 0, .1), .01) for s in (-1, 1)]; [box(.14, .8, .12, w, place(s * .6), .01) for s in (-1, 1)]; box(1.72, .56, .34, mat(color=fill, rough=.05 if fill[2] > .1 else .9), place(z=.12), 0)


def rail(rnd, v): [post(s * 1.1, 0, 1.1, .065, bark()) for s in (-1, 0, 1)]; tube([(-1.35, 0, .95), (1.35, 0, .98)], .06, bark(1.1)); [tube([(x + .08 * cos(a), .08 * sin(a), .95 + .01 * a) for a in np.linspace(0, 12, 40)], .014, rope()) for x in (-.5, .6)]


def bale(rnd, v, n=1): m = mat(tex="thatch_roof_angled", scale=1.0, tint=(3.0, 2.3, 1.15)); [(box(1.1, .65, .55, m, place(x, y, z, a), .06, .03, rnd), [tube([(x + o * cos(a) - .34 * sin(a) * q, y + o * sin(a) + .34 * cos(a) * q, z + .57) for q in (-1, 1)], .014, rope()) for o in (-.3, .3)]) for x, y, z, a in ((0, 0, 0, .05), (.1, .72, 0, -.06), (0, .35, .55, .3))[:n]]


def scarecrow(rnd, v): post(0, 0, 1.9, .045, wood()); tube([(-.75, 0, 1.4), (.75, 0, 1.4)], .04, wood()); sheet(lambda u, t: ((u - .5) * (1.45 - .7 * t), .16 * (1 if t > .5 else -1) * 0 + (t - .3) * .5, 1.47 - .5 * t), 30, 16, lambda u, t: (.25, .3, .4) if int(u * 7) % 2 else (.32, .25, .18)); s = mat(tex="thatch_roof_angled", scale=1.5, tint=(3.0, 2.3, 1.15)); ball(.16, s, place(0, 0, 1.68)); lathe([(.42, 1.75), (.25, 1.85), (.0, 2.05)], s, 30); [tube([(x * .75, 0, 1.4), (x * .92 + rnd.uniform(-.05, .05), rnd.uniform(-.12, .12), 1.35)], .012, s) for x in (-1, 1) for _ in range(7)]


def millstone(rnd, v): lathe([(.85, 0), (.85, .45), (.7, .5), (.0, .5)], stone(1, .15), 40); lathe([(.62, .5), (.62, .78), (.12, .8), (.1, .7), (.0, .7)], stone(.85, .05), 40, flute=.02); tube([(.5, 0, .75), (1.5, .2, .85)], .045, wood())


def laundry(rnd, v): [post(s * 1.7, 0, 2.0, .05, wood()) for s in (-1, 1)]; tube([(-1.7, 0, 1.95), (0, 0, 1.78), (1.7, 0, 1.95)], .012, rope()); [sheet(lambda u, t, x=x, w=w: (x + (u - .5) * w, .42 * t * (1 if i % 2 else -1) + .05 * sin(u * 9), 1.84 - .9 * t + .02 * sin(u * 12)), 16, 12, lambda u, t, c=c: c) for i, (x, w, c) in enumerate(((-1.15, .7, (.75, .72, .65)), (-.35, .6, (.2, .32, .5)), (.4, .65, (.55, .12, .1)), (1.15, .6, (.7, .6, .4))))]


def barrow(rnd, v, load=(.35, .25, .16)): w = wood(); V = [(x, y, z) for x, y, z in ((-.35, -.25, .4), (.45, -.3, .4), (.45, .3, .4), (-.35, .25, .4), (-.5, -.4, .75), (.6, -.42, .75), (.6, .42, .75), (-.5, .4, .75))]; add(V, [(0, 3, 2, 1), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], w); wheel_at(0, 0, 0, .28, w, place(-.75, 0, .28, 0, pi / 2)); [tube([(-.75, s * .1, .3), (.4, s * .33, .42), (1.25, s * .33, .55)], .035, w) for s in (-1, 1)]; [rock_block(.24, .2, .16, CLOTH(load), place(x * 1.1, y, .62, i), rnd) for x, y, i in heap(14, .12)]


def coop(rnd, v): w = wood(); box(1.3, .9, .55, w, place(z=.3), .02); [sheet(lambda u, t, s=s: ((u - .5) * 1.6, s * t * .65, 1.25 - t * .4), 12, 6, lambda u, t: (1, 1, 1), mat(tex="thatch_roof_angled", scale=1.0, tint=(3.0, 2.3, 1.15))) for s in (-1, 1)]; [box(.07, .07, .3, w, place(a * .55, b * .35), .01) for a in (-1, 1) for b in (-1, 1)]; [(ball(.13, CLOTH(c), place(x, y, .16) @ Matrix.Diagonal((1.35, .85, 1, 1))), ball(.06, CLOTH(c), place(x + .16, y, .3)), ball(.025, CLOTH((.7, .05, .04)), place(x + .17, y, .37))) for x, y, c in ((-.3, -.95, (.6, .3, .1)), (.4, -.85, (.8, .75, .65)), (.95, -.3, (.35, .18, .08)))]


def crop_rows(rnd, v, c=(.16, .34, .08), sx=3.0, sy=3.0, kind="leaf"):
    P, C = [], []; soil = mat(tex="chinese_cedar_bark", scale=1.2, tint=(.45, .34, .25))
    for i in range(int(sx / .5)):
        x = (i + .5) * .5 - sx / 2; tube([(x, -sy / 2, .02), (x, sy / 2, .02)], .15, soil)
        for j in range(int(sy / (.35 if kind == "leaf" else .1))):
            y = (j + .5) * (.35 if kind == "leaf" else .1) - sy / 2; o = Vector((x + rnd.uniform(-.03, .03), y, .14))
            for k in range(13 if kind == "leaf" else 5):
                a, L = k * 2.4 + j, rnd.uniform(.12, .22) if kind == "leaf" else rnd.uniform(.4, .7); d, s = Vector((cos(a), sin(a), .55 if kind == "leaf" else 3.2)).normalized() * L, Vector((-sin(a), cos(a), 0)) * (.055 if kind == "leaf" else .012); t = rnd.uniform(.7, 1.3); P += [o, o + d * .6 + s, o + d, o + d * .6 - s]; C += [tuple(q * t for q in c)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def beehives(rnd, v): [(lathe([(.26, .1), (.3, .3), (.24, .55), (.1, .7), (.0, .72)], mat(tex="thatch_roof_angled", scale=1.6, tint=(3.0, 2.3, 1.15)), 26, place(x, y)), box(.6, .6, .1, wood(), place(x, y), .01)) for x, y, i in heap(3, .55)]


def loom(rnd, v): w = wood(); [box(.09, .09, 1.5, w, place(a * .7, b * .8), .01) for a in (-1, 1) for b in (-1, 1)]; [box(1.5, .09, .09, w, place(0, y, z), .01) for y, z in ((-.8, 1.45), (.8, 1.45), (-.8, .6), (.8, .8))]; sheet(lambda u, t: ((u - .5) * 1.1, (t - .5) * 1.6, .7 + .15 * t), 40, 40, lambda u, t: ((.6, .1, .08) if int(t * 11) % 2 else (.75, .6, .25)) if t < .5 else (.75, .72, .62)); box(1.3, .12, .3, w, place(0, .1, .75), .01)


# ---- battlefield
def catapult(rnd, v): w = wood(); [box(.18, 3.0, .2, w, place(s * .7, 0, .45), .02) for s in (-1, 1)]; [box(1.6, .16, .16, w, place(0, y, .5), .02) for y in (-1.3, 0, 1.3)]; [wheel_at(0, 0, 0, .42, w, place(s * .92, y, .42, pi / 2, pi / 2)) for s in (-1, 1) for y in (-1.0, 1.0)]; [tube([(s * .7, -.3, .6), (s * .55, .1, 1.7), (s * .7, .6, .6)], .08, w) for s in (-1, 1)]; tube([(-.6, .1, 1.65), (.6, .1, 1.65)], .08, w); tube([(0, 1.4, .8), (0, -.6, 1.6), (0, -1.2, 1.85)], .09, w); lathe([(.12, 0), (.27, .1), (.23, .1)], w, 22, place(0, 1.45, .8)); rock_block(.3, .3, .26, stone(), place(0, 1.45, .88), rnd); [tube([(-.6, .1 + .03 * k, .6), (.6, .1 + .03 * k, .6)], .03, rope()) for k in range(6)]
def siege_ladder(rnd, v, L=4.0): w = wood(1.1); [tube([(s * .28, -L / 2, .06), (s * .25, L / 2, .1)], .045, w) for s in (-1, 1)]; [tube([(-.28, y, .09), (.28, y, .09)], .03, w) for y in np.linspace(-L / 2 + .2, L / 2 - .2, 11)]
def ram(rnd, v): w = wood(); [box(.16, 3.0, .16, w, place(s * .8, 0, .5), .02) for s in (-1, 1)]; [wheel_at(0, 0, 0, .4, w, place(s * .95, y, .4, pi / 2, pi / 2)) for s in (-1, 1) for y in (-1.0, 1.0)]; tube([(0, -2.2, 1.0), (0, 1.6, 1.0)], .22, bark(.9)); lathe([(.24, 0), (.26, .3), (.0, .55)], IRON(), 24, place(0, -2.1, 1.0, 0, pi / 2)); [sheet(lambda u, t, s=s: (s * t * 1.05, (u - .5) * 2.6, 2.1 - .8 * t), 20, 8, lambda u, t: (.3, .22, .15) if int(u * 8) % 2 else (.24, .17, .12)) for s in (-1, 1)]
def shields(rnd, v, n=5, c=((.5, .07, .05), (.08, .18, .35), (.4, .3, .1))): [(lathe([(.42, 0), (.38, .05), (.12, .1), (.1, .15), (.0, .17)], mat(color=c[(i + v) % 3], rough=.5), 32, place(x, y, .02 + .04 * i, i, rnd.uniform(-.25, .25))), tube([(x + .42 * cos(a), y + .42 * sin(a), .03 + .04 * i) for a in np.linspace(0, TAU, 32)], .02, IRON())) for x, y, i in heap(n, .32)]
def fallen_banner(rnd, v, c=(.5, .06, .05)): tube([(-1.3, -.1, .05), (1.3, .15, .06)], .035, wood()); sheet(lambda u, t: (-1.0 + u * 1.5 + .06 * sin(t * 7), .0 - t * 1.0 + u * .15, .05 + .04 * sin(u * 11 + t * 5) + .04 * sin(t * 9)), 60, 40, lambda u, t: (.75, .55, .15) if (u - .5) ** 2 * 2.2 + (t - .5) ** 2 < .06 else tuple(q * (.7 + .5 * (.5 + .5 * sin(u * 11 + t * 5))) for q in c))
def crater(rnd, v, r=1.3): y, x = np.mgrid[-1:1:80j, -1:1:80j]; d = np.hypot(x, y) + (soft_noise((80, 80), 6, 4 + v) - .5) * .25; z = np.where(d < .62, .02, 0) + .22 * np.exp(-((d - .7) * 7) ** 2); c = np.clip(d * 1.2, .12, 1); P = [(x[j, i] * r, y[j, i] * r, z[j, i]) for j in range(80) for i in range(80)]; add(P, [(j * 80 + i, j * 80 + i + 1, j * 80 + 81 + i, j * 80 + 80 + i) for j in range(79) for i in range(79) if d[j, i] < .95], mat(attr=True), np.array([(.16 * c[j, i], .125 * c[j, i], .10 * c[j, i]) for j in range(80) for i in range(80)]), smooth=True); [rock_block(.2, .16, .12, stone(.6, 0), place(rnd.uniform(.8, 1.0) * r * cos(i), rnd.uniform(.8, 1.0) * r * sin(i), 0, i), rnd) for i in range(11)]
def stake_row(rnd, v, n=9, L=3.0): [lathe([(.07, 0), (.065, 1.5), (.0, 1.8)], bark(rnd.uniform(.9, 1.2)), 12, place(-L / 2 + (i + .5) * L / n, .35, 0, 0, rnd.uniform(.75, .95))) for i in range(n)]; tube([(-L / 2, .0, .42), (L / 2, .02, .44)], .06, bark()); [ball(.17, mat(tex="chinese_cedar_bark", scale=1.1, tint=(.42, .34, .28)), place(-L / 2 + (i + .5) * L / 14, .4, .04), .8) for i in range(14)]
def tower_top(rnd, v): w = wood(); planks(2.6, 2.6, 3.0, rnd); [post(a * 1.2, b * 1.2, 5.2, .09, w) for a in (-1, 1) for b in (-1, 1)]; [box(2.6, .08, .9, w, place(0, s * 1.27, 3.05), .02) for s in (-1, 1)]; [box(.08, 2.6, .9, w, place(s * 1.27, 0, 3.05), .02) for s in (-1, 1)]; [tube([(a * 1.5, b * 1.5, 0), (a * 1.2, b * 1.2, 3.0)], .11, w) for a in (-1, 1) for b in (-1, 1)]; [box(.5, .08, .05, w, place(.0, 1.7, .4 + i * .4), .01) for i in range(7)]; box(.7, .7, .02, paint((.02, .02, .02)), place(.75, .75, 3.06), 0)
def beacon(rnd, v): [rock_block(.5, .4, .4, stone(rnd.uniform(.8, 1.1), .1), place(x, y, z, a), rnd) for z, r, n in ((0, 1.0, 13), (.36, .9, 12), (.72, .8, 10)) for x, y, a in ring(n, r, z)]; cyl(.8, .9, paint((.06, .05, .045))); [tube([(.5 * cos(a), .5 * sin(a), .95), (.12 * cos(a + 2.4), .12 * sin(a + 2.4), 1.35)], .055, bark(.5)) for a in np.linspace(0, TAU, 13)]; [lathe([(.0, 0), (.13, .12), (.07, .45), (.0, .75)], glow((1, .36 + .05 * (i % 4), .06), 1.0), 10, place(x, y, 1.0, 0, rnd.uniform(-.3, .3), rnd.uniform(-.3, .3))) for x, y, i in heap(12, .13)]


# ---- spirit places
def hover_rock(rnd, v, c=(.3, .8, .9)): rock_block(1.7, 1.4, .7, stone(.9, .5), place(z=1.3), rnd); [rock_block(.4, .34, .3, stone(.8, .3), place(x * 1.5, y * 1.5, rnd.uniform(.5, 1.6), a), rnd) for x, y, a in ring(6, .75)]; [ball(.05, glow(c, 1), place(rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(.2, .9))) for _ in range(12)]
def portal(rnd, v, c=(.35, .55, 1.0)):
    [rock_block(.5, .42, .42, stone(.8, .2), place(1.35 * cos(a), 1.35 * sin(a), 0, a + pi / 2), rnd) for a in np.linspace(0, TAU, 19)[:-1]]
    sheet(lambda u, t: (t * 1.2 * cos(u * TAU), t * 1.2 * sin(u * TAU), .1 - .06 * t), 120, 40, lambda u, t: tuple(q * (.25 + .9 * max(0, sin(u * TAU * 3 + t * 9)) ** 2 * (.3 + t)) + .5 * max(0, .25 - t) for q in c), mat(attr=True, rough=.2)); [tube([(1.12 * cos(a), 1.12 * sin(a), .13) for a in np.linspace(0, TAU, 60)], .03, glow(c, 1))]
def spirit_lamp(rnd, v, c=(.4, .9, .8)): lathe([(.34, 0), (.34, .1), (.12, .2), (.1, 1.0), (.26, 1.12), (.26, 1.18), (.0, 1.18)], stone(1, .2), 8, power=3, smooth=False); ball(.2, glow(c, .9), place(0, 0, 1.4)); [tube([(.24 * cos(a), .24 * sin(a), 1.18), (.3 * cos(a), .3 * sin(a), 1.45), (.08 * cos(a), .08 * sin(a), 1.72)], .02, gold()) for a in np.linspace(0, TAU, 5)[:-1]]
def spirit_grass(rnd, v, c=(.2, .8, .7)): reeds(rnd, v, 150, .6, tuple(q * .55 for q in c), r=.55, w=.03); [ball(.035, glow(c, 1), place(rnd.uniform(-.5, .5), rnd.uniform(-.5, .5), rnd.uniform(.3, .7))) for _ in range(12)]


# ---- trees grown leaf by leaf
def leafy(rnd, v, leaf=(.13, .24, .05), leaf2=None, R=2.6, H=5.0, trunk=.24, puffs_=26, per=560, size=.10, spread=1.0, dome=.55, bark_=1.0, wild=.22, gaps=.0, bare=.0, lit=False):
    """A trunk, boughs to every tuft of the crown, and tufts of single leaves: young and lit outside, dark within."""
    b = bark(bark_); top = Vector((rnd.uniform(-.2, .2), rnd.uniform(-.2, .2), H * .45)); tube([(0, 0, 0), top * .5 + Vector((.05, -.04, 0)), top], trunk, b, [1.45, 1.05, .85]); P, C, leaf2 = [], [], leaf2 or tuple(q * 1.5 for q in leaf)
    [tube([(0, 0, .18), (trunk * 2.2 * cos(a), trunk * 2.2 * sin(a), .0)], trunk * .45, b, [1, .3]) for a in np.linspace(0, TAU, 6)[:-1]]
    for i in range(puffs_):
        a, d = i * 2.39996 + rnd.uniform(-.25, .25), R * .84 * math.sqrt((i + .35) / puffs_) * rnd.uniform(1 - wild, 1.0 + wild * .5); r = R * rnd.uniform(.24, .36) * (1.1 - .25 * d / R); c = Vector((d * cos(a) * spread, d * sin(a), H * (.60 + .36 * (1 - (d / R) ** 2) * dome * 1.5) + rnd.uniform(-.25, .25)))
        mid = top + (c - top) * .5 + Vector((rnd.uniform(-.2, .2), rnd.uniform(-.2, .2), -.15)); tube([top * rnd.uniform(.75, 1), mid, c], trunk * .38, b, [1, .6, .2])
        if rnd.random() < bare: continue
        tone = rnd.uniform(.72, 1.22)
        for k in range(int(per * rnd.uniform(.7, 1.1))):
            z, t = 1 - 1.55 * rnd.random(), rnd.uniform(0, TAU); q = math.sqrt(max(0, 1 - z * z)); n = Vector((q * cos(t), q * sin(t), z)); o = c + Vector((n.x * r, n.y * r, n.z * r * .72)) * rnd.uniform(.72, 1.08); w = (n + Vector((rnd.gauss(0, .5), rnd.gauss(0, .5), rnd.gauss(.25, .4)))).normalized(); s = w.cross(Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)))).normalized(); e = size * rnd.uniform(.7, 1.35); u = s.cross(w) * e * .42; s = s * e
            f = rnd.random() * (.35 + .65 * max(0, z)); g = tone * rnd.uniform(.75, 1.2); P += [o - s, o + u, o + s, o - u]; C += [tuple((x * (1 - f) + y * f) * g for x, y in zip(leaf, leaf2))] * 4
    m = mat(attr=True, rough=.6); add(P, np.arange(len(P)).reshape(-1, 4), m, np.array(C))


def palm(rnd, v, n=11, L=2.1, H=4.6):
    b = bark(1.2); top = Vector((.5, .2, H)); tube([(0, 0, 0), (.1, .02, H * .35), (.3, .1, H * .72), top], .17, b, [1.3, 1, .85, .8]); P, C = [], []
    for i in range(n + 6):
        a, lo = i * 2.4 + rnd.uniform(-.15, .15), i / (n + 6); up = .75 - lo * .95; pts = [top + Vector((cos(a) * L * t * (1 - .12 * t), sin(a) * L * t * (1 - .12 * t), L * (up * t - .95 * t * t))) for t in np.linspace(0, 1, 26)]; tube(pts, .022, mat(color=(.3, .3, .1)), [1.4 - t for t in np.linspace(0, 1, 26)])
        for j, p in enumerate(pts[3:]):
            d = (pts[min(25, j + 4)] - pts[j + 2]).normalized(); s = d.cross(Vector((0, 0, 1))).normalized(); q = .62 * sin(pi * min(1, .12 + (j + 1) / 25)) + .06; k = rnd.uniform(.7, 1.25)
            for g in (-1, 1): e = p + (s * g + d * .55 + Vector((0, 0, -.35))) * q; w = d * .035; P += [p - w, p + w, e]; C += [(.15 * k, .27 * k, .06 * k)] * 3
    add(P, np.arange(len(P)).reshape(-1, 3), mat(attr=True, rough=.45), np.array(C)); [ball(.11, mat(color=(.25, .14, .05)), place(top.x + .2 * cos(i), top.y + .2 * sin(i), H - .15)) for i in range(5)]


def mangrove(rnd, v): [tube([(0, 0, 1.5), (.7 * cos(a), .7 * sin(a), 1.0), (1.3 * cos(a + .1), 1.3 * sin(a + .1), 0)], .08, bark(.8), [1.2, .9, .5]) for a in np.linspace(0, TAU, 12)[:-1]]; leafy(rnd, v, (.09, .18, .05), (.18, .3, .07), 2.1, 4.4, .2, 20, 480, .1)
def mossy_tree(rnd, v):
    leafy(rnd, v, (.10, .15, .06), (.17, .22, .08), 2.4, 5.0, .3, 20, 380, .1, bark_=.7); P, C = [], []
    for i in range(170):
        a, d = i * 2.4, 2.4 * math.sqrt(rnd.uniform(.1, 1)); L = rnd.uniform(.5, 1.6); o = Vector((d * cos(a), d * sin(a), rnd.uniform(3.0, 4.2)))
        for j in range(int(L * 13)): p = o + Vector((rnd.gauss(0, .05) + cos(a) * j * .02, rnd.gauss(0, .05) + sin(a) * j * .02, -j / 13)); s = Vector((rnd.gauss(0, .05), rnd.gauss(0, .05), -.07)); w = Vector((-s.y, s.x, .02)) * .4; k = rnd.uniform(.7, 1.2); P += [p, p + s + w, p + s * 2]; C += [(.25 * k, .29 * k, .19 * k)] * 3
    add(P, np.arange(len(P)).reshape(-1, 3), mat(attr=True), np.array(C))
def cone_tree(rnd, v, leaf=(.05, .13, .05), R=1.0, H=6.5, n=15000, snow=0):
    tube([(0, 0, 0), (0, 0, H * .9)], .16, bark(), [1.2, .2]); P, C = [], []
    for i in range(n):
        t = rnd.random() ** .8; a = rnd.uniform(0, TAU); r = R * (1 - t) ** .8 * rnd.uniform(.55, 1.05) * (1 + .12 * sin(a * 5 + t * 20)) + .04; o = Vector((r * cos(a), r * sin(a), H * (.08 + .92 * t))); d = Vector((cos(a) * .5, sin(a) * .5, .9)).normalized() * rnd.uniform(.08, .17); s = Vector((-sin(a), cos(a), 0)) * .022; k = rnd.uniform(.6, 1.5) * (.6 + .5 * r / max(.05, R * (1 - t) ** .8 + .04)); c = (.8, .86, .95) if rnd.random() < snow else tuple(q * k for q in leaf); P += [o - s, o + s, o + d]; C += [c] * 3
    add(P, np.arange(len(P)).reshape(-1, 3), mat(attr=True), np.array(C))
def banana(rnd, v):
    tube([(0, 0, 0), (0, 0, 1.6)], .15, mat(color=(.24, .27, .1)), [1.2, .8]); 
    for i in range(10):
        a, up = i * 2.4, .9 - i * .07; L = rnd.uniform(1.3, 1.9); g = rnd.uniform(.8, 1.2); f = lambda t, a=a, up=up, L=L: Vector((cos(a) * L * t, sin(a) * L * t, 1.5 + L * (up * t - .85 * t * t))); s = Vector((-sin(a), cos(a), 0))
        sheet(lambda u, t, f=f, s=s, L=L: tuple(f(.12 + .88 * u) + s * (t - .5) * .55 * sin(pi * min(1, .1 + u * .95)) ** .6 + Vector((0, 0, -abs(t - .5) * .22))), 44, 13, lambda u, t, g=g: tuple(q * g * (.8 + .25 * abs(sin(u * 60))) * (1.35 if abs(t - .5) < .05 else 1) for q in (.15, .32, .06)))
def charred_tree(rnd, v): bare_tree(rnd, v, 1.0); [o.data.materials.__setitem__(0, mat(tex="chinese_cedar_bark", scale=.7, tint=(.16, .14, .13))) for o in bpy.context.scene.objects if o.data.materials]
def pale_tree(rnd, v): bare_tree(rnd, v, 1.1); [o.data.materials.__setitem__(0, mat(tex="chinese_cedar_bark", scale=.7, tint=(1.5, 1.45, 1.35))) for o in bpy.context.scene.objects if o.data.materials]
def tumbleweed(rnd, v): m = bark(1.3); [tube([(.4 * sin(p) * cos(q), .4 * sin(p) * sin(q), .4 + .38 * cos(p)) for p, q in zip(np.linspace(a, a + 2.4, 10), np.linspace(b, b + rnd.uniform(-2, 2), 10))], .009, m) for a, b in [(rnd.uniform(0, 3), rnd.uniform(0, TAU)) for _ in range(90)]]
def snowy_bare(rnd, v):
    bare_tree(rnd, v, 1.0); m = paint((.86, .91, .98), .8)
    for o in list(bpy.context.scene.objects):
        if o.type == "CURVE": s = o.data.splines[0]; r = o.data.bevel_depth; tube([(p.co.x, p.co.y, p.co.z + r * .75) for p in s.points], r * .85, m, [p.radius for p in s.points])


# ---- broken statues and sand
def fallen_head(rnd, v): s = stone(1.1, .25); at = place(0, 0, .45, .3, 0, 1.25); ball(.75, s, at @ Matrix.Diagonal((.85, .95, 1.15, 1))); ball(.12, s, at @ place(0, -.75, .0) @ Matrix.Diagonal((.8, 1, 2.2, 1))); [ball(.1, stone(.6, 0), at @ place(x * .27, -.62, .18) @ Matrix.Diagonal((1.7, .6, .7, 1))) for x in (-1, 1)]; box(.42, .1, .07, stone(.6, 0), at @ place(0, -.67, -.42), .03); lathe([(.7, .5), (.75, .68), (.5, .95), (.0, 1.1)], stone(.95, .3), 30, at, flute=.06); [rock_block(.3, .24, .2, s, place(x, y, 0, a), rnd) for x, y, a in ring(9, 1.15)]
def sand_pillar(rnd, v): [rock_block(k, k * .9, .5, mat(tex="worn_rock_natural_01", scale=.6, tint=(1.35, .9, .55)), place(rnd.uniform(-.08, .08), rnd.uniform(-.08, .08), i * .42, i), rnd) for i, k in enumerate((1.2, 1.0, .8, .72, .8, 1.05, 1.15))]
def half_buried(rnd, v): c = clay((.42, .24, .13)); lathe([(.0, 0), (.13, .02), (.3, .25), (.3, .5), (.14, .68), (.18, .74), (.12, .74), (.0, .5)], c, 32, place(-.3, 0, .1, .4, 1.25)); lathe([(.12, .1), (.24, .22), (.18, .24)], c, 28, place(.45, .2, 0, 0, .3)); mound(rnd, v, (.62, .46, .28), .95, .16); [box(.14, .1, .02, c, place(rnd.uniform(-.8, .8), rnd.uniform(-.7, .7), .06, i, .2), .005) for i in range(7)]


# ---- more walls: four squares along x that join up with themselves
def block_wall(rnd, v, tint=(.62, .72, .8), moss=.3, ice=False, tall=2.1):
    """Two rows of cap stones over courses of blocks."""
    L, k = WALL_LEN, 10
    for z, n, wide in [(i * .42, 9 + i % 2, .62) for i in range(4)] + [(1.68, k, .74)]:
        for i in range(n):
            for y in (-1, 1):
                q = rnd.uniform(.82, 1.12); m = mat(tex="marble_01" if ice else "worn_rock_natural_01", scale=.6, tint=tuple(c * q for c in tint), moss=moss * rnd.uniform(.6, 1.1), rough=.12 if ice else .85)
                box(L / n - .02, wide / 2 - .01, tall - z if z > 1.6 else .42, m, place(-L / 2 + (i + .5) * L / n, y * wide / 4, z + (rnd.uniform(-.02, .02) if z else 0)), .035, .012, rnd)


def hedge_wall(rnd, v, leaf=(.09, .17, .045)):
    P, C = [], []; L = WALL_LEN; box(L + .1, .6, 1.5, mat(color=(.02, .035, .01)), place(), 0)
    for i in range(26000):
        x, y = rnd.uniform(-L / 2, L / 2), rnd.uniform(-.4, .4); up = Vector((rnd.gauss(0, .5), rnd.gauss(0, .5) + y, 1)).normalized(); o = Vector((x, y, 1.72 - abs(y) ** 3 * 2.5 + .05 * sin(x / L * TAU * 7) + rnd.uniform(-.09, .06))); s = up.cross(Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), 0))).normalized() * .045; u = s.cross(up) * .5; k = rnd.uniform(.6, 1.7)
        P += [o - s, o + u, o + s, o - u]; C += [tuple(q * k for q in leaf)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def rail_wall(rnd, v):
    L = WALL_LEN; box(L + .1, .2, .09, wood(.9), place(z=1.0), .01); box(L + .1, .12, .08, dark(), place(z=.5), .01)
    for i in range(16): lathe([(.05, 0), (.03, .2), (.06, .5), (.03, .8), (.05, 1.0)], wood(1.1), 14, place(-L / 2 + (i + .5) * L / 16))
    for i in range(4): box(.17, .24, 1.16, wood(.75), place(-L / 2 + (i + .5) * L / 4), .02)


def log_wall(rnd, v):
    L = WALL_LEN
    for z in range(9): tube([(-L / 2 - .1, 0, .13 + z * .24), (L / 2 + .1, 0, .13 + z * .24)], .15, bark(rnd.uniform(.85, 1.15)))
    for i in range(4): [tube([(-L / 2 + (i + .5) * L / 4, s * .24, 0), (-L / 2 + (i + .5) * L / 4, s * .2, 2.4)], .1, bark(.75)) for s in (-1, 1)]


def bone_wall(rnd, v):
    L, n = WALL_LEN, 26; b = [mat(tex="worn_rock_natural_01", scale=1, tint=t) for t in ((1.4, 1.55, 1.55), (1.15, 1.25, 1.2))]; tube([(-L / 2 - .1, 0, .9), (L / 2 + .1, 0, .9)], .06, rope())
    for i in range(n): x = -L / 2 + (i + .5) * L / n; s = -1 if i % 2 else 1; tube([(x, s * .3, 0), (x + .02, s * .22, .8), (x + rnd.uniform(-.05, .05), -s * .3, rnd.uniform(1.4, 1.8))], .1, b[i % 2], [1.2, 1, .15])


def wall_piece(rnd, v):
    for z in range(6):
        for i in range(n := 2 + z % 2):
            [box(1.5 / n - .02, .44, .42, stone(rnd.uniform(.85, 1.1)), place(-.75 + (i + .5) * 1.5 / n, y, z * .42), .035, .012, rnd) for y in (-.225, .225)]
def low_piece(rnd, v): [box(1.5 / n - .02, .5, .3, stone(rnd.uniform(.85, 1.1)), place(-.75 + (i + .5) * 1.5 / n, 0, z * .3), .035, .012, rnd) for z, n in enumerate((3, 2, 3)) for i in range(n)]
def lying_sword(rnd, v): sword((0, .55, .05), (.06, -1, 0), 1.05, ((.62, .68, .76), (.42, .34, .28))[v])


# ---- water, bones, stage, terraces
def hanging_bridge(rnd, v, L=3.05, W=1.25):
    """Two squares of a hanging walkway; pieces join end to end."""
    for i in range(n := 11): box(L / n - .05, W * rnd.uniform(.95, 1.04), .05, wood(rnd.uniform(.75, 1.15)), place(-L / 2 + (i + .5) * L / n, rnd.uniform(-.03, .03), .4, rnd.uniform(-.05, .05)), .01)
    for s in (-1, 1):
        for z, y in ((.38, .52), (1.25, .7)): tube([(-L / 2 - .02, s * y, z), (L / 2 + .02, s * y, z)], .035, rope())
        for i in range(8): x = -L / 2 + (i + .5) * L / 8; tube([(x, s * .53, .38), (x + (.1 if i % 2 else -.1), s * .7, 1.25)], .014, rope())


def water_wheel(rnd, v, r=1.75, W=.9):
    """A mill wheel in its stream, seen from above: rims, paddles and the axle in its two bearings."""
    for y in (-W / 2, W / 2):
        for k in (r, r * .72): tube([(k * cos(a), y, r * .75 + k * sin(a)) for a in np.linspace(0, TAU, 60)], .06, wood(.8))
        for i in range(8): a = TAU * i / 8; tube([(0, y, r * .75), (r * cos(a), y, r * .75 + r * sin(a))], .045, wood(.9))
    for i in range(20): a = TAU * i / 20; box(.05, W + .16, .42, wood(rnd.uniform(.7, 1.1)), place(r * .9 * cos(a), 0, r * .75 + r * .9 * sin(a), 0, 0, pi / 2 - a) @ place(z=-.21), .01)
    tube([(0, -W / 2 - .5, r * .75), (0, W / 2 + .5, r * .75)], .12, dark())
    for s in (-1, 1): box(1.0, .22, r * .75 + .12, stone(.9), place(0, s * (W / 2 + .4)), .04)


def coral(rnd, v, c=(.8, .16, .1)):
    """Branches of coral on a stone."""
    m, tip = mat(tex="worn_rock_natural_01", scale=2.5, tint=tuple(q * 1.7 for q in c)), paint(tuple(min(1, q * 1.2 + .12) for q in c))
    rock_block(.9, .7, .3, stone(.8, .5), place(), rnd)
    def grow(p, a, lean, L, r, n):
        q = (p[0] + cos(a) * sin(lean) * L, p[1] + sin(a) * sin(lean) * L, p[2] + cos(lean) * L); tube([p, q], r, m, [1, .75]); ball(r * .85, tip if n == 0 else m, place(*q))
        for k in range(3 if n > 1 else 2) if n else (): grow(q, a + (k - .8) * 1.7 + rnd.uniform(-.4, .4), min(1.35, lean + rnd.uniform(-.1, .45)), L * rnd.uniform(.62, .85), r * .72, n - 1)
    for i in range(7): grow((rnd.uniform(-.2, .2), rnd.uniform(-.15, .15), .2), i * TAU / 7, rnd.uniform(.4, .95), rnd.uniform(.32, .5), .075, 3)


def ship_bones(rnd, v, L=13.0, W=4.2):
    """The keel and ribs of a great ship, planks still on one side, the mast fallen across."""
    w = [mat(tex="weathered_planks", scale=.5, tint=t) for t in ((1.0, .9, .78), (.8, .7, .6), (.62, .54, .46))]; half = lambda t: W / 2 * min(1, .25 + 3 * t) * min(1, .3 + 2.4 * (1 - t))
    tube([(-L / 2 + L * t, 0, .15 + 2.0 * abs(2 * t - 1) ** 6) for t in np.linspace(0, 1, 40)], .2, w[2])
    for i in range(17):
        t = (i + .8) / 18; x, k = -L / 2 + L * t, half(t)
        for s in (-1, 1):
            f = 1 if rnd.random() < .7 else rnd.uniform(.45, .7); tube([(x, s * k * q, .12 + 1.75 * q ** 2.6) for q in np.linspace(0, f, 12)], .11, w[i % 2], [1.1 - .4 * q for q in np.linspace(0, 1, 12)])
    for j in range(4):
        a, b = sorted((rnd.uniform(.08, .4), rnd.uniform(.5, .92))); tube([(-L / 2 + L * t, half(t) * (.72 + .1 * j), .62 + .42 * j) for t in np.linspace(a, b, 30)], .09, w[1])
    for i in range(14): box(rnd.uniform(.8, 1.9), .22, .06, w[i % 3], place(rnd.uniform(-L * .4, L * .4), rnd.uniform(-W * .5, W * .5), .03, rnd.uniform(0, pi), rnd.uniform(-.1, .1)), .01)
    tube([(-L * .16, -W * .6, .35), (L * .3, W * .75, .5)], .17, w[1], [1, .55])


def dragon_skull(rnd, v):
    """A dragon's skull as long as a wagon, horns swept back, the teeth of the upper jaw along both sides."""
    b, d = mat(tex="worn_rock_natural_01", scale=1, tint=(1.4, 1.5, 1.45)), paint((.03, .025, .02))
    lathe([(.0, 0), (.62, .1), (.8, .6), (.72, 1.25), (.5, 1.9), (.42, 2.7), (.34, 3.15), (.0, 3.3)], b, 26, place(-.5, 0, .5, 0, 0, pi / 2) @ Matrix.Diagonal((.62, 1.1, 1, 1)))
    for s in (-1, 1):
        ball(.3, b, place(.35, s * .62, .92) @ Matrix.Diagonal((1.5, .7, .6, 1))); ball(.2, d, place(.5, s * .56, 1.02) @ Matrix.Diagonal((1.5, 1, .55, 1))); ball(.09, d, place(2.45, s * .16, .86))
        tube([(-.2, s * .5, .9), (-1.1, s * .95, 1.35), (-2.0, s * .9, 1.5), (-2.8, s * 1.25, 1.35)], .19, b, [1.1, .85, .55, .08]); tube([(-.25, s * .75, .6), (-.95, s * 1.25, .7), (-1.5, s * 1.35, .6)], .12, b, [1, .7, .1])
        tube([(-.35, s * .8, .2), (.8, s * .82, .14), (2.0, s * .56, .12), (2.85, s * .2, .12)], .11, b)
        for i in range(11): t = i / 10; x, y = .7 + 2.0 * t, s * (.8 - .45 * t); tube([(x, y, .55), (x + .05, y * 1.12, .3), (x + .12, y * 1.16, .08)], .06, b, [1, .7, .1])


def rice_rows(rnd, v, L=3.05, W=3.05):
    """Tufts of young rice in rows, their feet under water."""
    P, C = [], []
    for i in range(7):
        for j in range(9):
            if rnd.random() < .06: continue
            o = Vector(((i + .5) * L / 7 - L / 2 + rnd.uniform(-.05, .05), (j + .5) * W / 9 - W / 2 + rnd.uniform(-.04, .04), 0))
            for k in range(11):
                a, n = k * 2.4 + i + j, rnd.uniform(.3, .5); d, s = Vector((cos(a), sin(a), rnd.uniform(1.1, 2.4))).normalized() * n, Vector((-sin(a), cos(a), 0)) * .022; t = rnd.uniform(.7, 1.35)
                P += [o + s, o + d * .65 + s, o + d + Vector((cos(a), sin(a), -.4)) * .1, o + d * .65 - s]; C += [tuple(q * t for q in (.15, .33, .05))] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def tea_rows(rnd, v, L=3.05, W=.95):
    """Two squares of clipped tea bushes; rows join end to end."""
    C = ((.045, .1, .03), (.07, .15, .04), (.1, .2, .05), (.16, .28, .08)); box(L, W, .08, mat(color=(.13, .085, .05), rough=.95), place(), .03)
    for i in range(900):
        x, t = rnd.uniform(-L / 2 + .1, L / 2 - .1), rnd.uniform(-1, 1); y = t * W * .42; z = .3 + .42 * math.sqrt(max(0, 1 - t * t)) + .04 * sin(x * 7)
        ball(rnd.uniform(.035, .075), CLOTH(rnd.choice(C)), place(x, y, z + rnd.uniform(-.02, .05)), .7)


def stage_curtain(rnd, v, L=6.1, c=(.42, .03, .035)):
    """A heavy curtain gathered on its rail, with a fringe of gold."""
    for s in (-1, 1): post(s * (L / 2 - .08), 0, 3.0, .09, red())
    tube([(-L / 2, 0, 2.95), (L / 2, 0, 2.95)], .07, gold())
    sheet(lambda u, t: ((u - .5) * (L - .3), .17 * sin(u * 70) * (.6 + .4 * t) + .32 * t, 2.9 - 2.75 * t), 240, 24, lambda u, t: (.7, .48, .14) if t > .9 or t < .05 else tuple(q * (.75 + .45 * (.5 + .5 * sin(u * 70 + 1.2))) for q in c))


def thunder_spire(rnd, v):
    """An iron spire with rings of copper that calls the lightning down."""
    cyl(.62, .28, stone(.7, .1), sides=8); cyl(.42, .3, stone(.85, .1), place(z=.28), 8)
    lathe([(.2, 0), (.15, 1.2), (.09, 2.6), (.0, 3.6)], paint((.16, .17, .2), .35, .9), 10, place(z=.55))
    for z, r in ((1.1, .5), (1.7, .38), (2.3, .27)): tube([(r * cos(a), r * sin(a), z) for a in np.linspace(0, TAU, 40)], .045, paint((.75, .36, .14), .3, .9)); [tube([(0, 0, z), (r * cos(a), r * sin(a), z)], .025, paint((.75, .36, .14), .3, .9)) for a in (0, TAU / 3, 2 * TAU / 3)]
    for i in range(9):
        a, p = i * .7, [(.55 * cos(i * .7), .55 * sin(i * .7), .3)]
        for k in range(5): p.append((p[-1][0] + .13 * cos(a) + rnd.uniform(-.1, .1), p[-1][1] + .13 * sin(a) + rnd.uniform(-.1, .1), .1 + rnd.uniform(-.05, .05)))
        tube(p, .016, glow((.55, .75, 1.0), 1.4))


def stone_block(rnd, v, cut=2):
    """Blocks as they come from the quarry, one leaning on the other, the wedge holes still in the edge."""
    box(1.7, 1.1, .85, stone(1.0, .05), place(0, 0, 0, .05), .05, .03, rnd); box(1.2, .8, .7, stone(1.15, 0), place(.15, .1, .85, .4), .05, .03, rnd) if v % 2 == 0 else box(.9, .7, .6, stone(.9, .05), place(1.25, -.5, 0, .7), .05, .03, rnd)
    for i in range(7): ball(.045, paint((.05, .05, .05)), place(-.7 + i * .22, -.53, .82))
