"""Source-scoped information shared by Bell-Tower and future observers.

``publish(engine, viewer, source, owner, kind, details, expires)`` commits a
private reading as an ordinary condition. ``readings(engine, viewer)`` returns
only that viewer's active readings. Directions never grant sight, identity or
an exact position. All values are JSON primitives; normal condition persistence,
expiry and mechanical replay apply. No grants means no state or query changes.

``sources(engine)`` derives ongoing sources from native conditions and zones.
Authored ``information_profile`` metadata supplies classifications that cannot
be inferred mechanically. It never guesses a tag from damage, names or prose.
Subjective declarations use the normal owner-bound choice transport in the
source plug-in; publication alone cannot establish mechanical authority.
"""
import re
from copy import deepcopy
from typing import Any, Callable


def normalize_world_sources(rows, width, height):
    """Map-owner authored fixed environmental effects, never actor declarations.

    Empty/absent input is inert. Profiles require explicit geometry, affected
    materials/authority, Source CL/DC and the source's contest bonus. Values are
    sealed with the native map, not inferred from names or visual decoration.
    """
    if rows is None:return []
    if not isinstance(rows,list) or len(rows)>64:raise ValueError('Use at most 64 environmental source profiles.')
    out=[];ids=set()
    required={'id','name','shape','x','y','z','size_ft','height_ft','source_cl','save_dc','check_bonus','removes','targets','duration_rounds','cadence_rounds','source_rule'}
    for row in rows:
        if not isinstance(row,dict) or set(row)!=required:raise ValueError('Supply the complete environmental source profile.')
        if (not isinstance(row['id'],str) or not row['id'] or len(row['id'])>80 or row['id'] in ids
                or not isinstance(row['name'],str) or not row['name'].strip() or len(row['name'])>120):
            raise ValueError('Environmental source identities and names must be distinct bounded text.')
        if not isinstance(row['source_rule'],str) or not row['source_rule'].strip() or len(row['source_rule'])>2000:
            raise ValueError('Supply the environmental source’s controlling rule.')
        if row['shape'] not in ('sphere','cube','cylinder'):raise ValueError('Choose a sphere, cube or cylinder.')
        for key,low,high in [('x',0,width-1),('y',0,height-1),('z',0,100),('size_ft',5,600),('height_ft',5,600),
                             ('source_cl',0,40),('save_dc',1,60),('check_bonus',-20,60),('duration_rounds',0,14400),('cadence_rounds',1,14400)]:
            if type(row[key]) is not int or not low<=row[key]<=high:raise ValueError('Environmental source statistics must be bounded whole numbers: '+key)
        if (not isinstance(row['removes'],list) or not row['removes']
                or any(type(v) is not str for v in row['removes']) or len(set(row['removes']))!=len(row['removes'])
                or not set(row['removes'])<={'smoke','dust','airborne_particles'}):raise ValueError('Name exactly the particles this source removes.')
        if row['targets'] not in ('mundane','cultivated','both'):raise ValueError('Name whether the source removes mundane or cultivated particles, or both.')
        ids.add(row['id']);out.append(deepcopy(row))
    return out


# Shared reviewer of where a stored benefit came from, and whether a technique's own printed record
# protects its effects.
#
# These plug-ins ask the same underlying question and must get the same answer:
#
# * Unweave Pattern ends "an Active Qi Pattern" only. The core
#   rules forbid ending "Domains, secret inherited arts, long-term magical formation projects, artifact powers
#   or campaign-scale magic" without explicit permission, and an effect whose source cannot be identified is not
#   offered: ``ordinary_source`` / ``protected_power`` here.
# * ``combat/effect_endings.py`` -- Internal Hammer's printed "Choose one ongoing physical or martial effect
#   affecting the target, such as a stance, guard, body enhancement, rage-like state, mobility technique, or
#   temporary damage reduction", which its own rider limits to effects that "depend on the target's bodily or
#   spiritual structure": "Internal Hammer does not suppress Domains, Secret Inheritances, permanent
#   transformations, artifacts, or effects that do not depend on the target's bodily or spiritual structure."
#   ``bodily_effect`` answers exactly that.
#
# * Seal-Breaking Warmth repeats a save only for an ordinary
#   attributed restriction; it also checks source level and its own printed exclusions.
#
# All read the OWNER'S PRINTED RECORD (``combat/authority/typed_mechanics/rules_text.json`` by mechanic id) and
# the technique's own typed source, never an ability's name or its catalogue key: a Domain, a Secret Inheritance,
# a Formation project, an artifact or campaign-scale power is protected because its printed record says so, and
# anything whose printed record cannot be read fails closed. Nothing here rolls, mutates a fight or is
# plug-in specific; an ordinary creature that bears no stored benefit is never touched.

import re
from typing import Any
# The owner names a talent's category in these labelled lines; "Tags:" carries the same list on some records.
_QIWEAVING_CATEGORY_LINE = re.compile(r"^(?:Source Category|Effect Category|Pattern Type|Talent Type|Tags):", re.I)
# "Secret Inheritance", and the owner's own variants of the phrase ("Secret Music Inheritance",
# "Secret Formation Inheritance", "Secret Unmaking Inheritance").
_SECRET_PHRASE = re.compile(r"\bSecret(?:\s+\w+)?\s+Inheritance\b", re.I)
_SECRET_TAG = re.compile(r"\bSecret\b", re.I)


def rules_text() -> dict[str, str]:
    """The owner's printed text for every talent, by mechanic id: the one loader (combat/status_text.printed_rules)."""
    from . import status_text

    return status_text.printed_rules()


def source_of(action: Any) -> str:
    """The mechanic id one compiled action came from: its typed source, else the third field of its
    ``action:typed.<sheet>.<mechanic>`` id with any "+variant" or "#mode" suffix removed."""
    parameters = getattr(action, "parameters", None) or {}
    source = str(((parameters.get("typed") or {}).get("source")) or "")
    if source:
        return source
    parts = str(getattr(action, "source_definition_id", "") or "").split(".", 2)
    return parts[2].split("+")[0].split("#")[0] if len(parts) == 3 else ""


def _classifying_lines(text: str) -> list[tuple[str, bool]]:
    """(line, is_a_category_line) for the owner-authored lines that classify a talent's own power: its title, a
    labelled category or tag line, a standalone category line ("Secret Formation Inheritance", optionally bolded) and the
    Prerequisite that grants it.  Body prose is deliberately left out, so a rule that merely mentions the phrase
    ("this cannot end a Secret Inheritance") never classifies the record it lives in."""
    rows: list[tuple[str, bool]] = []
    titled = False
    for raw in str(text).splitlines():
        line = raw.strip()
        if not line:
            continue
        if not titled:
            rows.append((line, False))
            titled = True
        elif _QIWEAVING_CATEGORY_LINE.match(line):
            rows.append((line, True))
        elif _SECRET_PHRASE.fullmatch(line.strip("*")):
            rows.append((line.strip("*"), False))  # standalone printed category, including unbolded records
        elif line.startswith("**") and line.endswith("**") and ":" not in line:
            rows.append((line.strip("*"), False))
        elif line.lower().startswith("prereq"):
            rows.append((line, False))
    return rows


def classifies_as_secret_inheritance(typed: dict[str, Any], text: str) -> bool:
    """Whether the owner classifies this talent's own printed record as a Secret Inheritance.

    The owner says so in the record's title ("Secret Inheritance - ...", "SECRET INHERITANCE - ...", "Secret Music
    Inheritance - ..."), in a labelled category or tag line, in a bolded category line, or in the Prerequisite that
    grants it.  A bare ``Secret`` counts only on an explicit category line, which is how the Equipment and Source
    scriptures declare theirs ("Tags: Armor, Guard, Secret").  An unknown record is not an inheritance, so whatever
    limit asked the question still applies to it.
    """
    rows = _classifying_lines(text)
    fields = [str(typed.get(key) or "").replace("_", " ") for key in ("source_category", "pattern_category")]
    fields.extend(line for line, _category in rows)
    if any(_SECRET_PHRASE.search(field) for field in fields):
        return True
    return any(_SECRET_TAG.search(line) for line, category in rows if category)


def is_secret_inheritance(action: Any) -> bool:
    """Whether one compiled action is a Secret Inheritance, read from its own printed record.  Default-inert: an
    action with no printed record of its own (an ordinary basic attack, a maneuver) is not one."""
    if action is None:
        return False
    parameters = getattr(action, "parameters", None) or {}
    typed = parameters.get("typed") or {}
    if not typed or parameters.get("basic"):
        return False
    return classifies_as_secret_inheritance(typed, rules_text().get(source_of(action), ""))


import re
from typing import Any, Callable

# "Domain", "Secret Inheritance" (and the owner's "Secret Music / Formation / Unmaking Inheritance"),
# "Formation project", "artifact" / "artifact-level", "campaign-scale": the protected categories.
PROTECTED = re.compile(r"\b(?:Domain|Secret(?: \w+)? Inheritance|Formation project|artifact(?:[ -]level)?|campaign[ -]scale)\b", re.I)
DOMAIN_DECLARATION = re.compile(
    r"^(?:You\s+)?(?:establish|create)\s+a\s+(?:[\w-]+\s+){0,4}Domain"
    r"(?=[.,;]|$|\s+(?:of|in|where|centered|and|that|which)\b)", re.I)
_COST_PREFIX = re.compile(r"^Cost:\s*\d+\s+(?:CP|[\w-]+ Resource)\s+", re.I)
_CATEGORY_LINE = re.compile(r"^(?:Source Category|Effect Category|Pattern Type|Talent Type):", re.I)
# An effect with no expiry of its own never ends by itself: a permanent transformation, a class feature, a
# gift that is simply part of what the creature is. The same list the shared benefit-suppression helper
# (combat/gate2_engine.py) treats as permanent.
NO_ENDING = ("", None, "UNTIL_REMOVED")


def mechanic_of(action_id: Any) -> str:
    """The mechanic id a compiled action came from, with any "+variant" or "#mode" suffix removed."""
    parts = str(action_id or "").split(".", 2)
    return parts[2].split("+")[0].split("#")[0] if len(parts) == 3 else ""


def printed_text(mechanic_id: Any, rules: Callable[[], dict[str, str]] | None = None) -> str:
    """The owner's printed record for one mechanic id, or "" when there is none (unknown, never a licence).

    ``rules`` is the reader to use; the default is the shared ``rules_text`` in this module. A caller
    passes its own so a test can point this at a fixture record instead of the owner's file.
    """
    if not mechanic_id:
        return ""

    return (rules or rules_text)().get(str(mechanic_id), "")


def protected_power(typed: dict[str, Any], text: str, *, permanent_transformations: bool = False,
                    extra_categories: tuple[str, ...] = ()) -> bool:
    """Inspect the printed record's category lines and direct declarations of one power.

    Owner-authored headings and labelled category fields identify protected powers, as do direct
    "You establish a Weather Domain" declarations. The Spear source joins its declaration to its Cost field;
    strip only that printed cost prefix before applying the same anchored declaration grammar. Core
    Formation is a Realm, not a Formation project; mentioning a protected target, prerequisite or Domain
    Armament does not classify the source. Typed ``source_category`` / ``pattern_category`` fields may
    supply explicit categories, as may the typed category tags the compiler carries on the action.
    In the Bible text the record's own heading is a bullet title under a group heading, so a bullet's
    bold title (the record's title and its parenthetical category) classifies the record the same way
    its old per-record heading did. ``extra_categories`` lets a consumer add its own
    printed exclusions to this same category reader; absent extras retain the
    shared default. Yang Warmth adds Curse, Formation and Narrative Seal.
    """
    fields = [str(typed.get(key) or "").replace("_", " ") for key in ("source_category", "pattern_category")]
    fields.extend(str(tag) for tag in typed.get("tags") or ())
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#") or _CATEGORY_LINE.match(line):
            fields.append(line)
        elif line.startswith("**") and line.endswith("**") and ":" not in line:
            fields.append(line.strip("*"))
        bullet = re.match(r"^[-*]\s+\*\*(.+?)\*\*", line)
        if bullet:
            # The title proper (before any parenthetical), short as a name is: a long bold
            # span is a condition label, not the record's title.
            proper = bullet.group(1).split("(", 1)[0].strip().strip("*").strip()
            if 0 < len(proper.split()) <= 6:
                fields.append(proper)
        if DOMAIN_DECLARATION.match(_COST_PREFIX.sub("", line)):
            return True
    extra = re.compile(r"\b(?:" + "|".join(re.escape(name) for name in extra_categories) + r")\b", re.I) if extra_categories else None
    return any(PROTECTED.search(field) or extra and extra.search(field) or permanent_transformations
               and re.search(r"\bpermanent transformations?\b", field, re.I) for field in fields)


def catalog_action(engine: Any, source_definition_id: Any) -> Any:
    """The compiled action that put an effect on a creature, following a zone or variant source suffix.

    An effect records the action id that applied it, which can carry a ":zone..." / ":own..." / "#..." suffix.
    The longest matching catalogue key is the technique, exactly as ``source_expressions.source_label`` resolves a
    readable name for the same ids. None means the table cannot attribute this effect to any technique.
    """
    source = str(source_definition_id or "")
    action = engine.action_catalog.get(source)
    if action is not None:
        return action
    key = max((key for key in engine.action_catalog
               if source.startswith(key + ":") or source.startswith(key + "#")), key=len, default="")
    return engine.action_catalog.get(key) if key else None


def printed_power(action: Any) -> tuple[dict[str, Any], str] | None:
    """``(typed, printed record)`` for one compiled action, or None when it cannot be read.

    A basic action (an ordinary attack, a maneuver) is never a reviewed power: its printed record is the
    creature's own weapon or body, not an ability whose category the owner classified. So is an action whose
    mechanic id has no printed record at all -- that is an unknown, never a licence.
    """
    if action is None:
        return None
    parameters = getattr(action, "parameters", None) or {}
    typed = parameters.get("typed") or {}
    if not typed or parameters.get("basic"):
        return None
    text = printed_text(typed.get("source") or mechanic_of(getattr(action, "source_definition_id", "")))
    return (typed, text) if text else None


def stored_power(engine: Any, source_definition_id: Any) -> tuple[dict[str, Any], str] | None:
    """``printed_power`` for the technique that put a stored effect on a creature."""
    return printed_power(catalog_action(engine, source_definition_id))


def ends_by_itself(item: Any) -> bool:
    """Whether a stored condition or modifier carries an expiry of its own.

    True for every represented lifetime the engine will age (``START_OF_SOURCE_NEXT_TURN``,
    ``CONCENTRATION_END``, ten rounds for "1 minute", ...); False for one that only ends when something removes
    it, which is what a permanent transformation, a class feature or an artifact's own gift looks like.
    """
    return str(getattr(item, "expires_on", "") or "") not in NO_ENDING


def bodily_effect(engine: Any, item: Any) -> bool | None:
    """Whether a stored benefit is one of the bearer's own temporary bodily or martial states.

    Internal Hammer's printed "Choose one ongoing physical or martial effect affecting the target, such as a
    stance, guard, body enhancement, rage-like state, mobility technique, or temporary damage reduction",
    read with its rider's limit to effects that "depend on the target's bodily or spiritual structure".

    * True -- an ordinary reviewed technique explicitly carries
      ``bodily_martial_effect: true`` on an effect row and the stored benefit
      ends by itself. This metadata classifies the source, not merely the stat
      it changes; it must be backed by the printed bodily/martial dependence.
    * False -- the printed record protects it (a Domain, a Secret Inheritance, a Formation project, an
      artifact or campaign-scale power), or it has no lifetime of its own, so it is part of what the creature
      permanently is rather than something its body is currently doing.
    * None -- the table cannot attribute the effect to a readable, explicitly classified technique, so it cannot answer. The caller
      keeps that a GM decision; the printed text never guesses.
    """
    if not ends_by_itself(item):
        return False
    power = stored_power(engine, getattr(item, "source_definition_id", ""))
    if power is None:
        return None
    if protected_power(*power, permanent_transformations=True):
        return False
    # Ordinary magic is not automatically bodily/martial. Reviewed source data
    # must affirm the printed dependence; absence keeps the choice with the GM.
    return True if any(row.get("bodily_martial_effect") is True
                       for row in power[0].get("effects", ()) if isinstance(row, dict)) else None
