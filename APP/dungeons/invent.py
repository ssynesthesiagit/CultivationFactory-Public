"""An original place written by the Story's game master, saved as ordinary game data."""
import json
import re
from pathlib import Path
from random import Random
from secrets import token_hex

from app.core import Settings
from combat.land.site import DATA
from creatures import beast
from story import dao, models, mortal

from . import foes, layout, plots

HERE = Path(__file__).parent
INSTRUCTIONS, SITUATION = (HERE / "invent.md").read_text().split("## Situation")
CHALLENGE = dict(text="text", skills=["skill", 2], answer="text")
THING = dict(name="text", look="text", close="text")
THINGS = dict(container=[THING, 3], remains=[THING, 2], records=[dict(THING, reads="text"), 2], plant=[THING, 2],
              person=[dict(THING, says="text", wants="text"), 2], perilous=[THING, 2], spring=[THING, 1], altar=[THING, 1],
              machine=[THING, 1], statue=[THING, 1], vantage=[THING, 1], nest=[THING, 1], game=[THING, 1],
              vault=[dict(THING, key="text"), 1], cache=[THING, 1], trace=[THING, 1], echo=[THING, 1],
              bell=[dict(THING, call="text"), 1])
FORM = dict(name="text", about="text", color="color", look="text", land="land", habitat="habitat",
            shape="shape", places=["place", 5], layouts=["layout", 4], hazards=["hazard", 2],
            denizens=["denizen", 5], aspects=["way", 3], templates=["template", 4], plots=["plot", 6],
            rooms=["text", 10], details=["text", 14], finds=["text", 12],
            lords=[dict(name="text", sign="text", aim="text"), 4],
            challenges=dict(trap=CHALLENGE, barrier=CHALLENGE, lock=dict(CHALLENGE, clue="text"),
                            puzzle=dict(CHALLENGE, options=["text", 3]), trial=CHALLENGE, bargain=CHALLENGE),
            things=THINGS, stairs=["text", 3])


def _grammar(form, keys):
    """Use the very same form for the local model's grammar and the other writers' instructions."""
    def rule(field):
        if isinstance(field, dict):
            pairs = [json.dumps(json.dumps(k) + ":") + " " + rule(v) for k, v in field.items()]
            return '"{" ' + ' "," '.join(pairs) + ' "}"'
        if isinstance(field, list):
            item, count = field
            return '"[" ' + ' "," '.join([rule(item)] * count) + ' "]"'
        return field

    return "\n".join(["root ::= " + rule(form), r'text ::= "\"" [^"\\\x00-\x1f]+ "\""',
                      r'color ::= "\"#" [0-9a-fA-F]{6} "\""',
                      r'line ::= "\"" ([^"\\{}\x00-\x1f] | "{client}" | "{rival}" | "{keeper}" | "{token}")+ "\""',
                      *(name + " ::= " + " | ".join(json.dumps(json.dumps(k)) for k in values)
                        for name, values in keys.items())])


def _check(field, value, keys, path="answer"):
    if isinstance(field, dict):
        if not isinstance(value, dict) or field.keys() != value.keys():
            raise ValueError(f"{path} needs exactly these fields: {', '.join(field)}")
        for k, v in field.items():
            _check(v, value[k], keys, f"{path}.{k}")
    elif isinstance(field, list):
        item, count = field
        if not isinstance(value, list) or len(value) != count:
            raise ValueError(f"{path} needs {count} different entries")
        for v in value:
            _check(item, v, keys, path)
        if isinstance(item, str) and len(set(value)) != count:
            raise ValueError(f"{path} needs {count} different entries")
    elif not isinstance(value, str) or not value.strip() or field in keys and value not in keys[field]:
        raise ValueError(f"{path} needs a valid {field}, got {value!r}")
    elif field == "color" and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Use a six-digit hex color starting with #")
    elif field == "line" and re.search(r"[{}]", re.sub(r"\{(client|rival|keeper|token)\}", "", value)):
        raise ValueError(f"{path} contains an unknown placeholder")


def _ask(row, instructions, question, form, keys):
    lists = "\n".join(f"{k}: {', '.join(v)}" for k, v in keys.items())
    talk = [f"{question}\nAllowed keys\n{lists}\nReturn this form\n{json.dumps(form)}"]
    shape = _grammar(form, keys)
    for attempt in range(2):
        answer = models.ask(row, instructions, talk, shape=shape, limit=7500, heat=.9)
        try:
            result = json.loads(answer[answer.index("{"):answer.rindex("}") + 1])
            _check(form, result, keys)
            return result
        except ValueError as problem:
            if attempt:
                raise
            talk.extend([answer, f"{problem}. Send the complete corrected JSON object."])


def _grouped(style):
    return dict(style, things={kind: [{k: t[k] for k in form} for t in style["things"] if t["kind"] == kind]
                               for kind, (form, _) in THINGS.items()})


def invent(row, wish, *, land=None, facts=None, seed):
    from . import STYLES, WRITTEN

    if row is None:
        row = models.chosen(Settings.from_env().data_dir / "story")
    keys = dict(land=[land] if land else "empire yamato jambudvipa steppe desert ocean ladder".split(),
                habitat="height open sand sea snow stone water wood".split(), shape=["hall", "gallery", "warren"],
                place=DATA["places"], layout=layout.FAMILIES, hazard=DATA["hazards"],
                denizen=[k for k, folk in foes.DENIZENS.items() if folk["paths"] != ["Gun"] and "mountain" not in folk["animals"]],
                way=[name.removeprefix("Way of ") for name in dao.aspects()], template=beast.TEMPLATES,
                plot=plots.PLOTS, skill=mortal.SKILLS)
    rng = Random(seed)
    examples = rng.sample([k for k in WRITTEN if "mountain" not in STYLES[k]], 2)
    samples = [_grouped(json.loads((HERE / "styles" / f"{k}.json").read_text())) for k in examples]
    others = ", ".join(t["name"] for k, t in STYLES.items() if k not in examples)
    if not wish and not facts:
        wish = f"Invent the work done at {rng.choice(list(keys['place']))} and the trouble caused by {rng.choice(list(keys['denizen']))}."
    question = (f"Two examples\n{json.dumps(samples, ensure_ascii=False)}\nOther places already written\n{others}\n"
                f"Wish: {wish or 'Surprise me'}\nStory now: {json.dumps(facts, ensure_ascii=False)}")
    # Deal the legal choices first. The writer can now tie the place and the story
    # together in one pass, and the rules still decide what each choice does.
    hands = {}
    for goal in rng.sample(list(plots.PLOTS), 8):
        plot = plots.choose(rng, dict(plots=[goal], lord="", denizens=[], finds=[""]))
        hands[goal] = plot
    parts = dict(plots.PARTS, goals=hands)
    question += f"\nChoose one of these goals for the situation and include it in plots.\n{json.dumps(parts, ensure_ascii=False)}"
    writing = dict(combination="combination", opening="line", mark="line", lines=["line", 5], endings=["line", 2])
    style = _ask(row, INSTRUCTIONS + SITUATION, question, dict(FORM, situation=writing), dict(keys, combination=hands))
    first = style["lords"][0]
    text = style["situation"]
    plot = hands[text.pop("combination")]
    names = [n for group in style["denizens"] for n in foes.DENIZENS[group]["names"]]
    plot.update(text, names_pool=names, token=rng.choice(style["finds"]), lord=first["name"])
    return dict(style, place=style["places"][0], lord=first["name"], aim=first["aim"], situation=plot,
                things=[dict(thing, kind=kind) for kind, group in style["things"].items() for thing in group])


def _folder(data_dir):
    return (data_dir or Settings.from_env().data_dir) / "dungeons" / "styles"


def keep(style, *, data_dir=None):
    """Keep a discovery under a fresh key, even when two places share a title."""
    folder = _folder(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    key = "own_" + token_hex(8)
    (folder / f"{key}.json").write_text(json.dumps(style, ensure_ascii=False, indent=2))
    return key


def kept(data_dir=None):
    return {p.stem: json.loads(p.read_text()) for p in sorted(_folder(data_dir).glob("*.json"))}
