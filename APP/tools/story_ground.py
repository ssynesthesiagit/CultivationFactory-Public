"""From APP run python -m tools.story_ground after repainting a land. Each letter covers about thirty kilometres."""
from collections import Counter

import numpy as np
from PIL import Image

from story import atlas, mortal


def paint(land):
    size = mortal.region(land)["map"]["size"]
    w, h = [round(n * atlas.KM / atlas.scale(land) / 30) for n in size]
    picture = Image.open(mortal.REGIONS.parent / "static" / f"map-{land}.jpg")
    pixels = np.asarray(picture.resize((w * 12, h * 12))).reshape(h, 12, w, 12, 3)
    r, g, b = pixels.mean((1, 3)).T.swapaxes(1, 2)
    rough = pixels[..., 1].std((1, 3))
    y, x = np.mgrid[:h, :w] * np.array([100 / h, 100 / w])[:, None, None]
    ground = np.full((h, w), ".")
    ground[rough > 26] = "h"
    ground[(r < 111) & (g - b > 24)] = "f"
    ground[(rough > 32) & (g - b < 31)] = "m"
    ground[(b > 135) & (r - b < 52)] = "^"
    ground[(r - g < 5) & (g - b < 20) & (b < 135) & (rough < 28)] = "="
    ground[(g >= r) & (rough < 24)] = "~"

    # The same range runs along the edge of three paintings. Leave out the countries across it.
    if land == "empire":
        ground[(x < 47) & (y < 68) & (r > 145) & (ground != "m")] = "s"
        ground[(y < 38 - .45 * x) & (x < 77)] = "x"
        ground[(x < 30) & (y > 78 + .75 * x)] = "x"
        ground[(x > 34) & (x < 49) & (y > 61) & (rough > 22)] = "m"
    if land == "ladder":
        ground[x < 14 + y * .05] = "x"
    if land == "steppe":
        ground[ground == "."] = "g"
        ground[(y < 29) & (ground != "^") & (y > 14)] = "m"
        ground[(y < 14) & (ground != "^")] = "~"
        ground[(y > 78 + .30 * x) | (x > 94 - .22 * y)] = "x"
    if land == "yamato":
        ground[(x < 60 - .6 * y) | (x > 132 - .62 * y)] = "x"
        ground[(y < 44) & (ground == "m")] = "^"
    if land == "jambudvipa":
        ground[(g - b > 35) & (r < 127)] = "f"
        ground[(rough > 22) & (y < 14) & (r > 110)] = "m"
        ground[(r - g < 13) & (rough < 32)] = "~"
        ground[(x > 62) & (y > 74) | (x < 34) & (y > 65)] = "x"
    if land == "desert":
        # Smooth ochre dunes, darker gravel, and the sharply shaded ridges around the basin.
        ground[:] = "."
        ground[(r > 200) & (rough < 11)] = "s"
        ground[rough > 17] = "h"
        ground[rough > 27] = "m"
        ground[(r - g < 19) & (y > 63)] = "g"
        ground[(x < 20 - 1.8*y) & (rough < 17)] = "x"
    if land == "ocean":
        ground[:] = "~"
        ground[r - g > -2] = "="
        ground[r - g > 7] = "h"
        ground[(y > 83) & (b > 133)] = "^"
    else:
        raw = np.pad(ground, 1, mode="edge")
        for j, i in np.ndindex(h, w):
            patch = Counter(raw[j:j+3, i:i+3].flat)
            if patch[ground[j, i]] <= 2:
                ground[j, i] = patch.most_common(1)[0][0]
        # Water inside the coast is a river or lake.
        water = np.pad(ground == "~", 1, mode="edge")
        ground[(ground == "~") & ~(water[1:-1, :-2] & water[1:-1, 2:] & water[2:, 1:-1] & water[:-2, 1:-1])] = "="
        # A channel can be much narrower than a cell. Count the blue-grey strokes left in its bed.
        red, green, blue = pixels.astype(np.int16).transpose(4, 0, 1, 2, 3)
        channels = ((green >= red) & (blue + 16 >= green) & (blue > 58) & (blue < 125)).mean((1, 3))
        ground[(channels > .12) & np.isin(ground, list(".hgs"))] = "="
        if land == "desert":
            # The small lakes and the river below the western range are narrower than the net.
            pools = ((red - blue < 38) & (red - green < 13) & (blue > 105)).mean((1, 3))
            ground[(pools > .12) & (y > 20) & ((ground == "g") | (rough < 25) | (pools > .28))] = "="
        if land == "jambudvipa":
            ground[(y < 13) & (x > 12) & (x < 81) & (ground == "f")] = "m"
        if land == "yamato":
            ground[(x < 64 - .62*y) & (ground != "~")] = "x"
    if land == "jungle":
        # Dark crowns and mist in the middle, pale rock along the Spine and red mud in the delta.
        ground[:] = "j"
        ground[(r > 89) & (r-g < 8)] = "f"
        ground[(r-g >= 7) & (r > 99)] = "h"
        ground[(r > 106) & (g-b > 34) & (y > 44) & (x > 44) & (x < 86)] = "g"
        ground[(y < 22 - .14*x) | ((r-g > 7) & ((y < 22) | (x > 85)))] = "m"
        ground[(y < 17) & (r > 134) & (rough > 22)] = "^"
        ground[(y < 10) | (x > 90) | (x < 17 + .41*(y-29)) | ((x < 60) & (y < 28 - .18*x))] = "x"
        ground[(y > 54) & (g-b < 25) & (r-g < 2) & (b > 76)] = "~"
        ground[(y > 86) & (r > 150) & (x < 54)] = "."
        redwater = ((red-green > 25) & (red > 108)).mean((1, 3))
        clear = ((blue > 70) & (green-blue < 19) & (green >= red)).mean((1, 3))
        ground[((redwater > .07) & (x > 41) & (x < 86) & (y > 22) & (y < 86) |
                (clear > .025) & (y < 54) & (x < 68)) & np.isin(ground, list("jfhg"))] = "="
        # The cold river follows the western boundary before it reaches the sea.
        ground[(x >= 17 + .41*(y-29)) & (x < 19 + .41*(y-29)) & (y > 29) & (y < 53)] = "="
        water = np.pad(ground == "~", 1, mode="edge")
        coast = water[1:-1, :-2] | water[1:-1, 2:] | water[2:, 1:-1] | water[:-2, 1:-1]
        ground[coast & ~np.isin(ground, ["~", "x"])] = "="
    towns = atlas.read(land, "cities") | atlas.seats(land)
    for title, town in atlas.towns(land).items():
        for left, top in zip(town["at"][::2], town["at"][1::2]):
            i, j = int(left*w/100), int(top*h/100)
            by = towns[title]["by"].lower()
            if any(word in by for word in ("river", "canal", "coast", "harbour", "ferry", "lake", "barge", "brook")):
                ground[j, i] = "="
            elif ground[j, i] in "~x^":
                ground[j, i] = "=" if ground[j, i] == "~" else "."
    return ["".join(row) for row in ground]


if __name__ == "__main__":
    for land in mortal.LANDS:
        (mortal.REGIONS / f"{land}_ground.txt").write_text("\n".join(paint(land)) + "\n", encoding="utf-8")
