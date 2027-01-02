"""Pictures of the moments worth one. The game master says when, who is in it and what one sees, and the painter (combat.portraits) paints it on this
computer's card while the player reads on. The text never waits for it, and when the card is busy there is no picture.

Whoever is painted for the first time gets a portrait first, and every later picture starts from that one: so they look the same whenever they come back.
All of it lies in the world's own folder under ``pictures``: a portrait as ``<id>.jpg``, the picture of a passage as ``line-<id>.jpg``.
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import re

from combat.portraits import LOOKS as WORN, paint_scene
from PIL import Image, ImageDraw

from . import peoples

APART = 4  # so many passages at least from one picture to the next
ALWAYS = ("open", "vow", "cross")  # a life begins, qi wakes, a new land: these are painted without asking whether
WORTH = """You choose which moments of a story get a picture. Few do: the first sight of somebody or of a place that one would remember, something strange to behold, the end of a fight, a breakthrough, a farewell. \
Talk, bargaining, walking, waiting, sleep and small tricks get NO.
For a picture, name who is in it: the one or two of the people listed who matter most, never three, or nobody if it shows a place. Then say in one to three sentences what one sees, for a painter who knows neither the story nor its names: \
who does what, in what place, with what around them, in what light. Call those one or two by their names, and nobody else. If others are there as well, say without a name how their hair and clothes differ from those; if not, say that nobody else is there. Only what the eye sees, no sounds, no thoughts, no speech and no writing. Everybody is dressed.

"""
ASKED = "People: {}\nPassage: {}\nAnswer:"
SHOWN = (
    ("Lu Shan (you, a man), Aunt Fen", "Aunt Fen counts the coins twice and pushes one back. \"This one is lead,\" she says. You put another one down.", "NO"),
    ("Lu Shan (you, a man), Old Bei", "The cave opens, and Old Bei holds up the lamp. The whole hall is full of umbrellas, thousands, all open, all hanging in the air a hand above the water. Nothing holds them. One turns slowly.",
     "PICTURE | Lu Shan, Old Bei | Lu Shan stares upward at the edge of black water in a huge cave, and Old Bei beside him holds up a lamp. Thousands of open paper umbrellas float in the dark air above the water, lit warm from below. Nobody else is there."),
    ("Shen Lan (you, a woman)", "You walk until noon. The road is dry, and there is nobody on it but a man with a goat, who nods.", "NO"),
    ("Shen Lan (you, a woman), Ferryman Gun", "You climb out of the river on hands and knees. Behind you the ferry is burning down to the water, and Ferryman Gun stands in it up to the waist and salutes.",
     "PICTURE | Shen Lan, Ferryman Gun | Shen Lan kneels soaked on a muddy river bank at night and looks back. Behind her a wooden ferry burns on the water, and Ferryman Gun stands beside it up to the waist with one hand raised in salute. Nobody else is there."),
    ("Shen Lan (you, a woman), Warden Hu", "The bell stops. Forty people in the yard go down on their knees at once, and only you are still standing. Warden Hu puts down his brush and looks at you for the first time.",
     "PICTURE | Shen Lan, Warden Hu | Shen Lan stands alone in a wide stone yard in grey morning light, and Warden Hu looks up at her from a writing table. Around them kneel forty people with shaved heads in plain undyed smocks, their faces to the ground."),
    ("Kuang Ren (you, a man), Sister Mo", "\"No,\" says Sister Mo. \"Ask me again after the harvest.\" She goes on shelling beans.", "NO"),
    ("Kuang Ren (you, a man)", "◇ Dawn, the Upper Gate\n\nThe gate is as high as a pine and has no wall beside it. Snow lies on one side of it, and on the other side it is summer.",
     "PICTURE | nobody | A single red gate as tall as a pine tree stands alone on a mountain ridge at dawn, with no wall beside it. On its left lies deep snow, on its right green summer grass with flowers."),
)
JUDGE = WORTH + "\n\n".join(f"{ASKED.format(people, passage)} {answer}" for people, passage, answer in SHOWN)
SEEN = r'"PICTURE | " ("nobody" | who (", " who)?) " | " [A-Z] [^|"\n]{{60,360}} "."' "\nwho ::= {}"
LOOKS = """You describe the people of a story for a painter who will paint them often, in other places and on other days. One sentence of 25 to 40 words: man, woman or what else they are, about how old, build, face, hair, and the clothes from collar to boots with their colours, as people wore them in that land. A woman's clothes always cover her chest. Skin is fair, tan, brown or dark. \
Keep to what is told of their looks, and choose the rest yourself so that they are easy to know again. What they were doing when somebody saw them does not belong in it, and neither do their name and the place.

Land: old Japan
Told: Granny Suzu
ferry keeper's mother, leans over the rail and spits at the ducks
A woman.
Answer: A woman of seventy, small and broad, with a round brown face, one white eyebrow and thin grey hair in a knot, in a quilted dark green coat closed to the chin, a rope for a belt and straw boots.

Land: ancient India
Told: the boy from the well
twelve, wet to the knees, holds out a bucket
A man.
Answer: A boy of twelve, thin and long-legged, with big ears, a chipped front tooth and black curls, in a buttoned white cotton tunic, a faded red sash, wide brown trousers and worn leather sandals."""
PORTRAIT = "Solo, full body, standing, whole figure visible from head to feet, plain pale background. {}"


def moment(scene, kind: str, passage: str, ask) -> dict | None:
    """What of this passage is to be painted, if it is worth a picture."""
    if scene.world.setting(f"pictures {scene.actor['id']}") is False or kind not in ALWAYS and scene.party["data"].get("unpainted", APART) < APART:
        return None
    people = {one["name"]: one for one in [*scene.living, *scene.people()] if "beast" not in one["data"]}  # a beast is painted as the passage shows it
    shape = SEEN.format(" | ".join(json.dumps(name, ensure_ascii=False) for name in people))
    listed = ", ".join(f"{name} (you, a {peoples.called(one)})" if one is scene.actor else name for name, one in people.items())
    answer = ask(JUDGE, ASKED.format(listed, passage), "root ::= " + '"NO" | ' * (kind not in ALWAYS) + shape)
    if not answer.startswith("PICTURE"):  # DeepSeek is not held to the shape
        return None
    _, names, seen = answer.split(" | ")
    folder = scene.world.folder / "pictures"
    those = [people[name] for name in dict.fromkeys(names.split(", ")) if name in people]
    return {"folder": folder, "land": scene.land["looks"], "people": [portrait(scene, one, folder, ask) for one in those], "seen": unnamed(seen, those)}


def wears(background: str) -> str | None:
    """What somebody of this trade wears and carries."""
    return WORN["backgrounds"].get(re.sub(r"\W+", "_", background.lower()))


def portrait(scene, one: dict, folder: Path, ask) -> tuple[Path, str]:
    """Where somebody's portrait is or will be, and how they look: as the player has painted them on their sheet, otherwise as the game master sees them once and for all."""
    data = one["data"]
    if drawn := one["kind"] == "player" and scene.world.bodies.drawn(one):
        return drawn
    if "looks" not in data:
        told = [f"Land: {scene.land['looks']}\nTold: {one['name']}", one["about"], f"A {peoples.called(one)}." if data.get("lean") else None, peoples.shows(data["born"]) if "born" in data else None, data.get("who"), data.get("wears") or wears(data.get("background", ""))]
        begins = '"A %s"' % re.sub(r" \(.*\)", "", peoples.called(one)) if data.get("lean") else "[A-Z]"  # what the game knows is not left to a guess
        data["looks"] = ask(LOOKS, "\n".join(filter(None, told)) + "\nAnswer:", "root ::= " + begins + r' [^"\n]{80,320} "."')
        with scene.world.saving():
            scene.world.change(one["id"], data=data)
    return folder / f"{one['id']}.jpg", data["looks"]


def unnamed(seen: str, people: list[dict]) -> str:
    """The painter knows nobody by name."""
    for one, who in zip(people, ("the person on the left", "the person on the right") if len(people) > 1 else ("the person",)):
        seen = re.sub(rf"\b({re.escape(one['name'])}|{re.escape(one['name'].split()[-1])})\b", who, seen)
    return seen


def paint(moment: dict, name: str | None, done) -> None:
    """Paint it, and before it the portrait of whoever has none yet. ``done`` is called when the picture lies in the folder, and never if the card is busy."""
    folder, land, people = moment["folder"], moment["land"], moment["people"]
    folder.mkdir(exist_ok=True)

    def keep(name: str, then):
        def come(png: bytes | None) -> None:
            if png:
                path = folder / f"{name}.jpg"
                if not path.exists():  # the player may have given them a face while the painter worked
                    Image.open(io.BytesIO(png)).convert("RGB").save(path, quality=90)
                then()
        return come

    for path, looks in people:
        if not path.exists():
            return paint_scene(PORTRAIT.format(looks), [], keep(path.stem, lambda: paint(moment, name, done)), width=768, height=1152, land=land)
    if name is None:
        return done()
    paint_scene(moment["seen"], people, keep(name, done), land=land)


def face(path: Path, look: str) -> dict:
    """Cut the head from the portrait, in parts of its width just as on the sheet."""
    def png(image):
        out = io.BytesIO()
        image.save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode()

    image, circle = Image.open(path), dict(x=0.5, y=0.195, r=0.2)
    x, y, r = (v * image.width for v in circle.values())
    token = image.convert("RGBA").crop((x - r, y - r, x + r, y + r)).resize((512, 512))
    mask = Image.new("L", token.size, 255)
    ImageDraw.Draw(mask).ellipse((0, 0, 511, 511), fill=0)
    token.paste((0, 0, 0, 0), mask=mask)
    return dict(picture=png(image), token=png(token), circle=circle, look=look)
