"""Models that say which trade or climate a place belongs to, and further looks of the pieces that stand on nearly every map.

`v` is the look: the same piece drawn again, so that two of them side by side are no twins."""
from models_places import *
import models_places as places

STRAW = ((.62, .46, .18), (.75, .58, .27), (.5, .36, .13))
BOOKS = ((.36, .08, .06), (.08, .16, .28), (.14, .24, .14), (.5, .38, .2), (.24, .14, .08), (.42, .3, .1))


def cane(): return mat(tex="bamboo_wall", scale=1.5, tint=(1.0, .8, .5))
def brick(t=1.0): return mat(tex="medieval_blocks_05", scale=.8, tint=(.9 * t, .7 * t, .55 * t))
def marble(t=1.0): return mat(tex="marble_01", scale=.5, tint=(.85 * t, .87 * t, .9 * t))
def embers(at, r=.25, n=26):
    for x, y, i in heap(n, r / math.sqrt(n)): ball(.045 + .012 * (i % 3), glow((1, .3, .05), .9) if i % 3 else paint((.03, .028, .026)), at @ place(x, y))


def bowl(at, r=.11, c=(.8, .82, .84)): lathe([(r * .45, 0), (r, r * .55), (r * 1.05, r * .6), (r * .9, r * .45), (.0, r * .25)], paint(c, .2), 24, at)


def straw(rnd, sx, sy, z, n=700, L=.3):
    P, C = [], []
    for _ in range(n):
        a, k = rnd.uniform(0, TAU), rnd.uniform(.6, 1.3); p = Vector((rnd.uniform(-sx, sx) / 2, rnd.uniform(-sy, sy) / 2, z + rnd.uniform(0, .07))); d = Vector((cos(a), sin(a), rnd.uniform(-.1, .15))) * L * rnd.uniform(.4, 1); s = Vector((-sin(a), cos(a), 0)) * .008
        P += [p - s, p + s, p + d + s, p + d - s]; C += [tuple(q * k for q in rnd.choice(STRAW))] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


# --- further looks of the common pieces

def round_table(rnd, v):
    """A dressed table: tea, a meal, wine and dice, a cloth with flowers."""
    top, r, m = .74, .78, (wood(1.1), red(), wood(.85), wood(1.25))[v]
    lathe([(.0, top - .06), (r - .03, top - .06), (r, top - .03), (r, top), (r - .02, top + .012), (.0, top + .012)], m, 56, smooth=False)
    lathe([(r - .09, top + .012), (r - .07, top + .018), (r - .05, top + .012)], dark(), 56)
    lathe([(.34, 0), (.3, .06), (.1, .12), (.08, .5), (.2, top - .06)], dark(), 28)
    t = top + .015
    if v == 0:
        cyl(.27, .025, dark(), place(z=t)); lathe([(.0, 0), (.1, .02), (.13, .1), (.06, .17), (.0, .2)], clay((.3, .12, .07)), 28, place(z=t + .03)); tube([(.1, 0, t + .1), (.21, 0, t + .19)], .018, clay((.3, .12, .07)))
        for x, y, a in ring(4, .5, .5): cyl(.09, .012, cane(), place(x, y, t)); bowl(place(x, y, t + .014), .06)
    elif v == 1:
        for x, y, a in ring(4, .56, .3): bowl(place(x, y, t), .085); tube([(x + .13 * cos(a + 1.2), y + .13 * sin(a + 1.2), t + .01), (x + .13 * cos(a + 1.2) - .2 * cos(a), y + .13 * sin(a + 1.2) - .2 * sin(a), t + .01)], .007, dark())
        for x, y, i in heap(4, .2): k = rnd.uniform(.7, 1.1); bowl(place(x, y, t), .14, ((.75, .8, .84), (.3, .45, .5))[i % 2]); [ball(.035, CLOTH(((.55, .24, .08), (.2, .42, .1), (.75, .62, .3), (.6, .1, .05))[i]), place(x + p, y + q, t + .06)) for p, q, _ in heap(7, .035)]
    elif v == 2:
        for x, y, i in heap(3, .17): lathe([(.0, 0), (.08, .01), (.1, .1), (.04, .19), (.05, .23), (.0, .23)], clay(((.12, .1, .08), (.3, .13, .07), (.1, .2, .16))[i]), 22, place(x - .2, y + .12, t))
        for x, y, a in ring(5, .52, .9): bowl(place(x, y, t), .055, (.45, .3, .2))
        for i in range(3): box(.05, .05, .05, paint((.85, .82, .74)), place(.2 + i * .08, -.12 + .06 * (i % 2), t, i), .01)
        for i in range(16): lathe([(.0, 0), (.024, .0), (.024, .006), (.0, .006)], gold(), 12, place(.3 + rnd.uniform(-.12, .12), .18 + rnd.uniform(-.12, .12), t + .003 * i))
    else:
        sheet(lambda u, w: ((r + .1) * w * cos(u * TAU), (r + .1) * w * sin(u * TAU), t + .004 - (max(0, w - .86) * 2.2)), 97, 24, lambda u, w: (.75, .6, .25) if .74 < w < .8 else (.16, .28, .38))
        lathe([(.0, 0), (.08, .0), (.12, .12), (.05, .22), (.07, .26), (.0, .22)], paint((.8, .84, .86), .2), 26, place(z=t))
        for x, y, i in heap(9, .07): tube([(0, 0, t + .22), (x, y, t + .4)], .006, paint((.15, .3, .08))); ball(.045, CLOTH(((.85, .35, .42), (.9, .8, .8), (.8, .5, .15))[i % 3]), place(x * 1.15, y * 1.15, t + .42), .6)


def stool(rnd, v):
    m = (wood(.9), red(), wood(1.3))[v]; r = (.2, .19, .21)[v]
    lathe([(.0, .4), (r, .4), (r + .01, .43), (r, .47), (.0, .465 if v < 2 else .44)], m, 32, smooth=False)
    if v == 1: lathe([(.0, .47), (.15, .48), (.17, .5), (.12, .53), (.0, .53)], mat(tex="rough_wood", scale=2, tint=(.5, .9, 1.3)), 28, flute=.05)
    if v == 2: [lathe([(k, .468), (k + .008, .474), (k + .016, .468)], dark(), 28) for k in (.06, .12)]
    for x, y, a in ring(4 if v else 3, r * .7): tube([(x, y, .42), (x * 1.5, y * 1.5, 0)], .022, dark())


def crate(rnd, v):
    """Seen from above a crate is its lid: braced, open and full of straw, under a tied cloth, broken open."""
    s, w = .84, wood((.95, 1.15, .8, 1.05)[v]); at = place()
    if v == 2:
        box(s, s, s * .85, w, at, .02); sheet(lambda a, b: ((a - .5) * 1.02, (b - .5) * 1.02, s * .9 - 3.2 * max(0, abs(a - .5) - .41) - 3.2 * max(0, abs(b - .5) - .41) + .02 * sin(a * 19) * sin(b * 13)), 60, 60, lambda a, b: (.42, .4, .33) if int(b * 12) % 3 else (.36, .33, .26))
        tube([(-.52, 0, .7), (-.42, .0, .8), (.42, .02, .8), (.52, 0, .7)], .016, rope()); tube([(0, -.52, .7), (0, -.42, .8), (.02, .42, .8), (0, .52, .7)], .016, rope()); ball(.045, rope(), place(z=.81)); return
    for q in (-1, 1): box(s, .05, s, w, place(0, q * (s / 2 - .025)), .008); box(.05, s, s, w, place(q * (s / 2 - .025)), .008)
    if v in (0, 3):
        for i in range(5):
            if v == 3 and i in (2, 3): continue
            box(s, s / 5 - .012, .04, wood(rnd.uniform(.85, 1.2)), place(0, (i - 2) * s / 5, s, rnd.uniform(-.01, .01)), .006)
        [box(.09, s, .03, dark(), place(q * (s / 2 - .06), 0, s + .04), .006) for q in (-1, 1)]
        if v == 0: box(.09, s * 1.18, .03, dark(), place(0, 0, s + .04, .72), .006); return
        box(s, .14, .04, wood(.9), place(.18, -.1, s + .07, .5, .1), .006)
    for q in (-1, 1): box(s + .04, .08, .07, dark(), place(0, q * (s / 2 - .02), s - .07), .008); box(.08, s + .04, .07, dark(), place(q * (s / 2 - .02), 0, s - .07), .008)
    box(s - .1, s - .1, .02, paint((.1, .07, .04)), place(z=s * .55), 0); straw(rnd, s - .16, s - .16, s * .62, 500, .22)
    if v == 1: [lathe([(.0, 0), (.1, .02), (.12, .12), (.05, .2), (.06, .24), (.0, .24)], clay(((.1, .22, .26), (.36, .16, .08), (.12, .2, .16))[i % 3]), 22, place(x, y, s * .62, 0, rnd.uniform(-.2, .2))) for x, y, i in heap(5, .18)]


def barrel(rnd, v):
    """An open rain barrel, one of salted fish, one with a tapped lid and a ladle."""
    w = wood((.85, 1.1, .95)[v]); lathe([(.27, 0), (.33, .22), (.35, .42), (.33, .62), (.28, .84), (.25, .84), (.25, .7)], w, 30, flute=.03)
    for z, r in ((.1, .305), (.3, .345), (.56, .345), (.76, .305)): lathe([(r, z - .022), (r + .014, z - .022), (r + .014, z + .022), (r, z + .022)], IRON(), 30)
    lathe([(.25, .845), (.285, .845), (.285, .855), (.25, .855)], dark(), 30)
    if v == 0: cyl(.255, .02, mat(color=(.04, .10, .12), rough=.03), place(z=.76))
    elif v == 1: cyl(.255, .02, paint((.6, .58, .52)), place(z=.72)); [places.fish((x, y, .77 + .02 * (i % 3)), i * 1.3, .8, ((.42, .48, .52), (.5, .42, .36))[i % 2]) for x, y, i in heap(9, .075)]
    else:
        for i in range(4): box((.5, .54, .54, .5)[i] - .04, .12, .03, wood(1.15 - .1 * (i % 2)), place(0, (i - 1.5) * .127, .8), .004)
        cyl(.045, .06, dark(), place(.1, .08, .83)); tube([(-.2, -.12, .85), (.22, -.2, .86)], .014, wood(1.3)); bowl(place(-.24, -.1, .83), .07, (.4, .28, .16))


def bookshelf(rnd, v, kind="books"):
    """Shelves that step back towards the top, so that from above one sees what stands on them."""
    w = wood((.8, 1.0, .65)[v]); sx = 1.62; box(sx, .5, 1.7, dark(), place(0, .13), .01); [box(.05, .7, 1.75, w, place(x), .01) for x in (-sx / 2, 0, sx / 2)]
    for j in range(4):
        y, z = .30 - j * .16, 1.75 - j * .4; box(sx, .17, .035, w, place(0, y, z), .006)
        for side in (-1, 1):
            x, end = side * sx / 4 - .37, side * sx / 4 + .35
            while x < end - .04:
                if kind == "scrolls": k = .05; tube([(x + k, y - .1, z + .08), (x + k, y + .07, z + .08)], .038, CLOTH(rnd.choice(((.8, .7, .5), (.7, .58, .38), (.86, .8, .66))))); tube([(x + k, y - .125, z + .08), (x + k, y - .1, z + .08)], .018, rnd.choice((red(), gold(), dark()))); x += .1
                elif rnd.random() < .1: x += rnd.uniform(.06, .16)
                else: k = rnd.uniform(.03, .065); box(k - .006, .14, rnd.uniform(.17, .27), CLOTH(tuple(q * rnd.uniform(.8, 1.3) for q in rnd.choice(BOOKS))), place(x + k / 2, y, z + .03, 0, 0, rnd.choice((0, 0, 0, .12))), .006); x += k
    if v == 1: lathe([(.0, 0), (.07, 0), (.1, .1), (.04, .2), (.0, .2)], clay((.1, .2, .25)), 22, place(.4, .33, 1.8))


def garden_bench(rnd, v):
    """Straight, bent round a tree, and an old one with a corner gone."""
    s = stone((1.05, 1.1, .9)[v], (.2, .1, .55)[v])
    if v == 1:
        for i in range(9): a = -.62 + i * .155; box(.36, .42, .1, s, place(2.1 * sin(a), 2.1 - 2.1 * cos(a), .42, a), .025)
        [box(.2, .36, .42, s, place(2.1 * sin(a), 2.1 - 2.1 * cos(a), 0, a), .03) for a in (-.45, .45)]; return
    box(1.5 if v == 0 else 1.05, .46, .11, s, place(0 if v == 0 else -.22, 0, .42, 0 if v == 0 else .02), .03); [box(.18, .4, .42, s, place(x), .04) for x in (-.5, .5)]
    if v == 0: box(1.36, .32, .012, stone(.8, .1), place(z=.53), .004)
    else: rock_block(.4, .3, .13, s, place(.62, -.1, .0, .5, .3), rnd); [rock_block(.12, .1, .07, s, place(.4 + .2 * i, .25 - .2 * (i % 2), 0, i), rnd) for i in range(4)]


# --- kitchen, smithy, alchemist, library

def chopping_block(rnd, v):
    b = bark(1.0); lathe([(.36, 0), (.33, .5), (.34, .62), (.0, .62)], b, 30); cyl(.325, .012, wood(1.45), place(z=.62)); [lathe([(k, .633), (k + .006, .636), (k + .012, .633)], wood(.9), 30) for k in (.1, .19, .27)]
    if v == 0: [box(.2, .11, .05, CLOTH(((.5, .09, .07), (.62, .3, .25))[i % 2]), place(-.1 + .12 * (i % 2), -.1 + .1 * i, .64, .4 * i), .02) for i in range(3)]
    else: [ball(.055, CLOTH(((.7, .32, .05), (.25, .42, .1), (.85, .82, .75))[i % 3]), place(x - .08, y, .67), .8) for x, y, i in heap(7, .08)]
    box(.24, .11, .012, paint((.6, .64, .68), .25, .8), place(.1, .14, .65, .5), .002); tube([(.2, .2, .66), (.32, .27, .66)], .016, dark())


def meat_rack(rnd, v):
    w = wood(); [tube([(s * .95, q * .4, 0), (s * .9, 0, 1.75)], .045, w) for s in (-1, 1) for q in (-1, 1)]; [tube([(-1.05, y, 1.72), (1.05, y, 1.72)], .035, w) for y in (-.09, .09)]
    for i in range(9):
        x, y, c = -.8 + i * .2, (-.14, .14)[i % 2], ((.55, .2, .1), (.62, .32, .12), (.42, .1, .07))[(i + v) % 3]; tube([(x, y * .6, 1.76), (x, y * 1.6, 1.6)], .01, rope())
        if (i + v) % 3 == 0: [tube([(x + .03 * k, y * 1.6, 1.6), (x + .05 * k, y * 2.2, 1.2)], .03, CLOTH((.45, .1, .07))) for k in (-1, 0, 1)]
        else: lathe([(.0, 0), (.09, .05), (.12, .2), (.07, .36), (.03, .46), (.0, .46)], paint(c, .35), 18, place(x, y * 1.9, 1.14))


def steamers(rnd, v):
    for x, y, i in heap(3, .36):
        n = (4, 2, 3)[i]
        for k in range(n): lathe([(.27, 0), (.28, 0), (.28, .13), (.25, .13), (.25, .02)], cane(), 34, place(x * 1.2, y * 1.2, k * .14)); lathe([(.282, .05), (.29, .05), (.29, .08), (.282, .08)], dark(), 34, place(x * 1.2, y * 1.2, k * .14))
        cyl(.25, .01, mat(tex="bamboo_wall", scale=2.4, tint=(1.15, .95, .62)), place(x * 1.2, y * 1.2, n * .14 - .06))
        if i: [ball(.075, CLOTH((.88, .85, .78)), place(x * 1.2 + p, y * 1.2 + q, n * .14), .7) for p, q, _ in heap(6, .085)]
        else: lathe([(.28, n * .14), (.2, n * .14 + .05), (.0, n * .14 + .09)], mat(tex="bamboo_wall", scale=2.0, tint=(1.0, .78, .46)), 34, place(x, y)); cyl(.035, .05, dark(), place(x, y, n * .14 + .08))


def forge(rnd, v, chimney=False):
    """A smith's hearth: glowing coals in brick, the bellows beside it, a blade lying in the fire."""
    b = brick(.8); box(1.7, 1.15, .75, b, place(), .03); [box(sx, sy, .16, b, place(x, y, .75), .02) for sx, sy, x, y in ((1.7, .18, 0, .49), (.18, 1.0, -.76, 0), (.18, 1.0, .76, 0))]; box(1.3, .85, .02, paint((.03, .025, .02)), place(0, -.05, .76), 0)
    embers(place(-.1, .02, .81), .42, 60); [rock_block(.14, .12, .1, paint((.03, .03, .034)), place(rnd.uniform(-.6, .6), rnd.uniform(-.35, .35), .77, i), rnd) for i in range(16)]
    tube([(-.1, .0, .87), (.35, -.62, .88)], .022, glow((1.0, .5, .1), .7)); tube([(.35, -.62, .88), (.52, -.88, .88)], .025, IRON())
    w = wood(1.1); sheet(lambda u, t: (1.42 + (u - .45) * -1.0, .1 + (t - .5) * (.7 - .5 * u), .72 + .03 * sin(u * 40)), 60, 14, lambda u, t: (.24, .13, .07) if int(u * 9) % 2 else (.32, .18, .1)); box(.5, .62, .05, w, place(1.62, .1, .74), .02); tube([(.95, .1, .74), (.78, .1, .8)], .05, IRON()); [post(1.42 + q * .3, .1, .7, .04, w) for q in (-1, 1)]
    if chimney: lathe([(.62, 0), (.42, .5), (.2, .9), (.2, 1.3), (.16, 1.3)], b, 4, place(-.1, .48, 1.0, pi / 4), smooth=False)


def grindstone(rnd, v):
    w = wood(); [tube([(s * .16, q * .35, 0), (s * .16, 0, .62)], .04, w) for s in (-1, 1) for q in (-1, 1)]; [box(.07, .95, .07, w, place(s * .17, 0, .5), .01) for s in (-1, 1)]
    lathe([(.0, -.07), (.4, -.07), (.42, -.04), (.42, .04), (.4, .07), (.0, .07)], stone(1.1, .05), 40, place(0, 0, .55, 0, 0, pi / 2)); tube([(-.3, 0, .55), (.32, 0, .55), (.32, .16, .55), (.44, .16, .55)], .02, IRON()); box(.36, .2, .1, dark(), place(0, -.55, .1), .02); places.sword((.1, .35, .02), (.5, 1, 0), .6)


def ingots(rnd, v):
    c = (((.72, .74, .78), .8), ((.8, .56, .16), .9))[v]; m = paint(c[0], .3, c[1]); box(.95, .7, .08, wood(.9), place(), .01)
    for z, (n, k) in enumerate(((5, 2), (4, 2), (3, 1))):
        for i in range(n):
            for j in range(k): at = place((i - (n - 1) / 2) * .17, (j - (k - 1) / 2) * .33, .08 + z * .085, rnd.uniform(-.04, .04)); o = add([(-.07, -.15, 0), (.07, -.15, 0), (.07, .15, 0), (-.07, .15, 0), (-.05, -.13, .08), (.05, -.13, .08), (.05, .13, .08), (-.05, .13, .08)], [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], m, at=at); b = o.modifiers.new("b", "BEVEL"); b.width = .01


def still(rnd, v):
    """Flasks joined by copper pipes over small fires: the alchemist's bench."""
    box(1.9, .8, .07, wood(.8), place(z=.72), .015); [box(.09, .09, .72, dark(), place(x * .85, y * .32), .01) for x in (-1, 1) for y in (-1, 1)]; cu = paint((.72, .32, .14), .28, .85)
    juice = ((.15, .75, .35), (.75, .2, .55), (.2, .5, .95), (.95, .6, .12)); X = (-.68, -.2, .28, .72)
    for i, x in enumerate(X):
        r = (.17, .13, .16, .12)[i]; y = (.08, -.12, .1, -.08)[i]; cyl(r * .7, .05, IRON(), place(x, y, .79)); lathe([(r * .6, 0), (r, r * .8), (r * .85, r * 1.5), (r * .25, r * 2), (r * .22, r * 2.6), (.0, r * 2.6)], mat(color=juice[(i + v) % 4], glow=tuple(q * .28 for q in juice[(i + v) % 4]), rough=.06), 28, place(x, y, .84))
        lathe([(r * .3, 0), (r * .3, .05), (.0, .06)], cu, 18, place(x, y, .84 + r * 2.6))
        if i < 3: q, yy = X[i + 1], (.08, -.12, .1, -.08)[i + 1]; tube([(x, y, .9 + r * 2.6), (x + .08, y, 1.36), ((x + q) / 2, (y + yy) / 2, 1.42), (q - .06, yy, 1.36), (q, yy, 1.24)], .022, cu)
    tube([(.72 + .1 * cos(a), .22 + .1 * sin(a), .82 + a * .012) for a in np.linspace(0, 6 * pi, 60)], .014, cu); [box(.2, .28, .005, CLOTH((.86, .8, .64)), place(-.45 + .5 * i, -.3, .795, .3 * i), 0) for i in range(2)]


def specimens(rnd, v):
    """Two steps of jars with things in them that faintly glow."""
    w = dark(); [box(1.7, .3, .05, w, place(0, y, z), .01) for y, z in ((.17, 1.15), (-.14, .7))]; [box(.06, .62, 1.2, w, place(x), .01) for x in (-.82, .82)]; box(1.7, .06, 1.2, w, place(0, .33), .01)
    for y, z, n in ((.16, 1.2, 7), (-.15, .75, 6)):
        for i in range(n):
            x = (i - (n - 1) / 2) * 1.5 / n; c = rnd.choice(((.2, .6, .3), (.65, .5, .12), (.55, .15, .2), (.25, .4, .7), (.5, .5, .42))); r = rnd.uniform(.07, .095); lathe([(.0, 0), (r, .01), (r, .2), (r * .8, .24), (.0, .24)], mat(color=c, glow=tuple(q * .3 for q in c), rough=.08), 22, place(x, y, z)); cyl(r * .62, .03, wood(1.2), place(x, y, z + .24))


def herb_rack(rnd, v):
    w = wood(1.05); [post(x * .85, y * .3, 1.8, .035, w) for x in (-1, 1) for y in (-1, 1)]; [tube([(-.95, y, 1.78), (.95, y, 1.78)], .025, w) for y in (-.3, 0, .3)]; C = ((.22, .36, .12), (.42, .42, .16), (.45, .2, .42), (.6, .42, .14), (.3, .24, .12))
    for y in (-.3, 0, .3):
        for i in range(7):
            x, c, P, K = -.75 + i * .25 + rnd.uniform(-.03, .03), rnd.choice(C), [], []; tube([(x, y, 1.8), (x, y, 1.62)], .014, rope())
            for k in range(60): a, L = k * 2.4, rnd.uniform(.12, .26); d = Vector((cos(a) * .6, sin(a) * .6, -.7)) * L; s = Vector((-sin(a), cos(a), 0)) * .016; o = Vector((x, y, 1.68)); P += [o, o + d * .6 + s, o + d, o + d * .6 - s]; K += [tuple(q * rnd.uniform(.7, 1.4) for q in c)] * 4
            add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(K))


def mortar(rnd, v): s = stone(1.1, .1); lathe([(.3, 0), (.24, .1), (.22, .25), (.42, .45), (.46, .72), (.38, .72), (.3, .5), (.0, .42)], s, 36); cyl(.33, .02, CLOTH((.2, .36, .12)), place(z=.55)); tube([(.02, .02, .55), (.3, .22, 1.05)], .06, wood(1.2), [1.25, 1])


def armillary(rnd, v):
    """Rings of the heavens on a dragon foot: an astronomer's room."""
    b = BRONZE(); g = gold(); lathe([(.62, 0), (.62, .1), (.5, .16), (.2, .2), (.12, .5), (.2, .62), (.0, .64)], stone(1.05, .1), 8, power=3, smooth=False); at = Matrix.Translation((0, 0, 1.25))
    for r, tilt, turn, w, m in ((.66, 0, 0, .028, b), (.6, .5, .6, .022, g), (.54, 1.05, 2.0, .022, b), (.48, .8, 3.6, .018, g)): R = at @ Matrix.Rotation(turn, 4, "Z") @ Matrix.Rotation(tilt, 4, "X"); tube([R @ Vector((r * cos(a), r * sin(a), 0)) for a in np.linspace(0, TAU, 65)], w, m)
    ball(.14, mat(color=(.12, .28, .4), rough=.25), at); [tube([(.12 * cos(a), .12 * sin(a), .6), (.62 * cos(a), .62 * sin(a), .95), (.67 * cos(a), .67 * sin(a), 1.25)], .03, b) for a in (0, pi / 2, pi, pi * 1.5)]


def lectern(rnd, v): w = red() if v else dark(); box(.5, .45, .08, w, place(), .02); box(.12, .12, .9, w, place(), .02); box(.72, .5, .05, w, place(0, 0, .95, 0, .25), .02); [sheet(lambda u, t, s=s: (s * (.02 + u * .29), (t - .5) * .4, 1.03 + (t - .5) * .1 + .035 * sin(u * pi * .8)), 14, 5, lambda u, t: (.86, .8, .66)) for s in (-1, 1)]; [box(.2, .012, .002, paint((.05, .04, .04)), place(s * .16, y, 1.07 + y * .25, 0, .25), 0) for s in (-1, 1) for y in (-.12, -.06, 0, .06, .12)]


def book_piles(rnd, v):
    for x, y, i in heap(6, .27):
        z = 0
        for k in range(rnd.randrange(2, 8)): h = rnd.uniform(.035, .065); a = rnd.uniform(-.5, .5) + i; box(.26, .19, h, CLOTH(tuple(q * rnd.uniform(.8, 1.4) for q in rnd.choice(BOOKS))), place(x, y, z, a), .008); box(.245, .175, h * .7, CLOTH((.82, .76, .6)), place(x + .012, y, z + h * .15, a), .002); z += h
    [tube([(.35 + .1 * i, -.5, .04), (.5 + .1 * i, -.2, .04)], .035, CLOTH((.82, .74, .55))) for i in range(3)]


# --- shrine, graveyard, prison, stable

def paper_burner(rnd, v):
    """A small brick pagoda in which paper money is burnt."""
    b = brick(1.0); lathe([(.62, 0), (.62, .15), (.5, .18), (.5, .95), (.0, .95)], b, 6, power=3, smooth=False); lathe([(.74, .92), (.5, 1.12), (.32, 1.2), (.0, 1.2)], mat(tex="roof_slates_02", scale=1.2, tint=(.25, .42, .36)), 6, power=8, lift=.12, smooth=False); lathe([(.3, 1.15), (.3, 1.5), (.0, 1.5)], b, 6, power=2, smooth=False); lathe([(.46, 1.46), (.2, 1.72), (.06, 1.82), (.09, 1.9), (.0, 2.0)], mat(tex="roof_slates_02", scale=1.2, tint=(.25, .42, .36)), 6, power=8, lift=.08, smooth=False)
    for k, (r, z, q, y) in enumerate(((.78, .95, .3, 1.24), (.5, 1.48, .06, 1.86))): [tube([(r * cos(a), r * sin(a), z + .1), ((r + q) / 2 * cos(a), (r + q) / 2 * sin(a), (z + y) / 2), (q * cos(a), q * sin(a), y)], .028, red()) for _, _, a in ring(6, 1, pi / 6)]
    ball(.09, gold(), place(z=1.98))
    box(.34, .5, .4, paint((.02, .015, .01)), place(0, -.32, .3), .02); embers(place(0, -.62, .06), .2, 16); [box(.08, .1, .004, CLOTH(((.85, .7, .3), (.5, .45, .4))[i % 2]), place(rnd.uniform(-.6, .6), -.7 + rnd.uniform(-.3, .2), .01 + .001 * i, i), 0) for i in range(22)]


def wish_tree(rnd, v):
    """A tree hung with red ribbons and wooden wish tablets."""
    leafy(rnd, v, (.11, .2, .05), (.27, .37, .1), 2.4, 4.6, .3, 24, 420, .095)
    for i in range(110):
        a, d = i * 2.4, 2.3 * math.sqrt((i + 1) / 110) * rnd.uniform(.8, 1.05); x, y, z = d * cos(a), d * sin(a), 4.75 - .32 * d * d * .8 + rnd.uniform(-.1, .25); b = rnd.uniform(0, TAU); L = rnd.uniform(.25, .5); c = ((.75, .05, .04), (.85, .12, .06), (.8, .55, .1))[i % 3 if i % 7 else 2]
        sheet(lambda u, t, x=x, y=y, z=z, b=b, L=L: (x + cos(b) * L * u - sin(b) * (t - .5) * .055, y + sin(b) * L * u + cos(b) * (t - .5) * .055, z - .25 * u * u + .03 * sin(u * 9 + x)), 9, 2, lambda u, t, c=c: c)
        if i % 9 == 0: box(.12, .17, .02, wood(1.4), place(x, y, z + .02, b), .005)


def fish_drum(rnd, v): lathe([(.42, 0), (.46, .06), (.36, .13), (.0, .13)], CLOTH((.5, .08, .05)), 32); ball(.34, red(), place(0, 0, .38) @ Matrix.Diagonal((1, .85, .85, 1))); box(.6, .05, .05, hole(), place(-.1, 0, .62), .02); [ball(.045, gold(), place(.16, s * .16, .63)) for s in (-1, 1)]; tube([(.2, -.52, .06), (-.35, -.5, .1)], .02, wood(1.2)); ball(.06, CLOTH((.7, .5, .2)), place(-.38, -.5, .1))


def family_tomb(rnd, v):
    """The horseshoe grave of a great family: a round mound held by a curved wall, a court and a name stone before it."""
    s = stone(1.05, .3); mound(rnd, v, (.17, .22, .08), 1.8, .75); A = np.linspace(-.25, pi + .25, 15)
    for a, b in zip(A, A[1:]): m = (a + b) / 2; box(1.75 * (b - a) + .02, .3, .55 + .5 * sin(max(0, min(pi, m))), s, place(1.72 * cos(m), 1.72 * sin(m), 0, m + pi / 2), .04)
    [box(.34, .34, .8, s, place(q * 1.75, -.55), .04) for q in (-1, 1)]; [ball(.17, s, place(q * 1.75, -.55, .95)) for q in (-1, 1)]; box(3.3, 1.0, .05, stone(.9, .2), place(0, -1.15), .02); box(.95, .22, 1.0, stone(.7, .1), place(0, -.75), .04); box(1.15, .34, .12, s, place(0, -.75, 1.0), .04); box(.7, .36, .3, s, place(0, -1.3), .03)
    [lathe([(.0, 0), (.05, .02), (.04, .12), (.0, .12)], red(), 12, place(q * .22, -1.3, .3)) for q in (-1, 1)]; bowl(place(0, -1.3, .3), .1, (.6, .5, .3))


def paper_house(rnd, v): [box(sx, sy, h, CLOTH(c), place(x, y, z), .01) for sx, sy, h, c, x, y, z in ((1.0, .7, .55, (.85, .78, .6), 0, 0, 0), (1.06, .05, .08, (.7, .1, .06), 0, -.36, .47), (.24, .03, .36, (.65, .1, .07), 0, -.36, 0))]; [sheet(lambda u, t, s=s: ((u - .5) * 1.3, s * t * .55, .95 - t * .42 + .1 * (2 * u - 1) ** 4 * t), 30, 8, lambda u, t: (.7, .1, .06) if t > .88 or u < .06 or u > .94 else (.16, .3, .5) if int(u * 14) % 2 else (.2, .36, .56)) for s in (-1, 1)]; tube([(-.66, 0, 1.03), (-.4, 0, .96), (.4, 0, .96), (.66, 0, 1.03)], .035, gold()); [(box(.12, .09, .34, CLOTH(((.7, .2, .3), (.2, .45, .4))[i % 2]), place(-.4 + .8 * i, -.8), .02), ball(.07, CLOTH((.85, .7, .58)), place(-.4 + .8 * i, -.8, .4)), box(.3, .1, .04, CLOTH(((.7, .2, .3), (.2, .45, .4))[i % 2]), place(-.4 + .8 * i, -.8, .26), .01)) for i in range(2)]




def straw_bed(rnd, v):
    straw(rnd, 1.7, .8, .02, 1500, .34); straw(rnd, 1.4, .6, .1, 900, .3)
    c = ((.3, .28, .24), (.24, .2, .16))[v]; sheet(lambda u, t: (-.15 + (u - .5) * 1.0 + .05 * sin(t * 9), (t - .5) * .72 + .04 * sin(u * 11), .19 + .025 * sin(u * 17 + t * 6) * sin(t * 13)), 50, 30, lambda u, t: tuple(q * (.8 + .3 * (int(t * 9) % 3 == 0)) for q in c)); bowl(place(1.0, -.35), .09, (.4, .28, .18))


def shackle_post(rnd, v):
    box(.34, .34, .14, stone(.9), place(), .03); box(.24, .24, 2.0, wood(.75), place(), .02); [lathe([(.175, z), (.19, z), (.19, z + .06), (.175, z + .06)], IRON(), 4, place(rz=pi / 4), smooth=False) for z in (1.6, .6)]
    for a in (.5, 2.4, 4.4): places.chain([(.15 * cos(a), .15 * sin(a), 1.6), (.4 * cos(a), .4 * sin(a), .7), (.62 * cos(a), .62 * sin(a), .05), (.85 * cos(a + .3), .85 * sin(a + .3), .04)], IRON(), .05); tube([(.95 * cos(a + .3) + .08 * cos(b), .95 * sin(a + .3) + .08 * sin(b), .04) for b in np.linspace(0, TAU, 14)], .018, IRON())


def iron_chair(rnd, v): w = dark(); box(.7, .7, .1, w, place(z=.45), .02); [box(.1, .1, .45, w, place(x * .28, y * .28), .01) for x in (-1, 1) for y in (-1, 1)]; box(.7, .09, .95, w, place(0, .33, .5), .02); [box(.1, .62, .07, w, place(s * .34, 0, .78), .01) for s in (-1, 1)]; [lathe([(.07, 0), (.085, 0), (.085, .09), (.07, .09)], IRON(), 18, place(s * .34, y, .84, 0, pi / 2)) for s in (-1, 1) for y in (-.2, -.02)]; [lathe([(.02, 0), (.0, .07)], IRON(), 8, place(x * .13, y * .13, .55)) for x in range(-2, 3) for y in range(-2, 2)]


def saddle_rack(rnd, v):
    w = wood(); [post(s * .85, 0, .95, .05, w) for s in (-1, 1)]; tube([(-1.0, 0, .95), (1.0, 0, .95)], .06, w); [box(.1, .7, .07, w, place(s * .85), .01) for s in (-1, 1)]
    for i, x in enumerate((-.42, .42)):
        c = ((.3, .13, .06), (.18, .09, .05))[(i + v) % 2]; b = ((.55, .1, .07), (.1, .24, .38))[(i + v) % 2]
        sheet(lambda u, t, x=x: (x + (u - .5) * .72, .42 * sin((t - .5) * 2.6), 1.03 - .5 * abs(t - .5) ** 1.5 * 2), 24, 30, lambda u, t, b=b: (.75, .58, .22) if min(u, 1 - u, t, 1 - t) < .07 else b)
        sheet(lambda u, t, x=x: (x + (u - .5) * .5, .3 * sin((t - .5) * 2.6), 1.1 + .16 * (2 * u - 1) ** 2 - .42 * abs(t - .5) ** 1.6 * 2), 24, 24, lambda u, t, c=c: tuple(q * (.8 + .5 * abs(u - .5)) for q in c)); [tube([(x, s * .3, .85), (x + .02, s * .42, .5)], .014, dark()) for s in (-1, 1)]


def manger(rnd, v): w = wood(.95); [tube([(x * .85, -.3, 0), (x * .85, .3, .75)], .04, w) for x in (-1, 1)]; [tube([(x * .85, .3, 0), (x * .85, -.3, .75)], .04, w) for x in (-1, 1)]; [sheet(lambda u, t, s=s: ((u - .5) * 1.9, s * (.06 + .36 * t), .32 + .45 * t), 20, 5, lambda u, t: (1, 1, 1), w) for s in (-1, 1)]; straw(rnd, 1.7, .5, .62, 1500, .3); straw(rnd, 1.5, .3, .72, 700, .25)


# --- market, harbour, tea house, theatre

def trade_stall(rnd, v, goods="lanterns", a=(.62, .1, .06), b=(.56, .49, .36), sx=2.7):
    """The market stall of a trade; its goods lie in front of the striped roof."""
    places.stall_with(rnd, v, goods, a, b, sx)
    for i in range(6):
        for j in range(2):
            x, y = -sx / 2 + .28 + i * (sx - .56) / 5, -.32 - j * .45; k = i * 3 + j + v
            if goods == "lanterns": places.lantern(x, y, 1.02, ((.95, .22, .06), (.95, .6, .15), (.3, .7, .5), (.85, .3, .5))[k % 4], .15)
            elif goods == "buns": lathe([(.16, 0), (.19, 0), (.19, .1), (.16, .1), (.16, .03)], cane(), 26, place(x, y, .86)); [ball(.06, CLOTH(((.88, .84, .75), (.8, .5, .2))[k % 2]), place(x + p, y + q, .93), .7) for p, q, _ in heap(6, .065)]
            elif goods == "masks": c = ((.85, .82, .76), (.7, .07, .05), (.1, .25, .45), (.75, .55, .12), (.08, .08, .09))[k % 5]; ball(.16, paint(c, .35), place(x, y, .88) @ Matrix.Diagonal((.82, 1.1, .5, 1))); [ball(.028, paint((.02, .02, .02)), place(x + s * .055, y + .03, .955)) for s in (-1, 1)]; box(.1, .02, .02, paint((.6, .05, .04) if k % 5 != 1 else (.9, .85, .7)), place(x, y - .08, .94), .008)
            elif goods == "books": [box(.27, .2, .05, CLOTH(tuple(q * rnd.uniform(.9, 1.5) for q in rnd.choice(BOOKS))), place(x, y, .86 + n * .055, rnd.uniform(-.2, .2)), .006) for n in range(1 + k % 3)]
            elif goods == "jewels": box(.3, .3, .03, CLOTH((.12, .05, .16)), place(x, y, .86), .01); [ball(.024, mat(color=rnd.choice(((.1, .7, .4), (.8, .1, .15), (.2, .4, .9), (.9, .7, .2), (.85, .85, .9))), rough=.05), place(x + p, y + q, .91)) for p, q, _ in heap(9, .045)]


def net_frame(rnd, v):
    """Nets hung to dry between poles."""
    w = wood(); [post(s * 1.35, 0, 1.9, .05, w) for s in (-1, 1)]; tube([(-1.45, 0, 1.88), (1.45, 0, 1.88)], .035, w); r = mat(tex="rough_wood", scale=3, tint=((1.1, 1.0, .75), (.6, .9, .95))[v]); f = lambda u, t: (-1.25 + 2.5 * u, (t - .5) * 1.5 * (.75 + .25 * sin(u * 9)), 1.9 - 1.75 * abs(t - .5) * (.8 + .2 * sin(u * 7)))
    for i in range(27): tube([f(i / 26, t) for t in np.linspace(0, 1, 15)], .008, r)
    for t in np.linspace(0, 1, 19): tube([f(u, t) for u in np.linspace(0, 1, 27)], .008, r)
    [ball(.05, wood(1.5), place(*f(i / 9, s))) for i in range(10) for s in (0, 1)]


def upturned_boat(rnd, v, L=3.6, W=1.35):
    c = ((.42, .28, .18), (.16, .28, .32))[v]
    sheet(lambda u, t: ((u - .5) * L, W / 2 * sin((t - .5) * pi) * (1 - (2 * abs(u - .5)) ** 2.4), .2 + .62 * cos((t - .5) * pi) ** .8 * (1 - .75 * (2 * abs(u - .5)) ** 3)), 70, 60, lambda u, t: tuple(q * (.55 if int(t * 18) != int(t * 18 + .12) else .85 + .3 * ((int(t * 18) * 7) % 5) / 5) for q in c)); tube([((u - .5) * L * .98, 0, .24 + .62 * (1 - .75 * (2 * abs(u - .5)) ** 3)) for u in np.linspace(0, 1, 24)], .035, dark()); [box(.14, 1.5, .2, wood(), place(x), .02) for x in (-.9, .9)]
    [cyl(.1, .02, wood(1.4), place(-.4 + .7 * i, .2, .73 - .02 * i)) for i in range(2)]


def cargo_bales(rnd, v):
    for x, y, i in heap(5, .42):
        a = i * .9; c = ((.62, .5, .32), (.48, .42, .34), (.56, .34, .2))[(i + v) % 3]; at = place(x, y, 0 if i else .5, a); box(.72, .5, .5, mat(tex="rough_wood", scale=2.5, tint=tuple(q * 2.2 for q in c)), at, .1); [tube([at @ Vector(p) for p in ((o, -.26, .0), (o, -.255, .5), (o, .255, .5), (o, .26, 0))], .014, rope()) for o in (-.2, .2)]


def kettle_stove(rnd, v):
    """The tea master's stove: kettles on small fires, cups set out in front."""
    b = mat(tex="clay_plaster", scale=.7, tint=(.95, .7, .5)); box(1.8, .7, .7, b, place(), .06); box(1.86, .3, .05, wood(1.1), place(0, -.36, .66), .01)
    for i, x in enumerate((-.6, 0, .6)): cyl(.21, .02, paint((.03, .02, .02)), place(x, .08, .7)); embers(place(x, .08, .71), .19, 14); m = (IRON(), clay((.3, .12, .07)), BRONZE())[(i + v) % 3]; lathe([(.0, 0), (.13, .01), (.17, .1), (.1, .2), (.04, .22), (.04, .26), (.0, .27)], m, 28, place(x, .08, .76)); tube([(x + .13, .08, .86), (x + .28, .08, .99)], .02, m); tube([(x + .1 * cos(a), .08, 1.0 + .12 * sin(a)) for a in np.linspace(0, pi, 10)], .012, m)
    [bowl(place(-.78 + i * .195, -.4, .71), .055) for i in range(9)]


def tea_bar(rnd, v): box(2.4, .6, .9, dark(), place(), .02); box(2.5, .72, .06, wood(1.2), place(z=.9), .02); [lathe([(.0, 0), (.1, 0), (.12, .12), (.08, .2), (.0, .2)], clay(((.3, .12, .07), (.1, .22, .2), (.5, .42, .28))[(i + v) % 3]), 22, place(-1.05 + i * .24, .17, .96)) for i in range(5)]; [cyl(.09, .012, CLOTH((.3, .38, .12) if i % 2 else (.4, .22, .1)), place(.35 + i * .24, .17, .97)) for i in range(4)]; [bowl(place(.35 + i * .24, .17, .955), .11, (.5, .36, .22)) for i in range(4)]; [bowl(place(-.95 + i * .2, -.18, .96), .055) for i in range(6)]; box(.5, .3, .03, cane(), place(.75, -.17, .96), .01)


def costume_rack(rnd, v):
    w = wood(); [tube([(s * 1.0, q * .3, 0), (s * 1.0, 0, 1.75)], .035, w) for s in (-1, 1) for q in (-1, 1)]; tube([(-1.1, 0, 1.75), (1.1, 0, 1.75)], .03, w); C = ((.65, .07, .06), (.8, .6, .15), (.1, .28, .5), (.85, .8, .7), (.35, .12, .42), (.1, .42, .32), (.75, .3, .45))
    for i in range(8): x = -.84 + i * .24; c = C[(i + v * 3) % 7]; sheet(lambda u, t, x=x: (x + (u - .5) * .17 + .03 * sin(t * 12), (t - .5) * (1.0 - .1 * sin(u * 6)), 1.8 - 1.1 * abs(t - .5) ** 1.3 + .02 * sin(u * 20)), 12, 40, lambda u, t, c=c: (.85, .66, .22) if abs(abs(t - .5) - .42) < .035 else c)


def opera_masks(rnd, v):
    """A stand of painted opera faces beside the stage."""
    w = red(); box(1.9, .12, 1.5, w, place(0, .25, .1) @ Matrix.Rotation(-.55, 4, "X"), .02); [post(s * .85, .55, 1.0, .04, dark()) for s in (-1, 1)]; C = ((.85, .82, .76), (.7, .07, .05), (.08, .22, .5), (.78, .56, .1), (.07, .07, .08), (.1, .42, .3)); T = place(0, .25, .1) @ Matrix.Rotation(-.55, 4, "X")
    for j in range(2):
        for i in range(4): c = C[(i + j * 4 + v) % 6]; d = C[(i + j * 4 + v + 2) % 6]; at = T @ place(-.69 + i * .46, -.08, .45 + j * .62, 0, pi / 2); ball(.2, paint(c, .35), at @ Matrix.Diagonal((.8, 1.1, .4, 1))); [ball(.05, paint(d, .4), at @ place(s * .07, .05, .06) @ Matrix.Diagonal((1.2, .7, .5, 1))) for s in (-1, 1)]; ball(.035, paint(d, .4), at @ place(0, -.12, .06) @ Matrix.Diagonal((1.6, .6, .5, 1))); ball(.05, paint(d, .4), at @ place(0, .15, .05) @ Matrix.Diagonal((.6, 1.2, .5, 1)))


def bench_rows(rnd, v): [(box(2.7, .3, .07, wood(rnd.uniform(.85, 1.2)), place(rnd.uniform(-.05, .05), y, .42, rnd.uniform(-.02, .02)), .015), [box(.07, .26, .42, dark(), place(x, y), .01) for x in (-1.1, 0, 1.1)]) for y in (-.85, 0, .85)]


# --- garden, farm, mine, camp, sect

def raked_garden(rnd, v, sx=4.4, sy=3.0):
    """Raked gravel round a few standing stones."""
    n, m = 300, 205; X, Y = np.meshgrid(np.linspace(-sx / 2, sx / 2, n), np.linspace(-sy / 2, sy / 2, m)); S = ((-1.1, .35, .5), (.9, -.45, .42), (1.35, .6, .28)) if v == 0 else ((1.0, .3, .52), (-.7, -.5, .36), (-1.5, .65, .26))
    d = np.min([np.hypot(X - x, Y - y) - r for x, y, r in S], 0); line = np.where(d < .55, np.sin(d * 52), np.sin(Y * 52)); k = .9 + .16 * line + .06 * soft_noise((m, n), 40, 7)
    field(.03 + .018 * line, sx / (n - 1), mat(attr=True, rough=.9), np.stack([.74 * k, .72 * k, .66 * k], -1)); [box(a, b, .14, stone(.85, .3), place(x, y), .02) for a, b, x, y in ((sx + .3, .15, 0, sy / 2 + .07), (sx + .3, .15, 0, -sy / 2 - .07), (.15, sy, sx / 2 + .07, 0), (.15, sy, -sx / 2 - .07, 0))]
    for x, y, r in S: rock_block(r * 1.6, r * 1.25, r * 1.7, stone(rnd.uniform(.75, 1), .5), place(x, y, 0, rnd.uniform(0, 3)), rnd); [ball(.1, CLOTH((.1, .17, .04)), place(x + (r + .05) * cos(a), y + (r + .02) * sin(a), .04), .5) for a in np.linspace(0, TAU, 9)[:-1] if rnd.random() < .6]


def scholar_stone(rnd, v):
    """A pierced garden rock on its foot, the pride of a courtyard."""
    lathe([(.75, 0), (.78, .12), (.68, .2), (.0, .2)], stone(.95, .2), 8, power=3, smooth=False); s = mat(tex="worn_rock_natural_01", scale=.9, tint=((.95, 1.0, 1.02), (.55, .6, .64))[v], moss=.1)
    for x, y, r, h in ((-.12, .05, .42, 1.9), (.28, -.1, .3, 1.45), (-.38, -.18, .24, 1.1)): worn([(.0, .15), (r * .8, .15), (r * .6, h * .3), (r * 1.15, h * .55), (r * .8, h * .8), (r * .4, h), (.0, h * 1.02)], s, place(x, y), .5, .22); [ball(.07, hole(), place(x + r * .5 * cos(a), y + r * .5 * sin(a), h * .93), .6) for a in (v + x * 9, v + x * 9 + 2.4)]


def arbour(rnd, v, leaf=(.12, .22, .06), bloom=((.42, .28, .68), (.62, .48, .85), (.32, .2, .55))):
    """A wooden walk under hanging blossom."""
    w = wood(.85); [post(x * 1.25, y * .75, 2.2, .06, w) for x in (-1, 0, 1) for y in (-1, 1)]; [tube([(-1.5, y * .75, 2.2), (1.5, y * .75, 2.2)], .05, w) for y in (-1, 1)]; [box(.07, 2.1, .08, w, place(-1.4 + i * .35, 0, 2.24), .01) for i in range(9)]; P, C = [], []
    for i in range(5200):
        x, y = rnd.uniform(-1.6, 1.6), rnd.uniform(-1.05, 1.05); q = .5 + .5 * sin(x * 4.1 + v * 2) * cos(y * 3.3 + x); b = rnd.random() < .62 * q + .1
        if rnd.random() > .35 + .65 * q: continue
        z = 2.32 + rnd.uniform(-.05, .22) - (.4 * rnd.random() if b else 0); a = rnd.uniform(0, TAU); L = .05 if b else .1; d = Vector((cos(a), sin(a), rnd.uniform(-.3, .5))) * L; s = Vector((-sin(a), cos(a), 0)) * L * .4; o = Vector((x, y, z)); k = rnd.uniform(.7, 1.35); P += [o - d, o + s, o + d, o - s]; C += [tuple(g * k for g in (rnd.choice(bloom) if b else leaf))] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def topiary(rnd, v):
    P, C = [], []
    for z0, r in (((.45, .5),) if v == 0 else ((.35, .5), (.95, .36), (1.4, .22))):
        for i in range(int(9000 * r * r * 3)): u, t = rnd.uniform(-.6, 1), rnd.uniform(0, TAU); q = math.sqrt(1 - u * u); n = Vector((q * cos(t), q * sin(t), u)); o = Vector((0, 0, z0)) + n * r * rnd.uniform(.95, 1.03); s = n.cross(Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)))).normalized() * .035; e = n.cross(s).normalized() * .022 + n * .015; k = rnd.uniform(.6, 1.35) * (.7 + .4 * u); P += [o - s, o + e, o + s, o - e]; C += [tuple(g * k for g in (.12, .24, .05))] * 4
        ball(r * .94, paint((.03, .06, .015)), place(0, 0, z0))
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C)); post(0, 0, .5, .05, bark())


def koi_pool(rnd, v):
    s = stone(1.0, .35); [rock_block(.4, .32, .26, stone(rnd.uniform(.8, 1.1), .4), place(1.35 * cos(a) * (1 + .1 * sin(3 * a + v)), 1.0 * sin(a), 0, a), rnd) for a in np.linspace(0, TAU, 23)[:-1]]; cyl(1.25, .1, mat(color=(.05, .15, .15), rough=.6), place() @ Matrix.Diagonal((1, .74, 1, 1)), 48)
    for i in range(7): a, x, y = i * 2.4, .8 * cos(i * 2.4) * (i % 3 + 1) / 3, .55 * sin(i * 2.4) * (i % 3 + 1) / 3; c = ((.9, .3, .06), (.88, .85, .8), (.92, .55, .1))[i % 3]; places.fish((x, y, .125), a + 1.2, .75, c)
    for x, y, i in heap(5, .16): lathe([(.0, .13), (.13, .125), (.14, .14)], paint((.1, .24 + .03 * (i % 3), .07)), 20, place(x + .75, y + .35))


def plough(rnd, v): w = wood(.9); tube([(-1.25, 0, .5), (-.3, 0, .42), (.5, 0, .3)], .055, w); tube([(.3, 0, .1), (.75, 0, .7), (1.2, .0, .95)], .045, w); tube([(1.15, -.2, .93), (1.15, .2, .93)], .025, w); sheet(lambda u, t: (.05 + u * .45 - t * .2, (t - .3) * .36, .06 + .3 * t + .05 * sin(u * 3)), 14, 12, lambda u, t: (1, 1, 1), IRON()); tube([(-1.25, -.55, .5), (-1.25, .55, .5)], .035, w); [tube([(-1.25, s * .55, .5), (-1.5, s * .55, .3)], .02, rope()) for s in (-1, 1)]


def pumpkins(rnd, v):
    P, C = [], []
    for i in range(90): a, d = i * 2.4, 1.15 * math.sqrt(i / 90); o = Vector((d * cos(a), d * sin(a), rnd.uniform(.08, .2))); k = rnd.uniform(.7, 1.3); r = rnd.uniform(.1, .17); q = len(P); P += [o + Vector((r * cos(b) * (1 + .18 * cos(5 * b)), r * sin(b) * (1 + .18 * cos(5 * b)), .03 * cos(b * 2))) for b in np.linspace(0, TAU, 21)[:-1]]; C += [(.06 * k, .13 * k, .03 * k)] * 20
    add(P, np.arange(len(P)).reshape(-1, 20), mat(attr=True), np.array(C))
    for i in range(8): a, d, r = i * 2.4 + v, .34 * math.sqrt(i + .3), rnd.uniform(.19, .32); c = ((.62, .17, .02), (.6, .3, .04), (.2, .24, .08))[(i + v) % 3 if i % 3 == 0 else 0]; o = lathe([(.02, r * .3), (r * .6, .02), (r, r * .55), (r * .65, r * 1.05), (.03, r * .95)], paint(c, .5), 40, place(d * cos(a), d * sin(a), .06), flute=.14); tube([(d * cos(a), d * sin(a), r + .02), (d * cos(a) + .05, d * sin(a), r + .13)], .018, paint((.25, .3, .1)))


def drying_mats(rnd, v):
    """Round trays with peppers, grain and fruit set out in the sun."""
    for i, (x, y) in enumerate(((-.55, -.5), (.55, -.55), (-1.05, .5), (.02, .48), (1.08, .5))):
        c = ((.68, .06, .03), (.8, .6, .2), (.75, .35, .08), (.3, .34, .14), (.86, .8, .62))[(i + v) % 5]; r = rnd.uniform(.4, .52); lathe([(.0, .1), (r, .1), (r + .02, .16), (r - .01, .16), (r - .02, .12)], cane(), 36, place(x, y)); P, C = [], []
        for _ in range(900): a, d = rnd.uniform(0, TAU), (r - .05) * math.sqrt(rnd.random()); b = rnd.uniform(0, TAU); p = Vector((x + d * cos(a), y + d * sin(a), .13 + rnd.uniform(0, .03))); e = Vector((cos(b), sin(b), 0)) * .028; s = Vector((-sin(b), cos(b), .2)) * .011; k = rnd.uniform(.65, 1.35); P += [p - e, p + s, p + e, p - s]; C += [tuple(q * k for q in c)] * 4
        add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def windlass(rnd, v):
    """The mouth of a shaft with its rope drum."""
    m = wood(.85); [box(1.7, .16, .22, m, place(0, y), .02) for y in (-.72, .72)]; [box(.16, 1.6, .22, m, place(x), .02) for x in (-.78, .78)]; box(1.4, 1.28, .02, hole(), place(z=.05), 0); [tube([(s * .78, q * .45, .2), (s * .78, 0, 1.2)], .055, m) for s in (-1, 1) for q in (-1, 1)]; tube([(-1.0, 0, 1.2), (1.0, 0, 1.2)], .035, m); lathe([(.13, -.42), (.13, .42), (.0, .42)], wood(1.1), 20, place(0, 0, 1.2, 0, 0, pi / 2)); [lathe([(.13, -.02), (.155, 0), (.13, .02)], rope(), 20, place(-.24 + i * .05, 0, 1.2, 0, 0, pi / 2)) for i in range(9)]; tube([(0, -.15, 1.2), (.0, -.15, .1)], .018, rope()); tube([(1.0, 0, 1.2), (1.0, .3, 1.1), (1.18, .3, 1.1)], .025, IRON())


def ore_heap(rnd, v): c = ((.72, .5, .18), (.45, .62, .8))[v]; [rock_block(k, k * .8, k * .7, stone(rnd.uniform(.55, .85), 0), place(x, y, max(0, .3 - .3 * math.hypot(x, y)), i, i), rnd) for x, y, i in heap(30, .155) for k in (rnd.uniform(.18, .32),)]; [ball(rnd.uniform(.03, .055), paint(c, .25, .85), place(x + .05, y, .22 + max(0, .3 - .3 * math.hypot(x, y)))) for x, y, i in heap(26, .16)]; tube([(-.9, -.6, .05), (.1, -.85, .1)], .025, wood(1.2)); tube([(.0, -1.05, .1), (.12, -.82, .12), (.12, -.6, .1)], .025, IRON())


def yurt(rnd, v, r=2.0):
    """A round felt tent of the steppe with its smoke ring."""
    c, d = ((.78, .74, .64), (.62, .2, .1)) if v == 0 else ((.55, .47, .36), (.16, .3, .42)); T = [(r, 0), (r * 1.01, 1.4), (r * .97, 1.5), (r * .55, 2.2), (r * .2, 2.5)]
    def f(u, t): i = min(3, int(t * 4)); k = t * 4 - i; q = T[i][0] * (1 - k) + T[i + 1][0] * k; z = T[i][1] * (1 - k) + T[i + 1][1] * k; a = u * TAU; q *= 1 + .012 * abs(sin(a * 9)); return (q * cos(a), q * sin(a), z)
    def col(u, t): R = math.hypot(*f(u, t)[:2]) / r; k = .82 + .2 * abs(sin(u * pi * 18)) ** .5; return tuple(q * k for q in (d if .84 < R < .93 or .30 < R < .36 else c))
    sheet(f, 217, 60, col); lathe([(.4, 2.48), (.45, 2.55), (.36, 2.6), (.33, 2.5)], wood(.8), 32); cyl(.34, .02, paint((.03, .025, .02)), place(z=2.46)); [tube([(-.36, y, 2.56), (.36, y, 2.56)], .02, wood(.8)) for y in (-.12, .12)]; [tube([(.45 * cos(a), .45 * sin(a), 2.56), (r * 1.02 * cos(a), r * 1.02 * sin(a), 1.5), (r * 1.25 * cos(a), r * 1.25 * sin(a), 0)], .014, rope()) for a in np.linspace(.2, TAU + .2, 10)[:-1]]; box(.95, .12, 1.45, red(), place(0, -r * 1.02), .02)


def command_tent(rnd, v):
    """The general's square tent: a striped roof over red poles."""
    c, d = (((.55, .08, .06), (.78, .6, .22)), ((.12, .2, .34), (.75, .74, .7)))[v]; R = 2.2
    def f(u, t): a = u * TAU; k = 1 / max(abs(cos(a)), abs(sin(a))); q = R * t; return (q * k * cos(a), q * k * sin(a), 3.4 - 1.25 * t ** .72 + .1 * (k - 1) * t)
    sheet(f, 289, 40, lambda u, t: d if t > .93 or .60 < t < .64 else tuple(q * (.85 + .2 * abs(sin(u * TAU * 8))) for q in (c if int(u * 16) % 2 == 0 else tuple(x * .72 for x in c)))); [box(2 * R - .3 if x == 0 else .05, .05 if x == 0 else 2 * R - .3, 2.1, CLOTH(tuple(q * .8 for q in c)), place(x * (R - .15), y * (R - .15)), .01) for x, y in ((0, 1), (1, 0), (-1, 0))]; [post(x * (R - .1), y * (R - .1), 2.2, .06, red()) for x in (-1, 1) for y in (-1, 1)]; lathe([(.12, 3.38), (.16, 3.46), (.05, 3.55), (.07, 3.64), (.0, 3.8)], gold(), 20)


def cook_pot(rnd, v): [tube([(.75 * cos(a), .75 * sin(a), 0), (.03 * cos(a), .03 * sin(a), 1.5)], .035, wood(.9)) for a in (.4, 2.5, 4.6)]; tube([(0, 0, 1.5), (0, 0, .75)], .014, IRON()); lathe([(.0, .3), (.2, .32), (.32, .48), (.33, .62), (.36, .64), (.36, .67), (.3, .66), (.29, .58)], IRON(), 34); cyl(.295, .02, paint(((.5, .3, .12), (.45, .42, .2))[v], .15), place(z=.57)); [ball(.045, CLOTH(((.65, .28, .08), (.3, .42, .15), (.7, .6, .42))[i % 3]), place(x, y, .59), .6) for x, y, i in heap(13, .07)]; embers(place(z=.05), .3, 26); [tube([(.65 * cos(a), .65 * sin(a), .06), (.12 * cos(a), .12 * sin(a), .1)], .05, bark(.7)) for a in np.linspace(0, TAU, 8)[:-1]]; tube([(.1, .1, .62), (.5, .42, .95)], .016, wood(1.2))


def spear_rack(rnd, v):
    w = wood(.9); [box(1.8, .09, .09, w, place(0, y, z), .01) for y, z in ((.3, 1.15), (-.25, .3))]; [tube([(s * .85, -.35, 0), (s * .85, .38, 1.3)], .045, w) for s in (-1, 1)]; [tube([(s * .85, .7, 0), (s * .85, .33, 1.15)], .04, w) for s in (-1, 1)]
    for i in range(8): x = -.7 + i * .2; tube([(x, -.6, .02), (x, .62, 1.75)], .018, wood(1.3 - .5 * (i % 2 == v))); d = Vector((0, 1.22, 1.73)).normalized(); lathe([(.0, 0), (.045, .06), (.03, .16), (.0, .32)], IRON(), 4, Matrix.Translation(Vector((x, .62, 1.75))) @ Vector((0, 0, 1)).rotation_difference(d).to_matrix().to_4x4()); ball(.045, CLOTH((.7, .07, .05)), place(x, .6, 1.71))


def star_floor(rnd, v, r=2.2):
    """A round floor with the lodges of the moon inlaid in it."""
    lathe([(.0, 0), (r, 0), (r, .05), (r - .04, .08), (.0, .08)], stone(.62, .1), 64, smooth=False); lathe([(.0, .08), (r - .3, .08), (r - .32, .088), (.0, .088)], paint((.035, .06, .13), .35), 64, smooth=False); g = gold(); z = .095
    for k in (r - .28, r - .75, r * .32): tube([(k * cos(a), k * sin(a), z) for a in np.linspace(0, TAU, 81)], .014, g)
    [tube([(r * .32 * cos(a), r * .32 * sin(a), z), ((r - .28) * cos(a), (r - .28) * sin(a), z)], .007, g) for a in np.linspace(0, TAU, 29)[:-1]]
    for i in range(28):
        a = TAU * (i + .5) / 28; q = [(r * k * cos(a + o), r * k * sin(a + o), z) for k, o in ((rnd.uniform(.42, .8), rnd.uniform(-.09, .09)) for _ in range(rnd.randrange(2, 5)))]; tube(q, .006, paint((.6, .75, .9))); [ball(rnd.uniform(.022, .04), glow((.75, .85, 1.0), .7), place(*p), .5) for p in q]
    for s, c in ((1, (.85, .86, .84)), (-1, (.05, .055, .07))): add([(0, 0, .1)] + [(r * .27 * cos(a), r * .27 * sin(a), .1) for a in np.linspace(0, pi * s, 30)], [tuple(range(31))[::s]], paint(c, .3))


def bath_tub(rnd, v): w = wood(1.2); lathe([(.72, 0), (.78, .62), (.72, .62), (.7, .3)], w, 40, place() @ Matrix.Diagonal((1.25, 1, 1, 1)), flute=.02); [lathe([(.745 + z * .06, z), (.765 + z * .06, z), (.765 + z * .06, z + .05), (.745 + z * .06, z + .05)], dark(), 40, place() @ Matrix.Diagonal((1.25, 1, 1, 1))) for z in (.12, .45)]; cyl(.735, .52, mat(color=(.2, .4, .4), rough=.6), place() @ Matrix.Diagonal((1.25, 1, 1, 1)), 40); [ball(.035, CLOTH((.85, .3, .38)), place(rnd.uniform(-.7, .7), rnd.uniform(-.5, .5), .525), .25) for _ in range(26)]; box(.24, .55, .05, w, place(1.1, 0, .3), .01); sheet(lambda u, t: (.75 + .28 * u, (t - .5) * .4, .67 - .5 * max(0, u - .7)), 12, 8, lambda u, t: (.82, .78, .7))


# --- trees and rocks of a climate

def dragon_tree(rnd, v, R=1.9, H=3.9):
    """An umbrella of stiff grey-green swords on forked boughs."""
    b = bark(1.5); tube([(0, 0, 0), (.02, .03, H * .5)], .3, b, [1.25, .9]); P, C = [], []
    for x, y, i in heap(24, R / math.sqrt(24)):
        d = math.hypot(x, y); o = Vector((x, y, H - .16 * d * d + rnd.uniform(-.08, .08))); m = Vector((x * .45, y * .45, H * .72)); tube([(0, 0, H * .48), m, o], .11, b, [1, .7, .5])
        for k in range(64): a, up = k * 2.4, .2 + 1.2 * k / 64; L = rnd.uniform(.36, .5); e = Vector((cos(a) * cos(up), sin(a) * cos(up), sin(up) * .8)) * L; s = Vector((-sin(a), cos(a), 0)) * .026; g = rnd.uniform(.65, 1.3) * (.7 + .4 * k / 64); P += [o - s, o + s, o + e]; C += [(.17 * g, .26 * g, .12 * g)] * 3
    add(P, np.arange(len(P)).reshape(-1, 3), mat(attr=True, rough=.45), np.array(C))


def tree_fern(rnd, v): palm(rnd, v, 15, 1.7, 2.3)


def persimmon(rnd, v): leafy(rnd, v, (.3, .14, .03), (.55, .3, .05), 1.9, 3.5, .18, 20, 300, .085, bare=.15); [ball(rnd.uniform(.06, .08), paint((.88, .3, .03), .35), place(d * cos(a), d * sin(a), 3.75 - .25 * d * d + rnd.uniform(-.1, .1))) for i in range(70) for a, d in ((i * 2.4, 1.75 * math.sqrt(rnd.random())),)]


def bloom_bush(rnd, v, leaf=(.07, .17, .04), bloom=((.75, .08, .2), (.85, .3, .42)), R=.85, H=.75, n=46, size=.075):
    """A round bush in flower: camellia, azalea, hydrangea by the colours in props.json."""
    P, C = [], []
    for i in range(5200): u, t = rnd.uniform(-.1, 1), rnd.uniform(0, TAU); q = math.sqrt(1 - u * u); k = R * (1 + .16 * sin(3 * t + v * 2) + .1 * sin(7 * t)) * rnd.uniform(.72, 1.04); o = Vector((k * q * cos(t), k * q * sin(t), H * u * k / R)); a = rnd.uniform(0, TAU); e = Vector((cos(a), sin(a), rnd.uniform(-.2, .6))) * .06; s = Vector((-sin(a), cos(a), 0)) * .026; g = rnd.uniform(.6, 1.4) * (.55 + .6 * u); P += [o - e, o + s, o + e, o - s]; C += [tuple(c * g for c in leaf)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True, rough=.45), np.array(C)); ball(R * .8, paint((.02, .04, .012)), place() , H / R)
    for i in range(n): u, t = rnd.uniform(.12, 1), i * 2.4; q = math.sqrt(1 - u * u); k = R * (1 + .16 * sin(3 * t + v * 2)) * 1.0; c = bloom[i % len(bloom)]; [ball(size * .55, CLOTH(tuple(x * rnd.uniform(.85, 1.15) for x in c)), place(k * q * cos(t) + size * .6 * cos(b), k * q * sin(t) + size * .6 * sin(b), H * u + .02), .6) for b in np.linspace(0, TAU, 6)[:-1]]


def karst(rnd, v):
    """A limestone needle, green on top."""
    m = mat(tex="worn_rock_natural_01", scale=.5, tint=(.92, .96, .95), moss=.4)
    for x, y, i in heap(5 + v, .55): r, h = rnd.uniform(.45, .7), rnd.uniform(2.2, 3.6) - .2 * i; worn([(.0, 0), (r * 1.25, 0), (r * 1.1, h * .3), (r, h * .6), (r * .75, h * .85), (r * .35, h), (.0, h * 1.02)], m, place(x, y), .5, .45)
    P, C = [], []
    for i in range(1500): a, d = i * 2.4, 1.0 * math.sqrt(rnd.random()); o = Vector((d * cos(a), d * sin(a), 3.1 - .9 * d + rnd.uniform(-.3, .3))); b = rnd.uniform(0, TAU); e = Vector((cos(b), sin(b), .4)) * .09; s = Vector((-sin(b), cos(b), 0)) * .035; g = rnd.uniform(.6, 1.4); P += [o - e, o + s, o + e, o - s]; C += [(.13 * g, .22 * g, .05 * g)] * 4
    add(P, np.arange(len(P)).reshape(-1, 4), mat(attr=True), np.array(C))


def basalt(rnd, v, t=(.42, .47, .52)):
    """Six-sided columns broken off at different heights."""
    r = .27
    for i in range(-4, 5):
        for j in range(-4, 5):
            x, y = r * 1.75 * (i + (j % 2) * .5), r * 1.52 * j; d = math.hypot(x * (1 + .25 * v), y * 1.25)
            if d > 1.35 + rnd.uniform(-.25, .2): continue
            h = max(.25, 2.1 - 1.15 * d + rnd.uniform(-.4, .4)); q = rnd.uniform(.8, 1.2); lathe([(r * .98, 0), (r * .98, h - .03), (r * .92, h), (.0, h + rnd.uniform(-.02, .03))], mat(tex="worn_rock_natural_01", scale=.8, tint=tuple(c * q for c in t), moss=.12), 6, place(x, y, 0, pi / 6, rnd.uniform(-.03, .03)), smooth=False)


def shale(rnd, v):
    """Thin plates of rock lying over one another at a slant."""
    for i in range(13): k = 1.25 - .06 * i; rock_block(k * rnd.uniform(1.1, 1.6), k * rnd.uniform(.8, 1.1), .12, mat(tex="worn_rock_natural_01", scale=.6, tint=tuple(c * rnd.uniform(.8, 1.15) for c in ((.72, .74, .76), (.86, .66, .52))[v]), moss=.15), place(-.75 + i * .13, rnd.uniform(-.18, .18), .02 + i * .075, rnd.uniform(-.25, .25), 0, -.28), rnd)


def worn(pts, m, at, strength=.22, grain=.5, half=0):
    """A stone turned from a profile and gnawed by the weather; half = -1 or 1 keeps one side of it."""
    o = lathe(pts, m, 40, at)
    for w in o.data.vertices: w.co.x = w.co.x if not half else max(0, w.co.x) if half > 0 else min(0, w.co.x)
    s = o.modifiers.new("s", "SUBSURF"); s.levels = s.render_levels = 2; s.subdivision_type = "SIMPLE"; n = bpy.data.textures.new("n", "CLOUDS"); n.noise_scale = grain; d = o.modifiers.new("d", "DISPLACE"); d.texture, d.strength, d.texture_coords = n, strength, "GLOBAL"

def mushroom_rock(rnd, v): m = mat(tex="worn_rock_natural_01", scale=.55, tint=(1.35, .92, .58)); worn([(.0, 0), (1.1, 0), (.85, .5), (.6, 1.0), (.75, 1.35), (1.45, 1.6), (1.6, 1.85), (1.3, 2.1), (1.2, 2.3), (.7, 2.45), (.55, 2.75), (.0, 2.8)], m, place(rz=v) @ Matrix.Diagonal((1.12, .92 - .1 * v, 1, 1)), .75, .8 - .2 * v); [worn([(.0, 0), (k, 0), (k * .8, k * .6), (.0, k * .8)], m, place(x, y), .15, .3) for x, y, k in ((1.5, .7, .3), (-1.2, 1.1, .22), (-1.45, -.75, .34), (.5, -1.55, .2))]


def split_boulder(rnd, v):
    """A boulder cleft in two, as by one stroke of a sword."""
    s = stone((.95, 1.1)[v], (.4, .05)[v])
    for q in (-1, 1): worn([(.0, 0), (1.0, 0), (1.12, .4), (.95, .95), (.5, 1.25), (.0, 1.32)], s, place(q * .1, 0, 0, .15, 0, q * .06) @ Matrix.Diagonal((1.0, .86, 1, 1)), half=q)
    box(.16, 1.7, .01, hole(), place(rz=.15), 0); [worn([(.0, 0), (k, 0), (k * .9, k * .6), (.0, k * .9)], s, place(x, y), .1, .2) for x, y, k in ((1.15, .55, .16), (1.3, .2, .1), (-.95, -.8, .2), (.35, -1.02, .12))]
