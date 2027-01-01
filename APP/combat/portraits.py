"""Character tokens for the table: a custom image, or one the model creates, is cut to a circle making a token.

The sheet's token dialog (static/tabletop/portrait.js) crops an uploaded or generated picture to a circle in the browser
and sends the finished PNG; it is kept per character under <data>/tabletop_tokens/<project_id>.png and drawn on the
character's token at the table. "Make with Anima" asks the owner's local Anima Studio (ComfyUI on 127.0.0.1:8189,
~/.local/opt/anima-character-trial) for a portrait with the graph its accepted trial images used (Anima Turbo v1.1,
768x768, 12 steps; receipts/01_reference_turbo.json), prompted with the player's own words, or with what the character's Path, Background and Dao look like.
While that one is off, a copy starts for one picture and stops again: on the graphics card when it has room, otherwise
smaller and slower on the processor.
Generation is local; nothing leaves the machine.
"""

from __future__ import annotations

import fcntl
import io
import json
import logging
import os
import random
import re
import shutil
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Sequence

from .busy import busy
from .tabletop import TabletopError, _atomic_write, fighter_file

ANIMA_URL = os.environ.get("TIANXIA_ANIMA_URL", "http://127.0.0.1:8189")
STUDIO = Path.home() / ".local/opt/anima-character-trial"
REFERENCE = Path.home() / ".local/opt/anima-reference"  # what paints a person again as in their own picture (README there)
BRIEF_URL, BRIEF_UNIT = "http://127.0.0.1:8190", "tianxia-anima-once"
PAINTER_TURN = STUDIO / "painting.lock"  # it takes about 14 GB while it paints: one at a time on this computer, whichever copy of the game asks
CARD_ROOM = 6 * 1024 ** 3  # what Anima fills on a card: the 4 GB model and the picture it works on
MAX_TOKEN_BYTES = 4 * 1024 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"
NEGATIVE = ("blurry, low quality, malformed hands, extra limbs, duplicate person, multiple people, multiple views, character sheet, "
            "grid, collage, text, calligraphy, kanji, chinese characters, letters, title, logo, watermark, signature, frame, border, "
            "cropped head")
# What one sees of a character: the build of its Path, the clothes the Bible gives its Background, the mark of its Aspects.
LOOKS = json.loads(Path(__file__).with_name("rules").joinpath("looks.json").read_text(encoding="utf-8"))


def png_size(raw: bytes) -> tuple[int, int]:
    """(width, height) of a PNG, or TabletopError when it isn't one."""
    if len(raw) < 24 or raw[:8] != _PNG or raw[12:16] != b"IHDR":
        raise TabletopError("TABLETOP_TOKEN_INVALID", "A token must be a PNG image.", 422)
    return struct.unpack(">II", raw[16:24])


class TokenStore:
    """Round tokens (512 px) -- and, with ``kind="picture"``, the character's full picture the token is cut from."""

    def __init__(self, root: Path, kind: str = "token"):
        self.root = Path(root)
        self.kind = kind

    def path(self, project_id: str) -> Path:
        return fighter_file(self.root, project_id, ".png")

    def save(self, project_id: str, raw: bytes) -> str:
        limit = MAX_TOKEN_BYTES * (3 if self.kind == "picture" else 1)
        if not raw or len(raw) > limit:
            raise TabletopError("TABLETOP_TOKEN_INVALID", f"A {self.kind} image must be at most {limit // (1024 * 1024)} MB.", 422)
        width, height = png_size(raw)
        if not (64 <= width <= 4096 and 64 <= height <= 4096):
            raise TabletopError("TABLETOP_TOKEN_INVALID", f"A {self.kind} must be between 64 and 4096 pixels across.", 422)
        self.root.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.path(project_id), raw)
        return self.url(project_id) or ""

    def delete(self, project_id: str) -> None:
        self.path(project_id).unlink(missing_ok=True)

    def url(self, project_id: str) -> str | None:
        path = self.path(project_id)
        return f"/api/tabletop/characters/{project_id}/{self.kind}.png?v={path.stat().st_mtime_ns}" if path.is_file() else None


FRAMINGS = {  # the full picture's framing -> (words, width, height)
    "portrait": ("character token portrait, head and shoulders, face centered, looking at viewer", 768, 768),
    "upper": ("character art, upper body, waist up, three-quarter view, face clearly visible", 768, 1152),
    "full": ("character art, full body, standing, whole figure visible from head to feet", 768, 1152),
}


def described(sheet: dict[str, Any]) -> str:
    """How the character looks, for the player to read and change: as written when it was made, otherwise from its Path,
    its Background, its Dao and one more Aspect."""
    locks = (sheet.get("advancement_history") or {}).get("all_owner_locks") or ()
    draft = next((row["value"] for row in locks if row.get("field") == "character_creation.draft"), {})
    if looks := (draft.get("story") or {}).get("looks"):
        return " ".join(looks.split())[:500]  # as much as the box holds
    known = (sheet.get("aspects_and_talents") or {}).get("aspect_record_ids") or []
    aspects = list(dict.fromkeys([*(draft.get("choices") or {}).get("aspect", []), *known]))[:2]
    background = (sheet.get("background_and_origin") or {}).get("background_record_id")
    ids = {"paths": [(sheet.get("identity") or {}).get("path_id")], "backgrounds": [background], "aspects": aspects}
    return ", ".join(words for kind, ones in ids.items() for one in ones if (words := LOOKS[kind].get(str(one).rpartition(".")[2])))


def portrait_prompt(look: str, framing: str = "portrait") -> str:
    """The way Anima's makers ask for it: its quality words, the framing, then sentences. Only ``look`` speaks of the character."""
    place = "The background is plain and dark" if framing == "portrait" else "The background is a mountain sect in ancient China"
    return f"masterpiece, best quality, score_7, safe, anime illustration, solo, {FRAMINGS[framing][0]}. {look.strip().rstrip('.')}. {place}, with soft rim light on the character."


def _graph(prompt: str, seed: int, width: int, height: int, steps: int, prefix: str) -> dict[str, Any]:
    """The text-to-image graph of the accepted Anima trial (receipts/01_reference_turbo.json)."""
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "anima-turbo-v1.1.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen_3_06b_base.safetensors", "type": "stable_diffusion", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": NEGATIVE}},
        "6": {"class_type": "EmptySD3LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "7": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["6", 0],
                                                   "seed": int(seed), "steps": steps, "cfg": 1.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["7", 0], "vae": ["3", 0], "tile_size": 256, "overlap": 64,
                                                         "temporal_size": 16, "temporal_overlap": 4}},
        "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": prefix}},
    }


def _call(url: str, body: dict[str, Any] | None = None, *, timeout: float = 15.0, raw: bool = False) -> Any:
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8") if body is not None else None,
                                     headers={"Content-Type": "application/json"} if body is not None else {})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - the owner's local Anima server
        data = response.read()
    return data if raw else json.loads(data)


def _answers(base_url: str) -> bool:
    try:
        _call(f"{base_url}/system_stats", timeout=1.0)
        return True
    except OSError:
        return False


def _card_has_room() -> bool:
    """Whether the first graphics card (the one Anima uses) has the memory free. Read from the system: ROCm does not count
    what a Vulkan program such as Qwen holds."""
    cards = sorted(Path("/sys/bus/pci/devices").glob("*/mem_info_vram_total"))
    return bool(cards) and int(cards[0].read_text()) - int(cards[0].with_name("mem_info_vram_used").read_text()) >= CARD_ROOM


@contextmanager
def _brief_studio(processor: bool = True):
    """Hold the painter lock. Only the caller that started the studio stops it."""
    with PAINTER_TURN.open("w") as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)
        if _answers(BRIEF_URL):  # a dungeon lent us its warm studio between portraits
            yield BRIEF_URL, turn
            return
        if processor and _answers(ANIMA_URL):
            yield ANIMA_URL, turn
            return
        on_card = _card_has_room()
        if not (on_card or processor):
            yield None, None
            return
        subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={BRIEF_UNIT}", f"--working-directory={STUDIO / 'ComfyUI'}",
                        "--property=MemoryMax=16G", "--property=Nice=5", "--property=RuntimeMaxSec=900",
                        "--setenv=HF_HUB_OFFLINE=1", "--setenv=HSA_TOOLS_DISABLE_REGISTER=1", "--setenv=TRANSFORMERS_OFFLINE=1", "--setenv=OMP_NUM_THREADS=8",
                        f"--setenv=HIP_VISIBLE_DEVICES={0 if on_card else ''}",
                        str(STUDIO / "venv/bin/python"), "main.py", *([] if on_card else ["--cpu"]), "--listen", "127.0.0.1",
                        "--port", BRIEF_URL.rpartition(":")[2],
                        "--extra-model-paths-config", str(STUDIO / "model-paths.yaml"), str(REFERENCE / "paths.yaml"),
                        "--input-directory", str(REFERENCE / "people"), "--disable-api-nodes", "--disable-all-custom-nodes",
                        "--whitelist-custom-nodes", "anima-ref-adapter", "--preview-method", "none"], check=True)
        try:
            deadline = time.monotonic() + 60
            while not _answers(BRIEF_URL):
                if time.monotonic() > deadline:
                    raise TabletopError("TABLETOP_ANIMA_UNAVAILABLE", "Anima did not start. Try again.", 503)
                time.sleep(0.5)
            yield BRIEF_URL, turn if on_card else None
        finally:
            subprocess.run(["systemctl", "--user", "stop", BRIEF_UNIT], check=False)
            deadline = time.monotonic() + 5
            while on_card and not _card_has_room() and time.monotonic() < deadline:
                time.sleep(0.1)  # the card gives the memory back a moment after the program has ended


def round_token(png: bytes) -> bytes:
    """The sheet's circular 512 px cut, centered on a square portrait."""
    from PIL import Image, ImageDraw
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).ellipse((0, 0, image.width-1, image.height-1), fill=255)
    image.putalpha(mask)
    output = io.BytesIO()
    image.resize((512, 512), Image.Resampling.LANCZOS).save(output, "PNG")
    return output.getvalue()


@busy()
def paint_batch(jobs):
    """On the card, keep the model warm but let a waiting character or scene take the next turn. The slow processor
    paints one smaller picture, and the next call looks at the card again."""
    with _brief_studio() as (url, turn):
        size, steps, limit = (768, 12, 240.0) if turn else (448, 8, 800.0)
        for store, key, seed, prompt, ready in jobs:
            if not store.path(key).is_file():
                graph = _graph(prompt(), seed, size, size, steps, "tianxia_token")
                graph["9"] = {"class_type": "PreviewImage", "inputs": {"images": ["8", 0]}}
                try:
                    store.save(key, round_token(_painted(url, graph, limit)))
                except (OSError, TabletopError):
                    logging.exception("Could not paint %s", key)
                else:
                    ready(key)
                if not turn:
                    return
            if turn:
                fcntl.flock(turn, fcntl.LOCK_UN)
                time.sleep(0)
                fcntl.flock(turn, fcntl.LOCK_EX)


@busy()
def anima_generate(prompt: str, seed: int, *, framing: str = "portrait") -> bytes:
    """One picture: from Anima Studio while it is open, otherwise from a copy that starts for it and stops again."""
    _, width, height = FRAMINGS[framing]
    prefix = "tianxia_token" if framing == "portrait" else "tianxia_picture"
    full = _graph(prompt, seed, width, height, 12, prefix)
    with _brief_studio() as (url, on_card):
        return _painted(url, full if on_card else _graph(prompt, seed, width * 7 // 12, height * 7 // 12, 8, prefix), 800.0)


def paint_scene(words: str, people: Sequence[tuple[Path, str]], done: Callable[[bytes | None], None], *,
                width: int = 1152, height: int = 768, land: str = "ancient China", seed: int | None = None) -> None:
    """A moment of the Story, in which up to two people look as they do in their own pictures: ``people`` are (picture, how
    they look), from left to right; ``land`` is whose clothes and houses one sees. Returns at once; ``done`` gets the PNG,
    or None when the card has no room or Anima fails."""
    def paint() -> None:
        try:
            picture = _scene(words, people[:2], width, height, land, seed)
        except (OSError, subprocess.SubprocessError, TabletopError):
            picture = None
        done(picture)
    threading.Thread(target=paint, daemon=True).start()


@busy()
def _scene(words: str, people: Sequence[tuple[Path, str]], width: int, height: int, land: str, seed: int | None = None) -> bytes | None:
    looks = [look.strip().rstrip(".") for _, look in people]
    # One sentence for both, after the scene: "On the left: ... On the right: ..." paints two panels.
    who = f"The person on the left is {looks[0]}, the person on the right is {looks[1]}." if len(looks) > 1 else f"The person is {looks[0]}." if looks else ""
    cast = ("", ", solo", ", 2people, one continuous scene, detailed background behind both")[len(looks)]
    graph = _graph(f"masterpiece, best quality, score_7, safe, anime illustration, {land}{cast}. {words.strip()} {who}",
                   random.getrandbits(32) if seed is None else seed, width, height, 12, "tianxia_scene")
    with _brief_studio(processor=False) as (url, on_card):
        if not on_card:
            return None
        for place, (picture, _) in enumerate(people):
            shutil.copyfile(picture, REFERENCE / "people" / f"{place}.png")
            graph[f"1{place}"] = {"class_type": "LoadImage", "inputs": {"image": f"{place}.png"}}
        if people:
            graph["12"] = {"class_type": "ImageStitch", "inputs": {"image1": ["10", 0], "direction": "right", "match_image_size": True, "spacing_width": 0,
                                                                   "spacing_color": "white", **({"image2": ["11", 0]} if len(people) > 1 else {})}}
            graph["13"] = {"class_type": "AnimaRefAdapter", "inputs": {"model": ["1", 0], "vae": ["3", 0], "image": ["12", 0], "ref_guidance": 1.0,
                                                                       "lora_name": "anima_ref_adapter_v2_r64.safetensors", "correction": "apg"}}
            graph["7"]["inputs"]["model"] = ["13", 0]
        return _painted(url, graph, 240.0)


def _painted(base_url: str, graph: dict[str, Any], timeout: float) -> bytes:
    """Queue the graph, wait for it, fetch the PNG."""
    queued = _call(f"{base_url}/prompt", {"prompt": graph, "client_id": f"tianxia-{uuid.uuid4().hex[:12]}"})
    prompt_id = queued.get("prompt_id")
    if not prompt_id:
        raise TabletopError("TABLETOP_ANIMA_FAILED", f"Anima did not accept the job: {json.dumps(queued)[:300]}", 502)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        time.sleep(1.0)
        history = _call(f"{base_url}/history/{prompt_id}", timeout=120.0).get(prompt_id) or {}
        status = history.get("status") or {}
        if status.get("status_str") == "error":
            raise TabletopError("TABLETOP_ANIMA_FAILED", "Anima could not make the image (see its console).", 502)
        for output in (history.get("outputs") or {}).values():
            for image in output.get("images") or []:
                query = urllib.parse.urlencode({"filename": image["filename"], "subfolder": image.get("subfolder", ""), "type": image.get("type", "output")})
                return _call(f"{base_url}/view?{query}", timeout=30.0, raw=True)
    raise TabletopError("TABLETOP_ANIMA_TIMEOUT", "Anima took too long. Try again.", 504)


def image_subject(look, image, weapons):
    from .mythic import rules
    spec = rules()["image"]
    pose = spec["poses"][image["path"]]
    aspect = spec["aspects"][image["aspects"][0]]
    arms = f" Wielding {weapons}." if weapons else ""
    surround = f" {image['surround']} swirl around the figure." if image.get("surround") else ""
    material = image["material"]
    surface = aspect["surface"]
    subject = (f"({surface} golem:1.35), (glowing eyes, glowing fissures, luminous energy:1.3). {look}. "
               f"Fully clothed. Their entire body, face and garments are made of {material}. "
               f"Skin and hair of {surface} lit from inside. {pose}.{arms}{surround} {image.get('sign', '')}")
    return subject.strip(), aspect["light"]


def paint_image(store, key, level, subject, portrait, seed, light):
    """Keep a wide reveal and an isolated spirit for the board."""
    from .mythic import realm

    scale = ("roof-high", "taller than the city wall", "looks over mountains",
             "feet on opposite banks of the sea", "fills the sky")[realm(level) - 1]
    words = (f"{subject} Wide cinematic ink painting from the valley floor. The giant, {scale}, towers "
             "over the landscape. A tiny mortal silhouette seen from behind at its feet. Luminous edges, deep shadows.")
    people = [(portrait, "the giant spirit")] if portrait.is_file() else []
    if not store.path(key).is_file():
        paint_scene(words, people, lambda png: store.save(key, png) if png else None, width=1152, height=768, seed=seed)

    def cutout(png):
        if png:
            from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
            image = Image.open(io.BytesIO(png)).convert("RGB")
            ground = Image.new("RGB", image.size, image.getpixel((0, 0)))
            r, g, b = ImageChops.difference(image, ground).split()
            contrast = ImageChops.lighter(ImageChops.lighter(r, g), b)
            # A single connected border lets the fill reach every side, never enclosed clothing.
            mask = ImageOps.expand(contrast.point(lambda v: 255 if v > 38 else 0), 1)
            ImageDraw.floodfill(mask, (0, 0), 128)
            mask = ImageOps.crop(mask, 1).point(lambda v: 0 if v == 128 else 255)
            # Only broad, flat patches of the ground colour seed enclosed gaps.
            flat = contrast.point(lambda v: 255 if v <= 6 else 0)
            core = flat.filter(ImageFilter.MinFilter(25))
            holes = ImageChops.darker(flat, core.filter(ImageFilter.MaxFilter(31)))
            mask = ImageChops.subtract(mask, holes)
            # Illuminate the painted seams and let their colour spill into the surrounding material.
            tone = image.convert("L")
            seams = ImageChops.subtract(tone.filter(ImageFilter.GaussianBlur(4)), tone)
            seams = ImageChops.multiply(seams, mask.filter(ImageFilter.MinFilter(7)))
            glow = ImageChops.add(seams, seams.filter(ImageFilter.GaussianBlur(9))).point(lambda v: v * 2)
            surface = ImageOps.colorize(tone, "#0b0b19", "white", mid=light, midpoint=175)
            image = ImageChops.screen(Image.blend(image, surface, .55), ImageOps.colorize(glow, "black", light))
            edge = ImageOps.expand(Image.new("L", (image.width - 64, image.height - 64), 255), 32)
            image.putalpha(ImageChops.multiply(mask.filter(ImageFilter.GaussianBlur(1)), edge.filter(ImageFilter.GaussianBlur(15))))
            output = io.BytesIO()
            ImageOps.expand(image, (40, 32)).save(output, "PNG")
            store.save(key + "-spirit", output.getvalue())

    if not store.path(key + "-spirit").is_file():
        paint_scene(f"{subject} Full body in a wide shot, head to toe and entire weapon visible. "
                    "Center the figure with generous empty space on all sides. Ethereal ink, glowing contours.",
                    people, cutout, width=960, height=768, land="solo, zoomed out, full body, centered, elemental, colored skin, solid white background", seed=seed)
