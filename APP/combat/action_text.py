"""Public, read-only action descriptions shared by compilation and tabletop UI.

The compiler uses these descriptions for pre-fight choices; tabletop menus use
the same interface for contextual plug-in help and printed rules text.
"""
from __future__ import annotations

from typing import Any, Callable
from functools import lru_cache
from copy import deepcopy
import functools
import json
import re

from .display_values import type_choice


def _resolved(row: dict[str, Any], *, fallback: Callable[[dict[str, Any]], str] | None,
              with_markup: bool) -> str:
    """The one description resolution every action surface shares.

    ``with_markup`` keeps the printed ``**Label:**`` fields and their line
    structure so the shared hover layout (combat/hover_text.py) can split them
    into labelled lines; without it the text is the flattened prose every
    existing caller already receives, unchanged.
    """
    return _composition_note(row, _resolved_base(row, fallback=fallback, with_markup=with_markup))


def _composition_note(row: dict[str, Any], text: str) -> str:
    """Say which turn slot a modified/composed use spends.

    A modifier variant such as "Demon Mark + Daemonic Augment: Bonus Damage" is the base ability with an
    extra modifier folded into the same use; its button carries no clue that the base spends the Bonus Action
    and the augment rides along. The card names the base and the slot once, in plain words. Presentation only:
    nothing is persisted. Inert for a plain ability (no modifier, no " + " in the label).
    """
    from .action_economy import SPEND
    parameters = row.get("parameters") or {}
    typed = parameters.get("typed") or {}
    modifier = typed.get("modifier") if isinstance(typed.get("modifier"), dict) else None
    label_name = str(row.get("display_name") or row.get("label") or row.get("name") or "")
    if not modifier or not modifier.get("name") or " + " not in label_name:
        return text
    base = label_name.split(" + ", 1)[0].strip()
    slot = SPEND.get(str(row.get("economy") or ""))
    note = (f"{modifier['name']} rides on {base}: together they spend your {slot}." if slot
            else f"{modifier['name']} rides on {base}: together they need no action of their own.")
    return " ".join(part for part in (str(text).strip(), note) if part)


def _button_text(row):
    """A row's own words win over generic record prose: explicit, then the first contextual help."""
    explicit = (row.get("parameters") or {}).get("description")
    if explicit:
        return str(explicit)
    from .equipment_properties import ammunition_description, projectile_description
    from .effect_cover import layout_description
    from .object_interaction import describe_door
    from .mounts import mount_description
    from .option_text import choice_words, printed_option
    # ammunition_description and projectile_description wrap control_help and append their stock
    # sentence, so they must precede it in this first-answer chain or the sentence is unreachable.
    replies = (ammunition_description, projectile_description, control_help,
               layout_description, describe_door, printed_option, _button, forged_ability_text,
               lambda item: ((item.get("parameters") or {}).get("typed") or {}).get("text"),
               mount_description, replacement_choice_help, summon_action_cost, command_help, choice_words)
    # Asked one at a time: a later reply is not worked out once an earlier one has answered.
    return next((str(text) for reply in replies if isinstance(text := reply(row), str) and text), "")


def action_card_text(row, display):
    """Return (live text, context) without changing the shared reference card.

    Replacement/explicit help describes this button, not the unmodified record.
    Keep it ahead of the card and in the DOM context, including the turn slot.
    Each part retains the charged-cost correction even if both have Cost fields.
    A replacement choice states only its own trade: the base card still promises the save or damage
    the choice removes, so the card is left out and the source ability is named instead.
    """
    from .settings_service import is_setting_action
    from .option_text import setting_context
    from .decision_text import cost_as_charged
    from .display_text import clean
    own = _button_text(row)
    # A line the card below already shows is not said a second time above it.
    shown = "" if is_replacement_choice(row) else display["text"]
    if _card_says(shown, own)[1]:
        own = ""
    context = setting_context(row, own) if is_setting_action(row) else _composition_note(row, own)
    context = "\n\n".join(part for part in context.split("\n\n") if not _card_says(shown, part)[1])
    # The reference HTML explains abbreviations with <abbr>; plain consumers
    # (including model seats) need the same explanations without that markup.
    source = f"Source ability: {display['title']}."
    body = source if is_replacement_choice(row) else f"{display['text']}\n\n{source}"
    context, body = ("\n".join(clean(line) for line in text.splitlines())
                     for text in (context, body))
    if "costs" in row and not is_setting_action(row):
        context, body = (cost_as_charged(text, row["costs"]) for text in (context, body))
    parts = (body, context) if is_setting_action(row) and not (row.get("parameters") or {}).get("inert") else (context, body)
    return "\n\n".join(part for part in parts if part), context


def _resolved_base(row: dict[str, Any], *, fallback: Callable[[dict[str, Any]], str] | None,
                   with_markup: bool) -> str:
    from .status_text import printed_excerpt

    parameters = row.get("parameters") or {}
    typed = parameters.get("typed") or {}
    own = _button_text(row)
    from .settings_service import is_setting_action
    if is_setting_action(row):
        from .option_text import setting_text
        help_text = own or (fallback(row) if fallback else "")
        return setting_text(row, str(help_text or ""), with_markup=with_markup)
    if own:
        return own

    # A choice another talent adds (a Meld) reads that talent's own text.
    candidates = [typed.get("option_from"), typed.get("forged_from"), typed.get("source"), typed.get("option_of")]
    for record in candidates:
        if record:
            text = printed_excerpt(str(record), with_markup=with_markup)
            if text:
                return text
    if fallback:
        text = fallback(row)
        if text:
            return str(text)
    return ""


def describe_action(row: dict[str, Any], *, fallback: Callable[[dict[str, Any]], str] | None = None) -> str:
    """Describe an action row using plug-in context, selected printed text, then fallback.

    ``row`` is a compiled action or a presentation-only row with ``parameters``.
    The optional fallback lets tabletop add its compiled evidence without making
    compiler callers depend on tabletop internals.
    """
    return _resolved(row, fallback=fallback, with_markup=False)


def layout_action(row: dict[str, Any], *, fallback: Callable[[dict[str, Any]], str] | None = None,
                  extra: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """One record card (or native layout) plus this use's charged cost and clocks.

    Carded rows retain the complete structured ``mechanics`` for decision seats;
    their default ``text`` and ``player_card`` remain the player-facing overview.
    Native rows use that same mechanical layout directly.
    """
    from .settings_service import is_setting_action
    from .decision_text import cost_as_charged, costs_text
    display = action_display(row)
    markup = _resolved(row, fallback=fallback, with_markup=True)
    charged = "costs" in row and not is_setting_action(row)
    if charged:
        markup = cost_as_charged(markup, row["costs"])
    subject = str(row.get("display_name") or row.get("label") or row.get("name") or "Ability")
    mechanics = deepcopy(_layout_resolved(subject, markup, tuple(extra)))
    if display:
        markup, context = action_card_text(row, display)
        from factory_authoring.record_display import record_display
        params = row.get("parameters") or {}
        modifier = ((params.get("typed") or {}).get("modifier") or {}).get("id")
        records = [modifier, *list(params.get("shape_talents") or [])]
        related = {card["record_id"]: card for key in records if key and (card := record_display(key))
                   and card["record_id"] != display["record_id"]}
        cost = costs_text(row["costs"]) if charged else ""
        return {"text": " ".join(part for part in (markup, *extra) if part),
                "player_card": display, "related_cards": list(related.values()), "mechanics": mechanics,
                "context": " ".join(part for part in (context, f"Cost: {cost}." if cost else "", *extra) if part)}
    return mechanics


def action_display(row):
    """Record presentation for every action/variant/chip, separate from compilation.

    A button that is one choice of its ability, and whose own line stands among the card's other lines, gets a card
    that says that line alone: the whole ability stays under Rules.
    """
    display = _record_card(row)
    if display:
        own = _button_text(row)
        params = row.get("parameters") or {}
        choice = any(params.get(key) for key in ("augment_key", "menu_toggle")) or (params.get("typed") or {}).get("option_label")
        if _card_says(display["text"], own)[0] and (choice or len(own) > len(display["text"])):
            display = _record_card(row, own)
    return display


def _card_says(card, said):
    """(any, every) of ``said``'s full sentences that ``card`` already shows."""
    told = [line for line in map(_plain_words, re.split(r"(?<=[.!?])\s+|\n", said)) if len(line.split()) >= 7]
    shown = _plain_words(card) if told else ""
    return any(line in shown for line in told), bool(told) and all(line in shown for line in told)


@lru_cache(maxsize=4096)
def _plain_words(text):
    text = re.sub(r"\bcultivation points?\b", "CP", text, flags=re.I)
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\bProficiency Bonus\b", "PB", text).casefold()))


def _record_card(row, line=""):
    from factory_authoring.record_display import record_display
    from .settings_service import is_setting_action
    from .option_text import setting_display
    if is_setting_action(row):
        return setting_display(row, line)
    params = row.get("parameters") or {}
    typed = params.get("typed") or {}
    source = str(row.get("source_definition_id") or "")
    compiled = source.split(".", 2)[-1].split("#", 1)[0].split("+", 1)[0] if source.startswith("action:typed.") else ""
    # Native stat-block actions carry the summoning ability as provenance, not
    # as their own record. Their button provider describes the creature's use.
    # A forged technique is the same: forged_from credits the talent it was forged from, whose card describes a
    # different delivery; the forged-technique provider writes this button's own rule and names the source.
    if (compiled.startswith("summon.") or typed.get("own_card_text")
            or typed.get("forged_from")):
        # own_card_text: the row names its own printed Basic Pattern in its words, which must not be replaced by the shared Set/Pulse card.
        return None
    for record in (typed.get("option_from"), typed.get("source"), typed.get("option_of"), compiled):
        # "who lends it::the ability": the printed rule is the ability's own.
        display = record_display(str(record or "").rpartition("::")[2].partition("+")[0], typed.get("option_label") or "", line=line)
        if display:
            return display
    label = str(row.get("display_name") or row.get("label") or row.get("name") or "")
    feature, _, option = label.partition(":")
    return record_display(feature.strip(), option.strip(), line=line)


@lru_cache(maxsize=2048)
def _layout_resolved(subject: str, markup: str, extra: tuple[str, ...]) -> dict[str, Any]:
    """Cache formatting after live rule/plug-in/cost resolution, by all its inputs.

    No row, hook result or authority identity is cached: they resolve on every
    call. A changed cost, selected source, plug-in sentence or usage explanation
    changes the resolved strings. The public caller copies mutable hover lists.
    """
    from . import hover_text
    from .status_text import plain

    _lead, fields = hover_text.split_fields(markup)
    retain_markup = bool(fields) or hover_text.has_structural_blocks(markup)
    return hover_text.layout(
        subject=subject, kind="ability", markup=markup if retain_markup else "",
        summary=hover_text.summary_for(subject, fields),
        extra=([plain(markup)] if not retain_markup and markup.strip() else []) + list(extra))


def control_help(row: dict[str, Any]) -> str | None:
    from .tabletop import attack_to_hit, damage_text, saving_throw_text

    typed = (row.get("parameters") or {}).get("typed") or {}
    numbers = typed.get("numbers") or {}
    effects = typed.get("effects") or []
    kinds = {eff.get("type") for eff in effects}
    if "escape_grapple" in kinds:
        eff = next(eff for eff in effects if eff.get("type") == "escape_grapple")
        bonus = int(eff.get("bonus", numbers.get("escape_bonus")) or 0)
        check = f"{eff['check_skill']}" if eff.get("check_skill") else "Strength (Athletics) or Dexterity (Acrobatics), using your better bonus"
        from .status_text import DEFAULT_FORMULA
        # The button cannot see who is holding the reader, so it states the ordinary default
        # and the ways a hold may differ instead of promising a number (the
        # owner's default is a default, and some holds set their own DC or repeat a save).
        return (f"Action: escape a grapple or pin affecting you. Check {check} "
                f"(1d20{bonus:+d}) against the escape Difficulty Class (DC) that hold was created with. "
                f"An ordinary grapple uses {DEFAULT_FORMULA}; an ability may set its own DC, or let you repeat a "
                "saving throw instead of making a check, and the hold's own rule wins. "
                "By default, a success ends every pin affecting you, or every grapple if you are not pinned; a failure leaves them in place. "
                "A Pinned creature breaks the pin first and must escape any grapple on a later turn. "
                "Your Grappled and Pinned statuses show each hold's DC; by default, use the highest DC among your pins, or among your grapples if you are not pinned. "
                "If an ability lets you choose an individual hold, use only the chosen hold's DC "
                "and check or saving throw; success ends only that hold. "
                "Independent bindings and burials stay in place: use Escape the binding or Dig free for those conditions.")
    if "release_grapple" in kinds:
        return "No action or cost: let go of a creature you are grappling. Its Grappled condition from your hold ends immediately."
    if "recover_weapon" in kinds:
        return "Bonus action: pick your dropped weapon back up. You can attack with it again once it is in your hands."
    if "take_weapon" in kinds:
        return "Bonus action: take a dropped weapon within 5 feet. You can use it while holding it; its previous owner cannot recover it from the ground."
    if "grab_improvised" in kinds:
        return "Use your free object interaction this turn to grab a loose object as an improvised weapon. It deals 1d4 Bludgeoning damage plus your Strength modifier; you keep it until you throw it."
    if any(eff.get("type") == "remove_condition" and eff.get("condition") == "burning" for eff in effects) and not typed.get("source"):
        return "Action: extinguish one Burn affecting you or a creature within 5 feet. No check or cultivation points are required; that Burn stops dealing damage."
    if any(eff.get("type") == "remove_condition" and eff.get("condition") == "dream_sleep" for eff in effects) and not typed.get("source"):
        return "Action: shake an ally within 5 feet awake. No check or cultivation points are required; their Dream Sleep ends."
    if "wall_breach" in kinds:
        opening = any(eff.get("result") == "opening" for eff in effects)
        bonus = int(numbers.get("check_bonus") or 0)
        if opening:
            return (f"Action while adjacent to a Puzzle Wall: make an Intelligence (Investigation) check (1d20{bonus:+d}) against its creator's Cultivation Save DC. "
                    "Success creates a 5-foot opening until the start of your next turn. Failure leaves it closed; the printed rule also lets its creator move you 5 feet, which the table does not run.")
        return (f"Action, while Large or larger and adjacent to a Dune Wall: make a Strength (Athletics) check (1d20{bonus:+d}) against its creator's Cultivation Save DC. "
                "Success collapses the wall's 5-foot section; failure leaves it standing.")
    if (typed.get("source") in {"improvised_weapon", "unarmed_strike"} or typed.get("unarmed_option")
            or typed.get("opportunity_of") or str(typed.get("source") or "").startswith("tianxia.mortal.weapon.")):
        attack = next((eff for eff in effects if eff.get("type") == "attack"), None)
        save = next((eff for eff in effects if eff.get("type") == "save"), None)
        option = typed.get("unarmed_option")
        if save and option:
            result = {"grapple": "grappled (its Speed becomes 0 until it escapes)",
                      "shove_push": "pushed 5 feet away", "shove_prone": "knocked Prone"}[option]
            maneuver = "Grapple" if option == "grapple" else "Shove"
            text = (f"Action: use {maneuver} in place of one unarmed attack. Target a creature within {row.get('range_ft') or 5} feet, "
                    f"at most one size larger than you. It makes a {saving_throw_text(save, numbers)}. "
                    f"On failure it is {result}; on success it is unaffected.")
            if option == "grapple":
                text += " You need a free hand to hold it."
            if attack:
                count = int(attack.get("count") or 1)
                # These are the *remaining attacks of the same Attack action*, not extra unarmed strikes: the
                # 2024 Attack action lets you mix a weapon attack, an Unarmed Strike, a Grapple and a Shove,
                # one per attack. So describe the delivery the character actually has -- the weapon in hand when
                # a melee weapon is held, otherwise the unarmed strike.
                armed = str(attack.get("attack_kind") or "") == "weapon"
                rest = (f"remaining attack{'s' if count != 1 else ''} with the weapon in your hand" if armed
                        else f"remaining unarmed attack{'s' if count != 1 else ''}")
                text += (f" Then make {count} {rest} as part of the same Attack action; "
                         f"roll 1d20{attack_to_hit(typed):+d} against the target's Armor Class. "
                         f"Each hit deals {damage_text({**typed, 'effects': [attack]}, int(numbers.get('cl') or 1)) or 'the listed damage'}.")
            return text
        if attack:
            count = int(attack.get("count") or 1)
            economy = {"REACTION": "Reaction when a visible hostile creature leaves your reach willingly without Disengaging",
                       "ACTION": "Action", "BONUS_ACTION": "Bonus action", "NONE": "No additional action"}.get(
                           row.get("economy"), "Using the listed action timing")
            text = (f"{economy}: make {count} attack{'s' if count != 1 else ''}; roll 1d20{attack_to_hit(typed):+d} "
                    f"against the target's Armor Class. Each hit deals {damage_text(typed, int(numbers.get('cl') or 1)) or 'the listed weapon damage'}.")
            parameters = row.get("parameters") or {}
            if parameters.get("following_strike"):
                text += (" Following Strike: after your off-hand Paired Strike, make this extra attack as part of the same Bonus action "
                         "or Attack action if Nick or Ambidexterity moved that strike there; once per turn. "
                         "Target a different creature from that strike; your lead weapon must have hit this turn.")
            # A turn flag is a general legality gate, not a paired-strike marker.
            elif typed.get("pair_role") == "answer" and row.get("economy") == "NONE" and parameters.get("requires_turn_flag"):
                if not (typed.get("weapon") or {}).get("omits_ability_damage"):
                    text += (" Ambidexterity: after attacking with your other qualifying weapon, expend Martial Focus "
                             "(your held combat focus; it is spent) to make this off-hand attack as part of the Attack action "
                             "instead of costing a Bonus action, with your ability modifier added to its damage; once per turn.")
                else:
                    text += " Nick: after attacking with your other qualifying weapon, this off-hand attack is part of the Attack action instead of costing a Bonus action."
            elif typed.get("pair_role") == "answer" and row.get("economy") == "BONUS_ACTION" and parameters.get("requires_turn_flag"):
                text += " Make this off-hand attack after attacking with your other qualifying weapon as part of the Attack action."
            if typed.get("long_range_ft"):
                thrown = ("thrown" in str((typed.get("weapon") or {}).get("properties") or "").lower()
                          or typed.get("source") == "improvised_weapon")
                delivery = "Throw it" if thrown else "Fire it"
                retention = "you no longer hold it afterward" if thrown else "you keep the weapon afterward"
                if thrown and (typed.get("thrown_equipment") or {}).get("returning_inscription"):
                    retention = ("Returning Inscription brings it back to your free hand without an action, "
                                 "unless an area blocks teleportation or extradimensional movement")
                text += f" {delivery} up to {typed['range_ft']} feet normally, or {typed['long_range_ft']} feet with disadvantage; {retention}."
            else:
                text += f" Target a creature within {row.get('range_ft') or 5} feet."
            if typed.get("source") == "unarmed_strike" and not row.get("costs") and not typed.get("modifier"):
                text += " An Unarmed Strike is a punch, kick or similar blow: it needs no weapon and costs no Qi, Stamina or other resource."
            return text
        if save:
            result = "grappled (its Speed becomes 0 until it escapes)" if typed.get("unarmed_option") == "grapple" else "pushed 5 feet away or knocked Prone, as selected"
            return (f"Action: target a creature within {row.get('range_ft') or 5} feet, at most one size larger than you. "
                    f"It makes a {saving_throw_text(save, numbers)}. On failure it is {result}; on success it is unaffected.")
    return None


_ECONOMY = {"ACTION": "Action", "BONUS_ACTION": "Bonus Action", "REACTION": "Reaction",
            "NONE": "No action needed"}
_SHAPES = {"sphere": "radius", "burst": "radius", "cone": "cone", "line": "line",
           "square": "square", "cube": "cube", "wall": "wall", "ring": "ring"}
# The engine's expiry names, in the words the printed rules use for them.
_WHEN = {"triggering_attack": "against the attack that sets it off", "until_start_of_next_turn": "until the start of your next turn",
         "until_start_of_your_next_turn": "until the start of your next turn",
         "until_end_of_your_next_turn": "until the end of your next turn",
         "until_end_of_turn": "until the end of the current turn",
         "end_of_turn": "until the end of the current turn",
         "start_of_source_next_turn": "until the start of your next turn",
         "until_start_of_source_next_turn": "until the start of your next turn",
         "until_end_of_its_next_turn": "until the end of its next turn",
         "until_start_of_its_next_turn": "until the start of its next turn",
         "end_of_source_next_turn": "until the end of your next turn",
         "until_end_of_current_turn": "until the end of the current turn",
         "until_end_of_scene": "until the end of the scene", "end_of_scene": "until the end of the scene", "scene": "until the end of the scene",
         "until_short_rest": "until the next Short Rest", "until_long_rest": "until the next Long Rest",
         "temp_hp_gone": "while the Temporary Hit Points last", "next_attack": "for the next attack", "next_save": "for the next saving throw",
         "concentration": "while you maintain Concentration on this technique",
         "special": "",
         "instant": "immediately"}


def _ability(word: Any) -> str:
    """Use the public save formatter for single abilities and supported alternatives."""
    from .tabletop import saving_throw_text

    name = str(word or "").strip().lower()
    if not name or name == "none":
        return ""
    return (saving_throw_text({"ability": name}, {}) or "").removesuffix(" save")


# Mirror typed_executor's evidence/on turn grammar without reading private engine state.
_WHOSE = r"(?P<who>your|its|their|his|her|the \w+(?:'|’)s|that \w+(?:'|’)s)"
_LEAD = r"(?:until|before|expires at|ends at)"
_TURN_PHRASES = (
    ("end", re.compile(rf"\b{_LEAD} the end of {_WHOSE} (?:next|following) turn\b", re.I)),
    ("start", re.compile(rf"\b{_LEAD} (?:the start of )?{_WHOSE} (?:next|following) turn\b", re.I)),
    ("over", re.compile(r"\b(?:(?:until|before) the end of (?:the current|this|that|the|your|its|their)|(?:for )?the rest of (?:the|this|that)"
                        r"(?: current)?) turn\b", re.I)),
)


def _stated_turn(effect: dict[str, Any], holder: str) -> str:
    """First executor-recognized turn phrase, evidence before on; 'your' is the source."""
    for field in ("evidence", "on"):
        text = re.sub(r"\s+", " ", str(effect.get(field) or ""))
        found = [(match.start(), edge, (match.groupdict().get("who") or "").lower())
                 for edge, pattern in _TURN_PHRASES for match in pattern.finditer(text)]
        if found:
            _, edge, whose = min(found)
            if edge == "over":
                return "until the end of the current turn"
            owner = "your" if whose == "your" else holder
            return f"until the {edge} of {owner} next turn"
    return ""


_LATER = {2: "second", 3: "third", 4: "fourth"}


def _when(effect: dict[str, Any], *, who: str = "it") -> str:
    when = _when_once(effect, who=who)
    return when.replace("next turn", f"{_LATER.get(effect['turns'], str(effect['turns']) + 'th')} turn from now") if effect.get("turns", 1) > 1 else when


def _when_once(effect: dict[str, Any], *, who: str = "it") -> str:
    """Explicit expiry, then evidence/on turn wording, then generic duration."""
    holder = "your" if who == "you" else "its"
    turn_names = {
        "start_of_target_next_turn": f"until the start of {holder} next turn",
        "start_of_holder_next_turn": f"until the start of {holder} next turn",
        "end_of_holder_next_turn": f"until the end of {holder} next turn",
        "end_of_target_next_turn": f"until the end of {holder} next turn",
        "start_of_self_next_turn": f"until the start of {holder} next turn",
        "target_next_turn": f"until the end of {holder} next turn",
        "until_end_of_next_turn": f"until the end of {holder} next turn",
        "end_of_current_turn": "until the end of the current turn",
        "concentration_end": "while you maintain Concentration on this technique",
        "until_removed": "until removed",
    }
    for key in ("expires_on", "duration"):
        if key == "duration":
            stated = _stated_turn(effect, holder)
            if stated:
                return stated
        value = effect.get(key)
        name = str((value.get("kind") if isinstance(value, dict) else value) or "").strip().lower()
        if name and name != "instant":
            if isinstance(value, dict) and name in ("rounds", "minutes", "hours"):
                amount = value.get("amount") or 1
                if amount in _FORMULAS:
                    return f"for a number of {name} equal to {_FORMULAS[amount]}"
                amount = int(amount)
                return f"for {amount} {name.rstrip('s')}{'s' if amount != 1 else ''}"
            if isinstance(value, dict) and value.get("text"):
                return str(value["text"]).strip().rstrip(".")
            return turn_names[name] if name in turn_names else _WHEN.get(name, f"for {_words(name)}")
    return ""


def _words(text: Any) -> str:
    return str(text or "").replace("_", " ").strip()


def _catalogued(key: Any) -> bool:
    """Whether every player knows this condition by its name."""
    from .condition_text import condition_table

    return str(key or "") in condition_table()


def _condition_name(key: Any) -> str:
    """A condition's own catalog name when the owner gave it one ("Prone"), else readable words."""
    from .condition_text import condition_table

    name = str(key or "").strip()
    if not name:
        return ""
    entry = condition_table().get(name) or {}
    return str(entry.get("name") or _words(name)).replace("_", " ").strip()


def _amount(effect: dict[str, Any], typed: dict[str, Any]) -> str:
    """Format carried amounts without losing weapon context or changing compiled rows.

    The shared formatter reads damage rows; healing uses the same dice/formula arithmetic
    with no damage type. Formula-only amounts use the shared static display lookup.
    """
    from .tabletop import damage_text
    from .display_values import display_formula_value

    numbers = typed.get("numbers") or {}
    display = {**effect, "type": "damage"}
    if effect.get("type") in ("healing", "heal", "damage_modifier"):
        display["damage_types"] = []
    amount = damage_text({**typed, "effects": [display]}, int(numbers.get("cl") or 1))
    if (effect.get("type") in ("healing", "heal", "temp_hp", "damage_modifier")
            and not effect.get("dice") and not effect.get("dice_by_cl")
            and effect.get("formula") not in (None, "", "none")):
        formula = str(effect["formula"])
        try:
            value = int(effect.get("flat") or 0) + display_formula_value(formula, numbers)
        except ValueError:
            return f"equal to {_FORMULAS.get(formula, _words(formula))}"
        types = type_choice(display.get("damage_types"))
        return f"{value} {types}".strip()
    return amount


# A formula-only row (a Self-Damage Drawback: "damage equal to your Proficiency Bonus") carries
# no dice and no flat number, so the shared damage reader has nothing to print for it.
_FORMULAS = {"pb": "your Proficiency Bonus",
             "2*pb": "twice your Proficiency Bonus",
             "half_pb": "half your Proficiency Bonus",
             "half_pb_up": "half your Proficiency Bonus, rounded up",
             "key_ability_modifier": "your Path key ability modifier",
             "2*key": "twice your Path key ability modifier",
             "level": "your Cultivation Level",
             "2*cl": "twice your Cultivation Level",
             "trigger_damage": "the damage dealt",
             "half_trigger": "half the damage dealt",
             "half_trigger_damage": "half the damage dealt",
             "mount_str": "your mount's Strength modifier"}
# "you gains" is not a word: the second person takes the plain verb.
_SECOND_PERSON = (("gains ", "gain "), ("takes ", "take "), ("becomes ", "become "),
                  ("regains ", "regain "), ("moves ", "move "), ("makes ", "make "), ("is ", "are "), ("has ", "have "),
                  ("ignores ", "ignore "), ("loses ", "lose "), ("'s ", "r "))
# The subject's own things, named later in the same sentence.
_OWN = re.compile(r"\bits (?=(?:Fly )?Speed\b|movement\b|Concentration\b|next turn\b)")


def _distance(value: Any) -> str:
    """A printed distance in words: a number of feet, or a share of the mover's own Speed."""
    words = {"speed": "its Speed", "half_speed": "half its Speed", "half_fly_speed": "half its Fly Speed", "2*speed": "twice its Speed", "rest_of_move": "the rest of its movement",
             "half_trigger": "half as far as it was moved", "trigger_damage": "as far as it would have been moved",
             "2*trigger_damage": "twice as far as it fell", "any": "any distance"}
    if isinstance(value, str) and value.startswith("speed+"):
        return f"its Speed plus {value[6:]} feet"
    return words.get(value) or (f"{int(value)} feet" if value else "")


#: Kinds of creature that are said without "a".
_QUALITIES = {"unclean", "living", "undead", "daemonic", "incorporeal", "summoned", "possessing"}


def _outcome(effect: dict[str, Any], typed: dict[str, Any], *, who: str = "it") -> str:
    """One compiled effect row, in the words a player needs: what happens, to whom, for how long.

    Only rows the compiled technique actually carries are described; an Augment's extra die is
    already inside the dice, so nothing here restates it.
    """
    from .condition_text import condition_table
    from .display_values import display_formula_value
    from .typed_amounts import by_cl

    # Catalogue previews carry the reader's numbers but no compiled source.
    if "source" not in typed and (numbers := typed.get("numbers")) and "cl" in numbers and "pb" in numbers:
        from .wheel_moves import fill_form, read_values
        effect = fill_form(effect, read_values(numbers["cl"], numbers["pb"]))
    kind = str(effect.get("type") or "")
    when = _when(effect, who=who)

    if kind == "save":
        return _save_outcome(effect, typed, who=who)
    if kind in ("if_marked", "if_not_marked"):
        raw = effect.get("mark")
        names = raw if isinstance(raw, list) else [raw]
        names = [_words(name) for name in names if name]
        subject = "you" if effect.get("applies_to") == "self" else who
        children = _outcomes(effect.get("effects"), typed, who=subject)
        if not names or not children:
            return ""
        verb = "bear" if subject == "you" else "bears"
        if kind == "if_not_marked":
            verb = "do not already bear" if subject == "you" else "does not already bear"
        needed = f"{effect['least']} or more of " if effect.get("least") else ""
        if needed and kind == "if_not_marked":
            verb = "do not bear" if subject == "you" else "does not bear"
        marks = " or ".join(f"{needed}your {re.sub('(?i) mark$', '', name)} mark{'s' if needed else ''}" for name in names)
        return f"if {subject} {verb} {marks}, " + _join(children)
    if kind == "if_lower_cl":
        children = _outcomes(effect.get("effects"), typed, who=who)
        return children and f"if {who} is {'less than' if effect.get('unless') else 'at least'} {effect['by']} Cultivation Level{'s' * (effect['by'] != 1)} below you, " + _join(children)
    if kind == "lasts":
        return _join(_outcomes(effect.get("effects"), typed, who=who))
    if kind == "choose_system":
        children = _outcomes(effect.get("effects"), typed, who=who)
        return f"you choose one system of cultivation {who} uses" + (", and " + _join(children) if children else "")
    if kind == "mark":
        name = _words(effect.get("mark"))
        if not name:
            return ""
        from .status_text import plain
        from .tabletop_service import TabletopService

        # The shared catalog's first sentence explains what a mark means. Later
        # sentences can give its BASE ability's clock; this row owns its deadline.
        key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        reading = plain(TabletopService.MARK_READINGS.get(key, "")).split(". ", 1)[0].rstrip(".")
        reading = re.sub(r"\s*\([^)]*\)", "", reading)
        sentence = f"{who} gains your {name if name.lower().endswith('mark') else name + ' mark'}{_tail(when)}"
        return sentence + (f" ({reading})" if reading and not typed.get("brief") else "")
    if typed.get("forged_from") and ("held_" in str(effect.get("formula")) or kind == "resistance" and "$triggering_type" in (effect.get("damage_types") or [])):
        return ""  # nothing was stored for it, or set it off
    if kind == "damage_modifier" and typed.get("forged_from"):  # only what has been hit can be spared
        from .forged import rules

        types = effect.get("only_damage_types")
        if set(effect) - _SPARES or effect.get("applies_to") == "creatures_in_area" or effect.get("damage_types") and not types or not any(row["kind"] in ("hit", "ally_hit") for row in rules()["triggers"].get(typed.get("trigger"), ())):
            return ""
        only = f", if it is {type_choice(types)} damage" if types else ""
        less = _amount(effect, typed)
        return "" if less.startswith("equal to ") else f"the blow deals {less} less damage{only}"
    if kind in ("damage", "extra_damage") and (name := effect.get("per_mark")):
        bearer = "you" if effect.get("borne_by") else "it"
        return f"{_outcome({**effect, 'per_mark': None}, typed, who=who)} for each {_words(name)} on {bearer}"
    if kind in ("damage", "extra_damage"):
        amount = _amount(effect, typed)
        formula = str(effect.get("formula") or "")
        types = type_choice(effect.get("damage_types"))
        if amount:
            return f"{who} takes {amount} damage{_tail(when)}"
        from .typed_executor import static_formula

        if formula and formula != "none" and (value := static_formula(formula, typed.get("numbers") or {})[0]) is not None:
            return f"{who} takes {value} {types} damage{_tail(when)}".replace("  ", " ")
        if formula and formula != "none":
            base = f"{who} takes damage equal to {_FORMULAS.get(formula, _words(formula))}"
            return f"{base} ({types} damage){_tail(when)}" if types else f"{base}{_tail(when)}"
        flat = int(effect.get("flat") or 0)
        return f"{who} takes {flat} {types} damage{_tail(when)}".replace("  ", " ") if flat or types else ""
    if kind in ("healing", "heal", "recovery_bonus"):
        amount = _amount(effect, typed)
        return f"{who} regains {amount} hit points{', up to half its maximum' * bool(effect.get('to_half'))}{_tail(when)}" if amount else ""
    if kind == "condition" and effect.get("condition") == "no_opportunity_attacks":
        return f"{who} cannot make Opportunity Attacks{_tail(when)}"
    if kind == "held_at_distance":
        anchor = effect.get("anchor")
        point = (f"the other bearer of your {anchor['mark']} mark" if isinstance(anchor, dict)
                 else "a creature you choose" if anchor == "chosen" else "you")
        bar = {"farther": f"move farther from {point}", "both": f"move closer to or farther from {point}",
               "threshold": "cross the edge of an area, a door, a gate or a window"}.get(effect.get("mode"), f"move closer to {point}")
        return f"{who} cannot willingly {bar}{_tail(when)}"
    if kind == "reaction_denied" or kind == "condition" and effect.get("condition") == "reaction_denied":
        return f"{who} cannot take Reactions{_tail(when)}"
    if kind == "condition":
        condition = _condition_name(effect.get("condition"))
        if not condition:
            return ""
        label = (effect.get("condition_data") or {}).get("label") or effect.get("condition_label")
        # Match the executor's target-owned condition expiry, including its default.
        if str(effect.get("condition") or "").lower() == "prone":
            when = "until it stands up (standing up costs half its Speed)"
        elif effect.get("until_escape"):
            when = "until it escapes"
        elif not when:
            duration = typed.get("duration") or {}
            if duration.get("concentration"):
                when = "while you maintain Concentration on this technique"
            elif duration.get("kind") in ("rounds", "minutes"):
                amount = int(duration.get("amount") or 1)
                unit = str(duration["kind"]).rstrip("s")
                when = f"for {amount} {unit}{'s' if amount != 1 else ''}"
            else:
                when = "until the end of its next turn"
        sentence = f"{who} becomes {condition}{_tail(when)}"
        if label:
            if not (sentence := _named_state(who, effect, typed, when)):
                return ""
        elif condition.startswith("Cannot "):
            sentence = f"{who} {condition.lower()}{_tail(when)}"
        elif str(effect.get("condition")).rpartition(".")[2] in _PLAIN:
            sentence = f"{who} {_PLAIN[effect['condition'].rpartition('.')[2]]}{_tail(when)}"
        repeat = effect.get("repeat_save") or {}
        if repeat:
            ability = _ability(repeat.get("ability"))
            checkpoint = "start" if repeat.get("when") == "start" else "end"
            sentence += (f"; {who} repeats the {ability + ' ' if ability else ''}saving throw "
                         f"against your Cultivation Save DC at the {checkpoint} of each of its turns, "
                         f"ending {condition} on a success")
        return sentence
    if kind == "state" and effect.get("label") and effect.get("applies_to") == "target" and not typed.get("forged_from"):  # only its own art reads it
        return _named_state(who, {**effect, "condition_label": effect["label"]}, typed, when)
    if kind == "stop_movement" and typed.get("forged_from") and not typed.get("trigger"):
        return ""  # nobody walks on your own turn
    if kind in _PLAIN:
        return f"{who} {_PLAIN[kind]}{_tail(when)}"
    if kind == "if_creature_kind":
        children = _outcomes(effect.get("effects"), typed, who=who)
        kinds = [name if name in _QUALITIES else f"{'an' if name[0] in 'aeiou' else 'a'} {name}" for name in effect["kinds"]]
        return children and f"if {who} is {' or '.join(kinds)}, " + _join(children)
    if kind == "speed":
        possessive = "your" if who == "you" else "its" if who == "it" else f"{who}'s"
        if effect.get("halved"):
            return f"{possessive} Speed is halved{_tail(when)}"
        if effect.get("doubled"):
            return f"{possessive} Speed doubles{_tail(when)}"
        if effect.get("becomes") is not None:
            return f"{possessive} Speed becomes {int(effect['becomes'])} feet{_tail(when)}"
        amount = effect.get("amount") if effect.get("amount") is not None else effect.get("flat")
        amount = int(amount or 0)
        if not amount:
            return ""
        mode = {"fly": "flying ", "swim": "swimming ", "climb": "climbing ", "burrow": "burrowing "}.get(effect.get("movement_mode"), "")
        if amount == -999:  # how the data says that nothing is left of it
            return f"{possessive} {mode}Speed becomes 0{_tail(when)}"
        change = "increases" if amount > 0 else "drops"
        return f"{possessive} {mode}Speed {change} by {abs(amount)} feet{_tail(when)}"
    if kind == "exhaustion":
        levels = int(effect.get("amount") or 1)
        return f"{who} gains {levels} level{'s' if levels != 1 else ''} of Exhaustion"
    if kind == "temp_hp":
        amount = _amount(effect, typed)
        if not amount:
            return ""
        return f"{who} gains " + (f"Temporary Hit Points {amount}" if amount.startswith("equal") else f"{amount} Temporary Hit Points") + _tail(when)
    if kind == "resistance":
        *most, last = [_words(part) for part in effect.get("damage_types") or [""]]
        types = f"{', '.join(most)} and {last}" if most else last or ("your weapon's kind of" if effect.get("types_from") == "weapon" else "this kind of")
        return f"{who} gains Resistance to {types} damage{_tail(when)}"
    if kind == "ignore_resistance" and typed.get("forged_from"):
        return ""  # a line of its own (_delivery)
    if kind == "ignore_resistance":
        types = " and ".join(_words(part) for part in effect.get("damage_types") or []) or "its damage"
        return f"{'its' if who == 'it' else f"{who}'s"} Resistance is ignored by {types} damage from this technique"
    if kind == "forced_movement":
        # Keep the carried printed clause verbatim, including its reference point and
        # restrictions. Do not turn a pull (or a perpendicular push) into a generic push.
        if effect.get("evidence"):
            return f"Printed movement rule: {effect['evidence']}"
        distance = _distance(effect.get("distance_ft") or effect.get("flat"))
        direction = effect.get("direction")
        reference = {None: "away from you", "": "away from you", "away": "away from you",
                     "toward": "toward you", "toward_center": "toward the area's center",
                     "away_center": "away from the area's center", "down": "toward the ground"}.get(direction)
        if "center" in (reference or "") and not (typed.get("area") or {}).get("size_ft") or (typed.get("area") or {}).get("centered_on_self"):
            reference = (reference or "").replace("the area's center", "you")  # you are the center
        if not reference:
            return ""  # Unknown direction has no faithful generated description.
        verb = "pulled" if direction in ("toward", "toward_center", "down") else "pushed"
        return f"{who} is {verb} {distance} {reference}{_tail(when)}" if distance else ""
    if kind == "movement":
        distance = _distance(effect.get("distance_ft"))
        if not distance:
            return ""
        quiet = " without provoking Opportunity Attacks" if effect.get("no_opportunity_attacks") else ""
        return f"{who} moves up to {distance}{quiet}"
    if kind == "half_damage":
        return f"{who} takes half that damage"
    if kind == "ongoing" and str(effect.get("condition")).rpartition(".")[2] in _PLAIN:
        return f"{who} {_PLAIN[effect['condition'].rpartition('.')[2]]}{_tail(when)}"
    if kind == "ongoing":
        each = _outcomes(effect.get("turn_start_effects"), typed, who=who)
        if _catalogued(effect.get("base_condition") or effect.get("condition")):
            still = " (its Speed becomes 0)" if "speed_zero" in (effect.get("rule") or "") else ""
            state = f"{who} is {(effect.get('condition_data') or {}).get('label') or effect.get('condition_label') or _condition_name(effect.get('condition'))}{_tail(when)}{still}"
        else:
            state = _named_state(who, effect, typed, when)
        return state and state + (f", and at the start of each of its turns {_join(each)}" if each else "")
    if kind == "rider_repeat_group":  # what it holds lasts and ends together
        return _join(_outcomes(effect.get("effects"), typed, who=who))
    if kind == "periodic_damage_state":
        return f"at the start of each of its turns while {_condition_name(effect['requires_condition'])}, {_join(_outcomes(effect['damage'], typed, who=who))}"
    if kind == "if_bloodied":
        return _outcome({"type": "if_target_state", "states": ["bloodied"], "effects": effect["effects"]}, typed, who=who)
    if kind == "if_target_state" and not set(effect) - _ASKS_STATE:
        one = f"{who[0].lower()}{who[1:]}"
        states = [*(_being(state, one) for state in effect.get("states") or []), *(f"{one} is {_condition_name(state)}" for state in effect.get("conditions") or [])]
        children, others = (_outcomes(effect.get(key), typed, who=one) for key in ("effects", "otherwise"))
        return f"if {' or '.join(states)}, {_join(children)}" + (f"; otherwise {_join(others)}" if others else "") if states and children else ""
    if kind == "if_state" and not effect.get("names") and not effect.get("otherwise"):
        states = [*(f"you are {_words(state)}" for state in effect.get("states") or []), *(_being(state, who) for state in effect.get("target_states") or [])]
        children = _outcomes(effect.get("effects"), typed, who=who)
        return f"if {' or '.join(states)}, " + _join(children) if states and children else ""
    if kind == "ac_bonus":
        amount = int(effect.get("flat") or 0) + (display_formula_value(effect["formula"], typed["numbers"]) if effect.get("formula") not in (None, "", "none") else 0)
        if effect.get("duration") == "triggering_attack":
            when = "against that attack" if typed.get("trigger") else "against the next attack until the start of your next turn"
        return f"{who} gains {amount:+d} AC {when}" if amount and when else ""
    if kind in ("advantage", "disadvantage"):
        from .roll_mode_semantics import roll_words
        rolls = roll_words(effect).strip().rstrip(".") if effect.get("on") else ""
        if (effect.get("roll_target") or {}).get("kind") == "incoming_attack":
            return f"{'the next attack' if effect.get('shared_next_attack') else 'each attack'} against {who[:1].lower()}{who[1:]} has {kind.capitalize()}{_tail(when)}"
        moment = str(effect.get("roll")).startswith("triggering") or typed.get("forged_from") and (rolls.startswith(("this ", "triggering")) or not (effect.get("roll_target") or {}).get("kind"))
        return f"{who} has {kind.capitalize()} on {rolls}{_tail(when)}" if rolls and (typed.get("trigger") or not moment) else ""
    if kind == "rider_step" and "distance_ft" in effect:  # a change to somebody else's step names no distance of its own
        quiet = " without provoking Opportunity Attacks" if effect.get("no_oa") or effect.get("no_oa_from_target") else ""
        return f"{who} moves up to {_distance(by_cl(effect.get('distance_by_cl'), typed['numbers'], effect['distance_ft']))}{quiet}"
    if kind == "remove_condition":
        return f"{who} is no longer {_condition_name(effect['condition'])}" if str(effect.get("condition") or "none") in condition_table() else ""
    if kind == "immunity" and effect.get("damage_types"):
        return f"{who} gains Immunity to {' and '.join(map(_words, effect['damage_types']))} damage{_tail(when)}"
    # An effect kind this plug-in does not name: fall back to the owner's own evidence line for
    # the row rather than dropping a real effect or inventing one.
    return effect["evidence"] if effect.get("evidence") and not typed.get("forged_from") else ""


#: What a row that takes damage off a blow may say, to have words of its own.
_SPARES = {"type", "applies_to", "dice", "dice_by_cl", "flat", "formula", "only_damage_types", "damage_types", "duration", "evidence", "ability", "condition", "distance_ft", "on"}
#: What a row that asks for a state of its target may say, to have words of its own.
_ASKS_STATE = {"type", "applies_to", "harmful", "states", "conditions", "effects", "otherwise"}


def _being(state: Any, who: str) -> str:
    """What a creature must be for a state to hold, said of this one: "bear your Prey mark" is "it bears your Prey mark"."""
    from .refusal_words import need

    if isinstance(state, list):  # all of these
        return " and ".join(_being(each, who) for each in state)
    if "|" in state and not state[0].isdigit():  # any of these
        return " or ".join(_being(each, who) for each in state.split("|"))
    said = need(state)
    no, (verb, _, rest) = said.startswith("not "), said.removeprefix("not ").partition(" ")
    if verb == "be":
        verb = "is not" if no else "is"
    elif no:
        verb = f"does not {verb}"
    else:
        verb = "has" if verb == "have" else f"{verb[:-1]}ies" if verb.endswith("ry") else f"{verb}s"
    return f"{who} {verb} {rest}"


def _named_state(who: str, effect: dict[str, Any], typed: dict[str, Any], when: str) -> str:
    """A state with a name of its own and what it does, in the words its status in the fight uses. A Forged Technique leaves out
    one that only its own art reads."""
    from .condition_text import mechanics

    data = effect.get("condition_data") or {}
    rule = data.get("rule") or effect.get("rule") or {}
    if typed.get("forged_from") and not rule and set(data) <= {"label", "rule", "lasts_while"} and not effect.get("turn_start_effects") and not effect.get("speed_delta"):
        return ""
    label = data.get("label") or effect.get("condition_label") or effect.get("mark") or _condition_name(str(effect["condition"]).removeprefix("state.")).title()
    label, _, reading = str(label).partition(": ")
    does = [reading.rstrip(".")] if reading else [line[0].lower() + line[1:] for line in (mechanics(rule) if isinstance(rule, dict) else ["its Speed becomes 0"] * ("speed_zero" in rule))]
    if effect.get("speed_delta") and not reading:
        does.append(f"Speed {effect['speed_delta']:+d} feet")
    if does and not reading and who != "you" and (label.startswith("No ") or not label.istitle()):  # no name of its own, only what it does
        does = [f"it has {line[0].upper()}{line[1:]}" if line.startswith(("advantage", "disadvantage")) else line for line in does]
        return " and ".join([who + does[0][2:] if does[0].startswith("it ") else does[0], *does[1:]]) + _tail(when)
    if not does and not label.istitle():
        return f"{who} is affected{_tail(when)} ({label[0].lower() + label[1:]})"
    return f"{who} gains {label}{_tail(when)}" + (f" ({'; '.join(does)})" if does else "")


_PLAIN = {"deny_teleport": "cannot teleport", "stop_movement": "stops moving", "lose_concentration": "loses its Concentration",
          "no_temp_hp": "cannot gain Temporary Hit Points", "no_invisible": "cannot become Invisible", "no_cp_regain": "cannot regain Cultivation Points", "no_cp_spend": "cannot spend Cultivation Points",
          "no_dash": "cannot Dash", "ignore_difficult": "ignores Difficult Terrain"}


def _tail(when: str) -> str:
    return f" {when}" if when else ""


def _an(word: str) -> str:
    return f"{'an' if word[:1] in tuple('AEIOUaeiou') else 'a'} {word}"


def _save_outcome(effect: dict[str, Any], typed: dict[str, Any], *, who: str) -> str:
    """Render a compiled save and both branches, recursively, wherever it is carried."""
    ability = _ability(effect.get("ability"))
    sentence = f"{who} makes {_an(ability + ' ' if ability else '')}saving throw against your Cultivation Save DC"
    for key, result in (("on_fail", "failure"), ("on_success", "success")):
        outcomes = _outcomes(effect.get(key), typed, who="it" if who.startswith(("Each ", "One ", "The foe")) else who)
        if outcomes:
            sentence += f". On a {result}, " + _join(outcomes)
    return sentence


def _second_person(sentence: str) -> str:
    """A row that costs its user is addressed to the reader as "you", not as "it"."""
    if not sentence.startswith("you "):
        return sentence
    rest = sentence[len("you "):]
    for wrong, right in _SECOND_PERSON:
        if rest.startswith(wrong):
            return "you " + right + _OWN.sub("your ", rest[len(wrong):]).replace("until it stands up", "until you stand up")
    return sentence


def _outcomes(effects: Any, typed: dict[str, Any], *, who: str = "it") -> list[str]:
    rows = [_second_person(_outcome(effect, typed, who="you")) if effect.get("applies_to") == "self" else _outcome(effect, typed, who=who)
            for effect in effects or [] if isinstance(effect, dict)]
    rows = _one_blow([row for row in rows if row])
    return [_second_person(row) for row in rows] if who == "you" else rows


_BLOW = r"(.+ takes |the blow deals )([\dd+]+)((?: [a-z, ]+)? damage)"
_ADDS = r"(.+ gains? \+|.+ is pushed )(\d+)( AC .+| feet away from you)"


def _one_blow(rows: list[str]) -> list[str]:
    """Damage of one kind is read as one amount, however many pieces it was put together from."""
    said: list[str] = []
    for row in rows:
        more = re.fullmatch(_ADDS, row)
        for at, old in enumerate(said):
            if more and (same := re.fullmatch(_ADDS, old)) and same.group(1, 3) == more.group(1, 3):
                said[at], row = f"{same[1]}{int(same[2]) + int(more[2])}{same[3]}", ""
        if not row:
            continue
        if row.startswith("if ") and any(re.fullmatch(_BLOW, old) for old in said):
            row = re.sub(r" takes (?=\d)", " takes another ", row, count=1)
        blow = re.fullmatch(_BLOW, row)
        before = blow and next((at for at, old in enumerate(said) if (same := re.fullmatch(_BLOW, old)) and same[1] == blow[1] and same[3] == blow[3]), None)
        if before is None:
            said += [row] * (row not in said)
            continue
        dice, flat = {}, 0
        for part in f"{said[before][len(blow[1]):-len(blow[3])]}+{blow[2]}".split("+"):
            count, _, sides = part.partition("d")
            if sides:
                dice[sides] = dice.get(sides, 0) + int(count)
            else:
                flat += int(count)
        said[before] = blow[1] + "+".join([*(f"{count}d{sides}" for sides, count in dice.items()), *([str(flat)] if flat else [])]) + blow[3]
    return said


def _delivery(row: dict[str, Any], typed: dict[str, Any]) -> list[str]:
    """What the technique does, read only from its compiled rows.

    combat/forged.py builds the delivery as the FIRST row of ``typed.effects`` (an attack, an
    area save, a Ward's temporary hit points, a movement); the Augments' own saves follow it.
    """
    effects = [effect for effect in typed.get("effects") or [] if isinstance(effect, dict)]
    numbers = typed.get("numbers") or {}
    cl = int(numbers.get("cl") or 1)
    area = typed.get("area") or {}
    size, shape = area.get("size_ft"), str(area.get("shape") or "").lower()
    where = "centred on you" if area.get("centered_on_self") else "where you choose"
    lines: list[str] = []
    first = effects[0] if effects else {}
    feet = f" within {int(row['range_ft'])} feet" if row.get("range_ft") else ""
    if shape in ("cone", "line") and area.get("centered_on_self"):
        where = "that starts at you"
    if first.get("type") == "move_to_aim":
        lines.append(f"You charge up to {first['distance_ft']} feet in a straight line.")
        effects = effects[1:]
        reach = f"Each {'ally' if effects[0].get('applies_to') == 'allies_in_area' else 'foe'} within {first['beside_ft']} feet of your path"
        first = effects[0]
    else:
        whom = "ally" if first.get("applies_to") == "allies_in_area" else "foe" if first.get("applies_to") == "enemies_in_area" else "creature"
        reach = f"Each {whom} in a {size}-foot {_SHAPES.get(shape, shape)} {where}" if size and shape else "The foe that set it off" if typed.get("trigger") else f"One foe{feet}"

    if first.get("applies_to") == "allies_in_area":
        lines += [said + "." for effect in effects if effect.get("applies_to") == "allies_in_area" and (said := _outcome(effect, typed, who=reach))]
    elif first.get("type") == "save":
        creation = "When you create the area: " if typed.get("zone_spec") else ""
        lines.append(creation + _save_outcome(first, typed, who=reach) + ".")
    elif first.get("type") == "attack":
        kind = str(first.get("attack_kind") or "")
        count = int(first.get("count") or 1)
        verb = ("Make a melee or ranged Cultivation Attack" if kind == "cultivation"
                else f"Make a ranged Cultivation Attack{feet}" if "ranged" in kind else "Make a weapon attack")
        hits = _outcomes(first.get("on_hit"), typed)
        sentence = f"{verb}{f' {count} times' if count > 1 else ''}."
        if hits:
            sentence += " On a hit, " + _join(hits) + "."
        lines.append(sentence)
    elif first.get("type") == "temp_hp":
        feet = row.get("range_ft")
        near = f"within {int(feet)} feet" if feet else "within range"
        benefits = [effect for effect in effects if effect.get("applies_to") in ("target", "ally")
                    and effect.get("type") not in ("save", "extra_targets")]
        gains = [_outcome(effect, typed, who="the protected creature" if index else f"You or an ally {near}") for index, effect in enumerate(benefits)]
        lines += [gain[0].upper() + gain[1:] + "." for gain in _one_blow([gain for gain in gains if gain])]

    if first.get("type") not in ("temp_hp", "save") and typed.get("base_form") == "counter":  # an answer may do just what its art does
        plain = [effect for effect in effects if effect.get("applies_to") not in ("self", "allies_in_area") and effect.get("type") not in {*_CARRIERS, "extra_targets", "damage_modifier"}]
        said = ""
        for effect in plain:
            who = "whoever is struck" if effect.get("applies_to") in ("ally", "protected") else "it" if "the foe" in said else "the foe that set it off"
            if does := _outcome(effect, typed, who=who):
                said = _join([each for each in (said, does + " if no damage is left" * bool(effect.get("only_if_zero"))) if each])
        if said:
            lines.append(said[0].upper() + said[1:] + ".")

    # An Augment's own saves: each is a separate roll against a separate target.
    for effect in effects:
        if effect.get("type") == "save" and effect is not first:
            lines.append(_save_outcome(effect, typed, who="Each creature affected") + ".")
        elif effect.get("type") == "extra_targets":
            lines.append(f"Repeat the technique on {effect['count']} more {'ally' if effect.get('who') == 'ally' else 'foe'} within its range." if _again(effect, effects)
                         else _others(effect, typed) + ".")
    from .forged import _walk

    if bypass := next((effect for effect in _walk(effects) if effect.get("type") == "ignore_resistance"), None):
        lines.append("Its damage ignores Resistance and treats Immunity as Resistance." if bypass.get("immunity_as_resistance") else "Its damage ignores Resistance.")
    if missed := [row for effect in effects for row in effect.get("on_miss") or [] if row.get("type") == "if_missed_by"]:
        lines.append(f"If you miss by {missed[0]['min']} or more, " + _join(_outcomes(missed[0]["effects"], typed, who="you")) + ".")
    return lines


def _own_lines(typed: dict[str, Any]) -> list[str]:
    """What it does for you, then what it costs you."""
    rows = [effect for effect in typed.get("effects") or [] if isinstance(effect, dict)]
    ward = bool(rows) and rows[0].get("type") == "temp_hp"  # a Ward has already told what it does for the one it protects
    mine = [effect for effect in rows if effect.get("applies_to") == "self" and effect.get("type") != "move_to_aim" or effect.get("type") == "damage_modifier" and not ward]
    price = [effect for effect in mine if effect.get("type") in ("damage", "exhaustion")]
    gains, costs = (_outcomes(rows, typed, who="you") for rows in ([effect for effect in mine if effect not in price], price))
    return [*([_join(gains)[:1].upper() + _join(gains)[1:] + "."] if gains else []), *(["It also costs you: " + _join(costs) + "."] if costs else [])]


def _reach_line(row: dict[str, Any], typed: dict[str, Any]) -> str:
    """The technique's OWN reach. A cone or line states its length as its area, and a form that
    centres on you has no range to place, so neither prints a range it would contradict."""
    area = typed.get("area") or {}
    feet = row.get("range_ft")
    if not feet or area.get("centered_on_self"):
        return ""
    if str(area.get("shape") or "").lower() in ("cone", "line") and int(feet) == int(area.get("size_ft") or -1):
        return ""
    return f"Range: {int(feet)} feet."


def _duration_line(row: dict[str, Any], typed: dict[str, Any]) -> str:
    """The technique's OWN duration and Concentration (a Zone's minute, a Drawback's
    Concentration, a Persistent Zone's longer span), never the source talent's."""
    duration = typed.get("duration") or {}
    kind = str(duration.get("kind") or "instant").lower()
    amount = duration.get("amount")
    concentration = bool(duration.get("concentration") or row.get("concentration"))
    if kind in ("instant", "", "round") and not concentration:
        return ""
    if kind in ("instant", "", "round"):
        text = "It resolves immediately."
    elif kind in ("rounds",):
        text = f"Duration: {int(amount or 1)} round{'s' if int(amount or 1) != 1 else ''}."
    elif kind in ("minutes",):
        text = f"Duration: {int(amount or 1)} minute{'s' if int(amount or 1) != 1 else ''}."
    else:
        stated = str(duration.get("text") or "").strip().rstrip(".")
        deadline = stated or (f"{amount} {_words(kind).removesuffix('s' * (amount == 1))}" if amount is not None
                              else _when({"duration": duration}))
        text = f"Duration: {deadline}." if deadline else ""
    if concentration:
        text += " You must concentrate on it for as long as it lasts; it ends if you stop concentrating."
    return text


def _join(rows: list[str]) -> str:
    """Read a list of clauses as one sentence without repeating the subject."""
    if not rows:
        return ""
    if len(rows) == 1:
        return rows[0]
    head, *middle, last = rows[0], *(_lower_first(row) for row in rows[1:])
    return ", ".join([head, *middle]) + f"{',' * bool(middle)} and {last}"


def _lower_first(sentence: str) -> str:
    if sentence.startswith("Printed "):
        return sentence  # Keep quoted component clauses visibly separate and verbatim.
    return sentence[:1].lower() + sentence[1:] if sentence else sentence


def _cost_line(row: dict[str, Any]) -> str:
    from .resource_labels import resource_name

    parts = []
    for entry in row.get("costs") or []:
        try:
            resource, amount = entry[0], entry[1]
        except (TypeError, IndexError):
            continue
        amount = int(amount or 0)
        if amount:
            parts.append(f"{amount} {resource_name(str(resource), amount)}")
    return f"Cost: {', '.join(parts)}." if parts else "Cost: none."


def forged_lines(row: dict[str, Any], typed: dict[str, Any]) -> list[str]:
    """What a forged technique does, one sentence or two a line: the trigger, the way it is delivered, how long it holds, its price."""
    lines = [f"When {_lower_first(typed['trigger'])}, you may use it as your reaction."] if typed.get("trigger") else []
    from .forged import _LASTS, _walk

    lines += _delivery(row, typed)
    held = [effect for effect in _walk(typed.get("effects")) if effect.get("type") == "zone" or effect.get("type") in _LASTS and not (effect.get("duration") or effect.get("expires_on"))]
    if (held or (typed.get("duration") or {}).get("concentration")) and (duration := _duration_line(row, typed)):
        lines.append(duration)
    if any(row.get("type") == "zone" and row.get("inside") for row in typed["effects"]):
        from .forged import rules
        lines.append(rules()["augments"]["domain_effect"]["line"])
    return lines + _own_lines(typed) + typed.get("requirements", [])


def forged_told(technique: dict[str, Any], mechanic: dict[str, Any], numbers: dict[str, Any]) -> list[str]:
    """What a forged technique does for the character with these numbers, in the words of its fight button."""
    from .forged import reached

    typed = {**mechanic, "effects": reached(mechanic["effects"], numbers["cl"]), "numbers": numbers, "area": mechanic.get("area") or {}, "duration": mechanic.get("duration") or {},
             "trigger": (technique.get("table_choices") or {}).get("trigger") if technique["action_type"] == "reaction" else ""}
    return forged_lines({"range_ft": (mechanic.get("range") or {}).get("feet"), "economy": technique["action_type"]}, typed)


def _others(effect: dict[str, Any], typed: dict[str, Any]) -> str:
    """What an art gives to more creatures than the one it is used on."""
    count = {"any": "", "pb": (typed.get("numbers") or {}).get("pb")}.get(str(effect["count"]), effect["count"])
    gains = _outcomes(effect["effects"], typed, who="it" if count == 1 else "each")
    near = f" within {effect['range_ft']} feet" if effect.get("range_ft") else " in reach"
    reached = {"ally": "ally", "hostile": "foe"}.get(effect.get("who"), "creature")
    whom = f"One more {reached}" if count == 1 else f"{f'Up to {count}' if count else 'All'} {reached[:-1] + 'ies' if reached == 'ally' else reached + 's'}"
    return f"{whom}{near}: {_join(gains)}" if gains else ""


def _again(row: dict[str, Any], effects: list[dict[str, Any]]) -> bool:
    """Whether this row is the Augment that does all of the technique once more."""
    return row.get("type") == "extra_targets" and bool(row.get("exclude_first")) and all(each in effects for each in row["effects"])


def forged_untold(mechanic: dict[str, Any], numbers: dict[str, Any], trigger: str = "") -> bool:
    """Whether a forged technique carries a piece that has no words of its own: one that only its art's own moment, marks or menu can play."""
    from .forged import _walk

    typed = {**mechanic, "numbers": numbers, "area": mechanic.get("area") or {}, "duration": mechanic.get("duration") or {}, "trigger": trigger}
    first, *more = [each for row in mechanic["effects"] if not _again(row, mechanic["effects"]) for each in (row["effects"] if row.get("type") == "extra_targets" else [row])] or [{}]
    return any(row.get("type") == "attack" for row in _walk(more)) or any(
        row.get("type") not in _CARRIERS and not _outcome(row, typed) or not trigger and "trigger" in str(row.get("formula")) for row in _walk([first, *more]))


def told(row: dict[str, Any], trigger: str) -> bool:
    """Whether a technique with this trigger has words for what the row does."""
    if row.get("type") in ("save", "extra_targets"):
        return any(row.get(key) for key in ("on_fail", "on_success", "effects"))
    typed = {"forged_from": True, "numbers": {"cl": 1, "pb": 2}, "area": {}, "duration": {}, "trigger": trigger}
    return row.get("type") in _CARRIERS or bool(_outcome(row, typed))


#: Rows that deliver others, or have a line of their own in ``_delivery``.
_CARRIERS = {"attack", "save", "zone", "move_to_aim", "half_damage", "ignore_resistance", "if_missed_by"}


def made_from(technique: dict[str, Any]) -> str:
    """The arts a forged technique is made of."""
    return f"Made from {' and '.join(row['talent_name'] for row in (technique['primary_aspect_effect'], *(technique.get('secondary_aspect_effects') or [])))}."


def technique_text(row: dict[str, Any]) -> str:
    """What the button of a forged technique says: what is seen, what it takes, what it does."""
    typed = (row.get("parameters") or {}).get("typed") or {}
    action = _ECONOMY.get(str(row.get("economy") or "").upper(), "")
    price = {**row, "costs": [cost for cost in row["costs"] if not str(cost[0]).startswith("resource:uses.")]}
    does = sorted([*forged_lines(row, typed), typed["made_from"]], key=lambda line: line.startswith("Duration:"))  # a field of the card ends its text
    lines = [action and f"Action type: {action}.", _cost_line(price), typed.get("use_limit") and f"Limit: {typed['use_limit']}.", _reach_line(row, typed), typed.get("picture"), *does]
    return "\n".join(filter(None, lines))


def forged_ability_text(row: dict[str, Any]) -> str | None:
    """The forged ability's own rule. Inert for every non-forged button."""
    typed = (row.get("parameters") or {}).get("typed") or {}
    if not typed.get("forged_from"):
        return None
    return technique_text(row) or None


def _walk(effects: list[Any]):
    for effect in effects or []:
        if isinstance(effect, dict):
            yield effect
            for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                yield from _walk(effect.get(branch) or [])


def _rider_words(effect: dict[str, Any]) -> str:
    """Name what one rider gives a creature, in words a player who knows only basic D&D can read.

    The subject ("the target gains ...") is left to the caller. Returns "" for an effect with no
    printed evidence, so an unfamiliar rider is left out of the help rather than described with
    invented rules.
    """
    kind = str(effect.get("type") or "")
    evidence = str(effect.get("evidence") or "").strip()
    if evidence:
        return evidence
    if kind == "mark":
        name = str(effect.get("mark") or "Mark")
        until = " that lasts until something removes it" if (effect.get("duration") or {}).get("kind") == "until_removed" else ""
        return f"1 {name}{until}"
    if kind in ("disadvantage", "advantage"):
        word = "Disadvantage" if kind == "disadvantage" else "Advantage"
        on = str(effect.get("on") or "").replace("_", " ")
        return f"{word} on its next {on}" if on else word
    if kind == "condition" and effect.get("condition"):
        return str(effect["condition"]).replace("_", " ")
    return ""


def _list_words(words: list[str]) -> str:
    """Join rider phrases into one clause, dropping the full stops printed evidence already carries."""
    words = [" ".join(str(word or "").split()).rstrip(" .") for word in words]
    words = [word for word in words if word]
    if not words:
        return ""
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _sentence(text: str) -> str:
    """One clean sentence from printed evidence, which already carries its own full stop."""
    text = " ".join(str(text or "").split()).rstrip(" .")
    return f"{text}." if text else ""


def _kept_damage(typed: dict[str, Any], cl: int) -> str:
    """The damage this button still deals, preferring the owner's own printed sentence for it."""
    from .tabletop import damage_text

    evidence = next((str(effect["evidence"]) for effect in _walk(typed.get("effects") or [])
                     if effect.get("type") == "damage" and effect.get("evidence")), "")
    return evidence or damage_text(typed, cl)


def _identity(effect: dict[str, Any]) -> str:
    """A stable content key for one compiled effect.

    ``typed["replacement"]`` names the same effect twice: once among everything the replacement
    removed, and again among the subset a *failed save* used to grant. They are matched by
    content rather than by object identity, because a button reads them back from serialized
    data. The split is what keeps a ``replace_healing`` trade -- which removes ordinary healing
    that no failed save ever provided -- from being described as a lost failed-save benefit.
    """
    return json.dumps(effect, sort_keys=True, default=str)


def _cost_words(row: dict[str, Any]) -> str:
    """What pressing this button costs, in words rather than resource ids.

    The amounts are read with ``decision_text.costs_text``, the public formatter every other
    decision prompt and button in the app already uses. It reads both shapes a compiled cost row
    arrives in -- the ``(resource id, amount)`` pair this button receives from
    ``ActionDefinition.model_dump(mode="json")``, and the typed dictionary -- so a paid ability's
    real price is printed instead of a zero from reading a pair as if it were an object.
    """
    from .decision_text import costs_text

    timing = {"ACTION": "one Action", "BONUS_ACTION": "one Bonus Action"}.get(str(row.get("economy") or ""), "")
    parts = [part for part in (timing, costs_text(row.get("costs"))) if part]
    return " and ".join(parts) if parts else "nothing"


def _reviewed_replacement(typed: dict[str, Any]) -> dict[str, Any] | None:
    """The reviewed ``replace_*`` rule of a native replacement variant, or None.

    A native variant names its modifier in ``typed``; the modifier's reviewed mode says whether it
    replaces part of its base ability.
    """
    modifier = typed.get("modifier") or {}
    if not (typed.get("variant_of") and modifier.get("id")):
        return None
    from .typed_numbers import authority_mechanics
    reviewed = (authority_mechanics().get(str(modifier["id"])) or {}).get("modifier") or {}
    return reviewed if str(reviewed.get("when") or "").startswith("replace_") else None


def is_replacement_choice(row: dict[str, Any]) -> bool:
    """Whether this button is an optional replacement whose base card must not stand in for it.

    Decided from typed data only: a compiled replacement summary, or a native variant whose reviewed
    modifier replaces part of its base. Ordinary modifiers and every other kind of button are not.
    """
    typed = (row.get("parameters") or {}).get("typed") or {}
    return isinstance(typed.get("replacement"), dict) or _reviewed_replacement(typed) is not None


def replacement_choice_help(row: dict[str, Any]) -> str | None:
    """Explain an optional replacement button: what it replaces, keeps, gives up, and costs."""
    from .status_text import printed_excerpt
    from .tabletop import saving_throw_text

    typed = (row.get("parameters") or {}).get("typed") or {}
    summary = typed.get("replacement")
    if not isinstance(summary, dict):
        # Native variants retain the modifier's reviewed printed rule instead
        # of the generic executor's replacement summary. Describe that choice,
        # never the unmodified base action's save as though it still applied.
        if _reviewed_replacement(typed) is None:
            return None
        modifier = typed.get("modifier") or {}
        printed = printed_excerpt(str(modifier["id"]), str(modifier.get("name") or ""))
        return f"{printed}\n\nCost: {_cost_words(row)}." if printed else None
    numbers = typed.get("numbers") or {}
    removed = [effect for effect in summary.get("removed") or [] if isinstance(effect, dict)]
    reliable = [effect for effect in summary.get("reliable") or [] if isinstance(effect, dict)]
    added = [effect for effect in summary.get("added") or [] if isinstance(effect, dict)]
    base_name = str(summary.get("base_name") or "").strip() or "this ability"
    lines: list[str] = []

    saves = [effect for effect in removed if effect.get("type") == "save"]
    if saves:
        replaced = _list_words([f"its {saving_throw_text(effect, numbers) or 'saving throw'} removed" for effect in saves])
        lines.append(f"This is {base_name} with {replaced}. The target is never asked to make that save.")
    else:
        lines.append(f"This is {base_name} with part of what it normally does replaced.")

    kept = _kept_damage(typed, int(numbers.get("cl") or 1))
    if kept:
        lines.append(f"You still make the same attack, and on a hit {_sentence(kept)}")

    guaranteed = _list_words([_rider_words(effect) for effect in reliable])
    if guaranteed:
        lines.append(f"Instead of that, a hit always gives the target {_sentence(guaranteed)} "
                     "It happens on a hit, with no save to fail.")

    # What this choice does that the base never did. A ``replace_healing`` variant lives here:
    # it replaces ordinary healing, and without this line the button would only say what is gone.
    instead = _list_words([_rider_words(effect) for effect in added])
    if instead:
        # Printed evidence is a whole sentence, so it already starts with a capital. A phrase
        # ("the target regains ...") reads best after "Instead, "; a sentence reads best after a
        # colon. Both say the same thing, so the lead-in follows the evidence it introduces.
        lead_in = "Instead, " if instead[:1].islower() else "What this choice does instead: "
        lines.append(f"{lead_in}{_sentence(instead)}")

    # What is given up, split by what a failed save actually granted. Only that subset may be
    # described as a lost failed-save benefit; the rest is ordinary effect the choice replaces.
    # A record saved before this change carries no ``save_gated`` key at all, and the engine
    # loads its catalog straight out of the saved bundle -- so those fights keep the wording
    # they were saved with rather than being silently re-worded.
    gated = summary.get("save_gated")
    legacy = gated is None
    gated_keys = {_identity(effect) for effect in gated or [] if isinstance(effect, dict)}
    gave_up = [effect for effect in removed if effect.get("type") != "save"]
    lost_to_save = _list_words([_rider_words(effect) for effect in gave_up
                                if legacy or _identity(effect) in gated_keys])
    lost_otherwise = _list_words([_rider_words(effect) for effect in gave_up
                                  if not legacy and _identity(effect) not in gated_keys])
    if lost_to_save:
        lines.append(f"The target loses what a failed save would have given it: {lost_to_save}.")
    if lost_otherwise:
        lines.append(f"You give up the effect it normally has: {lost_otherwise}.")

    lines.append(f"Cost: {_cost_words(row)}.")

    modifier = typed.get("modifier") or {}
    printed = printed_excerpt(str(modifier.get("id") or ""), str(modifier.get("name") or "")) if modifier.get("id") else ""
    if printed:
        lines.append(printed)
    return "\n\n".join(lines)


SUMMON_ENTITY = ".summon."
PRINTS_COST = re.compile(r"\bCost:\s*\S")


@functools.lru_cache(maxsize=1)
def _printed_text(record: str) -> str:
    from .status_text import plain, printed_rules

    return plain(printed_rules().get(record, ""))


@functools.lru_cache(maxsize=1)
def _owner_data() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """The owner's own rows for the two things a summon button can be about.

    ``callers``: creature group -> the ability that calls that group out, its printed name and whether
    it arrives with its summoner or is called mid-fight.  ``commanders``: command group -> the
    Bonus Action that commands a group already out.  Both come from ``combat/rules/summons.json``
    rather than from names written here, so a new summon joins this rule by adding owner data only.
    """
    from .summons import rules

    table = rules()
    creatures = table.get("creatures") or {}
    callers: dict[str, dict[str, str]] = {}
    commanders: dict[str, dict[str, str]] = {}
    for source_id, source in (table.get("sources") or {}).items():
        if source_id in ("tamer", "rider"):
            continue  # a Tamer's trained beast and a Rider Package mount are not printed-cost summons
        ability = str(source.get("ability") or source_id)
        if not PRINTS_COST.search(_printed_text(ability)):
            continue  # an ability that prints no cost has no cost for a creature's action to inherit
        # A "group" reuses a creature's statistics under its own name (combat/summons.py, the Legion's formations).
        creature = creatures.get(str(source.get("creature") or "")) or {}
        name = str(source.get("name") or creature.get("name") or "").strip()
        if name:
            callers.setdefault(str(source.get("group") or source.get("creature") or ""), {
                "source": ability, "creature": name, "arrives": str(source.get("arrives") or "start")})
        group = str(source.get("command_group") or source.get("family") or source.get("group")
                    or source.get("creature") or "")
        if group and str(source.get("command") or "bonus_action") == "bonus_action":
            commanders.setdefault(group, {
                "name": str(source.get("command_group_name") or source.get("family_name") or name).strip(),
                "range": str(source.get("command_range_ft") or "")})
    return {group: row for group, row in callers.items() if group}, commanders


def _caller_for(row: dict[str, Any]) -> dict[str, str] | None:
    """The ability that called the creature behind this button out, or None when there is none."""
    _, marker, tail = str(row.get("owner_id") or "").partition(SUMMON_ENTITY)
    if not marker:
        return None  # an ordinary fighter's button, or a button their summoner owns
    caller = _owner_data()[0].get(tail.rsplit(".", 1)[0])
    if caller is None or caller["source"] != str((row.get("parameters") or {}).get("typed", {}).get("source") or ""):
        return None
    return caller


def _condition_words(condition_id: str) -> str:
    """A condition's player-facing name ("condition:typed.prone" -> "Prone")."""
    return str(condition_id or "").rsplit(".", 1)[-1].replace("_", " ").strip().title() or "it"


def _rider_text(on_hit: list[dict[str, Any]]) -> str:
    """What a hit adds beyond its damage, read off the row's own on-hit effects.

    A save for a condition is part of what the attack does, so the help says so rather
    than leaving the player to discover it on the table.
    """
    out: list[str] = []
    for effect in on_hit:
        if not isinstance(effect, dict):
            continue
        kind = str(effect.get("type") or "")
        if kind == "save":
            ability = str(effect.get("ability") or "").title() or "a saving throw"
            names = [_condition_words(str((row or {}).get("condition") or ""))
                     for row in effect.get("on_fail") or [] if isinstance(row, dict) and row.get("type") == "condition"]
            if names:
                out.append(f"The target then makes {ability} saving throw; on a failure it is {names[0]}.")
    return (" " + " ".join(out)) if out else ""


def _damage_choices(typed: dict[str, Any]) -> str:
    """A stat block that offers a choice of damage types ("Slashing or Force") is worth saying."""
    kinds = [str(kind).lower() for kind in ((typed.get("weapon") or {}).get("damage_types") or []) if kind]
    if len(kinds) < 2:
        return ""
    listed = type_choice(kinds)
    return f" It may deal any one of {listed} damage; whichever of them lands hardest is what it deals."


def _own_action_text(row: dict[str, Any]) -> str:
    """What the creature's own action does, read from the numbers the engine resolves."""
    from .tabletop import damage_text

    typed = (row.get("parameters") or {}).get("typed") or {}
    numbers = typed.get("numbers") or {}
    attack = next((effect for effect in typed.get("effects") or [] if effect.get("type") == "attack"), None)
    if attack is None or not numbers.get("attack_bonus"):
        return "It takes this action from its own stat block."
    reach = row.get("range_ft") or row.get("reach_ft")
    distance = f", reach {reach} feet" if reach else ""
    count = int(attack.get("count") or 1)
    times = f" {count} times" if count > 1 else ""
    damage = damage_text(typed, int(numbers.get("cl") or 1))
    return (f"It attacks{times}{distance}: roll 1d20{int(numbers['attack_bonus']):+d} against the target's "
            f"Armor Class. On a hit, deal {damage or 'the damage on its stat block'}.{_damage_choices(typed)}"
            f"{_rider_text(attack.get('on_hit') or [])}")


def summon_action_cost(row: dict[str, Any]) -> str | None:
    """Correct a summon button that shows a cost its action never charges; otherwise stay silent."""
    if row.get("costs") or (row.get("parameters") or {}).get("requires_resource"):
        return None  # the action already charges what it shows
    effects = ((row.get("parameters") or {}).get("typed") or {}).get("effects") or []
    if any(isinstance(effect, dict) and effect.get("type") == "command_summons" for effect in effects):
        # summon_command owns the order's economy, per-creature range and Dodge
        # explanation, including its explicit zero resource cost. Do not shadow
        # that reading with a second implementation or a group-wide range.
        return None
    caller = _caller_for(row)
    if caller is None:
        return None  # not a summon this rule knows: another character's button, left alone
    name = str(row.get("display_name") or "This action")
    paid = ("was already paid before the fight."
            if caller["arrives"] == "start"
            else "is paid once, by the creature that summoned it, at the moment the ability calls it out.")
    return (f"{caller['creature']} takes its own action, {name}. {_own_action_text(row)} "
            f"This costs no cultivation points: it is the creature's own action from its stat block, "
            f"not a new use of the ability that calls it out. That ability's printed cost {paid}")


COST_WORD = {"BONUS_ACTION": "Bonus action", "ACTION": "Action",
             "REACTION": "Reaction", "NONE": "Free"}
COST_CLAUSE = {"BONUS_ACTION": "It uses your Bonus action, costs no Qi, Stamina or other resource, and lasts only for this round.",
               "ACTION": "It uses your Action and lasts only for this round.",
               "REACTION": "It uses your Reaction and lasts only for this round.",
               "NONE": "It needs no action, costs no resource, and lasts only for this round."}


def _group_words(row: dict[str, Any]) -> str:
    """The creatures this command reaches, named the way the button names them.

    combat/summons.py builds the label as "Command " + the group's own printed name
    ("Command Death servants", "Command Bonded Spirit"), so the name is read from the
    label rather than from the internal group key, which a player must never see.
    """
    label = " ".join(str(row.get("display_name") or "").split())
    if label[:8].lower() == "command ":
        return label[8:].strip() or "summoned creatures"
    return "summoned creatures"


def command_help(row: dict[str, Any]) -> str | None:
    """Describe what a command button does, instead of the talent that summoned its group."""
    effects = ((row.get("parameters") or {}).get("typed") or {}).get("effects") or []
    if not any(isinstance(effect, dict) and effect.get("type") == "command_summons" for effect in effects):
        return None
    economy = str(row.get("economy") or "")
    group = _group_words(row)
    # EconomyKind has exactly these four members, so the fallbacks are only a guard
    # against a malformed row: an unlabelled one is described without claiming a cost.
    prefix = f"{COST_WORD[economy]}: " if economy in COST_WORD else ""
    clause = COST_CLAUSE.get(economy, "It lasts only for this round.")
    # "in range of the order" is the recipient rule itself (each creature has its own
    # command range), and the Dodge clause covers a creature the order never reached,
    # so the hover cannot promise an action the command will not buy.
    return (f"{prefix}Give an order to your {group}. "
            "Each one in range of the order takes a single action from its own stat block on its turn this round; "
            f"any that is out of range, or that you do not order, takes the Dodge action instead. {clause}")


# --- Escape options ---
"""Shared acceptance policy for effects explicitly delivered by a Help action.

Default-inert; ordinary buffs are not Help. Producers check this before offering
or delivering assistance, including an ability's specialized Help variant.
Consumers: spirit_bonds, beastmastery_riders and escape_options.
"""


def allowed(engine, helper, recipient):
    """Whether the represented helper may grant Help to this recipient."""
    return True


"""Ways out that an effect gives the creature it holds (shared system).

Printed holds often give the held creature (or a creature next to it) its own Action to end them: "A Restrained creature can use
its Action to repeat the saving throw" (Frozen Meridian Bind), "A creature may use an Action to make a Strength (Athletics)
check against your Cultivation Save DC, ending the Restrained condition on itself or one adjacent creature" (Heaven-Crushing
Shield Descent), "A restrained target may also use its Action to make a Strength or Charisma check" (Constellation Prison),
"until it successfully Studies the illusion. A creature Grappled this way may make a free Study check at the end of each of
its turns" (Substantial Phantasm; Studying an Illusion: an Intelligence (Investigation) check against your Cultivation Save DC).
The table could not give an action to a creature that does not own the ability; the ``additional_actions`` hook now can, so
this module turns such a line into data:

  {"type": "escape_option", "guards": ["restrained"],      put right after the hold's condition rows (same save branch); the
                                                            newest instance of each named condition from this user and ability
                                                            ("mark:Ink Mark": the user's mark, whichever ability placed it)
   "kind": "check" | "save" | "certain",                   an ability check, a repeat of the saving throw, or no roll at all
   "abilities": ["STR", "CHA"], "skill": "Athletics",       the player chooses; AI prefers the better success chance
   "skills": {"STR": "Athletics", "DEX": "Acrobatics"},     a skill per ability ("a Strength (Athletics) or Dexterity
                                                            (Acrobatics) check": the Way of Chains's Escape Attempts; C15)
   "help": true,                                            a creature next to the held one may use its own Action instead
   "cultivation": true,                                     a Cultivation Check in place of the ability check ("or": whichever is better)
   "price": [effects],                                     what each try costs the held creature first ("advantage": true, the roll it buys)
   "keeps_hold": true,                                     success only gives "on_success"; the hold goes on
   "on_success": [effects],                                 what getting free gives the held creature besides
   "frees_another_by": 5,                                   beating the DC by this much frees one more creature held this way
   "on_fail": [effects],                                    what each failed try does to the held creature
   "damages": "5*pb",                                      a success only deals this Force damage (the roller's own numbers)
                                                            to the object that keeps the hold ("bound_object")
   "end_of_turn": true,                                     also a free attempt at the end of each of the held creature's turns
   "name": "Constellation Prison"}                          how the button and the log name the hold

The DC is the user's Cultivation Save DC (its compiled save_dc). The record is a small condition on the held creature
(``condition:typed.escape_option``: strings and integers only), so a saved fight keeps it. Buttons:
  "Break free"                       Action, the held creature; asks which hold when it has several
  "Help a creature next to you break free"   Action, aimed at an adjacent ally whose hold allows help (the table aims
                                     helping actions at allies; "a creature" in the print is normally the held one's ally)
Success ends exactly the guarded condition instances (and the record); failure spends the Action. The record goes by itself
when the hold ends some other way. The roll is the shared ability-check path (ability modifier, check bonuses, check modes,
check floors), with the training in the skill where the hold prints one. Nothing is offered to a creature
that holds no record, and no ability without an ``escape_option`` row is affected.

Impaling Garden's older single-ability escape ("Escape source restraint", data inside its
Restrained) is left as it is so its saved fights replay unchanged; it could move onto this record later.
"""


from typing import Any

from .history_feed import note

OPTION = "condition:typed.escape_option"
SELF_ACTION = "system:combat.escape_option.self"
BONUS_ACTION = "system:combat.escape_option.bonus"  # a hold whose text says a Bonus Action ("bonus": true)
HELP_ACTION = "system:combat.escape_option.help"
SOURCE = "system:escape_option"
ASSIST = "condition:typed.escape_assistance"
_ABILITY = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution", "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}


def _condition_id(name: str) -> str:
    name = str(name).strip()
    return name if name.startswith("condition:") else f"condition:typed.{name.lower()}"


def options(actor: Any) -> list[tuple[str, Any]]:
    """The escape records a creature holds now, oldest first."""
    rows = [(key, c) for key, c in actor.conditions.items() if c.condition_id == OPTION and (c.data or {}).get("guards")]
    return sorted(rows, key=lambda pair: (int(pair[1].applied_sequence or 0), pair[0]))


def live(actor: Any, record: Any) -> bool:
    return any(iid in actor.conditions for iid in (record.data or {}).get("guards") or [])


def _skill(data: dict[str, Any], ability: str) -> str:
    """The skill a check with ``ability`` uses for this hold: its own per-ability skill, else the one skill."""
    return str((data.get("skills") or {}).get(ability) or data.get("skill") or "")


def _describe(data: dict[str, Any], action_cost: str = "Action", include_extras: bool = True) -> str:
    if data.get("skills") and data.get("kind") != "save":
        named = " or ".join(f"{_ABILITY.get(a, a)}" + (f" ({_skill(data, a)})" if _skill(data, a) else "") for a in data.get("abilities") or [])
        how = f"make a {named} check against DC {data['dc']}"
    else:
        abilities = " or ".join(_ABILITY.get(a, a) for a in data.get("abilities") or [])
        skill = f" ({data['skill']})" if data.get("skill") else ""
        how = (f"repeat the {abilities} saving throw (DC {data['dc']})" if data.get("kind") == "save"
               else f"make a {abilities}{skill} check against DC {data['dc']}")
    article = "an" if action_cost[:1].lower() in "aeiou" else "a"
    text = f"{data.get('name') or 'This hold'}: use {article} {action_cost} " + ("and it ends." if data.get("kind") == "certain" else f"to {how}; success ends it.")
    if include_extras and data.get("help"):
        text += (" An adjacent ally may use Help (an Action) to give your next escape check Advantage."
                 if data.get("help_mode") == "advantage" else
                 " A creature next to you can try it for you with its own Action.")
    if include_extras and data.get("end_of_turn"):
        text += " You may also choose a free try at the end of each of your turns."
    return text


def escape_option(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import mark_condition_id

    names = [str(name) for name in row.get("guards") or []]
    if not names:
        return
    subjects = [ctx.target] if ctx.target is not None else list(ctx.targets or [])
    for subject in subjects:
        if subject is None or not subject.active:
            continue
        guards = []
        for name in names:
            wanted = mark_condition_id(name[5:], ctx.actor.entity_id) if name.startswith("mark:") else _condition_id(name)
            found = [(int(c.applied_sequence or 0), iid) for iid, c in subject.conditions.items()
                     if c.condition_id == wanted and c.source_actor_id == ctx.actor.entity_id
                     and (name.startswith("mark:") or c.source_definition_id == ctx.source)]  # a mark is the same whichever art laid it
            if found:
                guards.append(max(found)[1])
        if not guards:
            continue  # it saved, or an immunity kept the hold off
        data = {"guards": sorted(guards), "kind": row["kind"] if row.get("kind") in ("save", "certain") else "check",
                "abilities": [str(a).upper() for a in row.get("abilities") or ["STR"]], "skill": str(row.get("skill") or ""),
                **({"skills": {str(a).upper(): str(k) for a, k in row["skills"].items()}} if row.get("skills") else {}),
                "dc": int(ctx.numbers.get("save_dc") or 10), "name": str(row.get("name") or ctx.action.display_name),
                "help": 1 if row.get("help") else 0, "end_of_turn": 1 if row.get("end_of_turn") else 0,
                **({"bonus": 1} if row.get("bonus") else {})}
        if row.get("help_mode") == "advantage":
            data["help_mode"] = "advantage"
        if row.get("cultivation"):
            data["cultivation"] = "or" if row["cultivation"] == "or" else 1
        for name in ("price", "keeps_hold", "advantage", "check_mode"):
            if row.get(name):
                data[name] = row[name]
        if row.get("on_success"):
            data["on_success"] = row["on_success"]
        if row.get("frees_another_by"):
            data["frees_another_by"] = int(row["frees_another_by"])
        if row.get("on_fail"):
            data["on_fail"] = row["on_fail"]
        if row.get("damages"):
            data["damages"] = row["damages"]
        data["label"] = _describe(data, "Bonus Action" if row.get("bonus") else "Action")
        ctx.engine._apply_condition(subject, OPTION, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED", data=data)


def _install(engine: Any) -> None:
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    common = {"economy": EconomyKind.ACTION, "resolution_kind": "TYPED", "owner_id": "*"}
    for key, words, economy in ((SELF_ACTION, "Action", EconomyKind.ACTION), (BONUS_ACTION, "Bonus Action", EconomyKind.BONUS_ACTION)):
        engine.action_catalog[key] = ActionDefinition(
            source_definition_id=key, display_name="Break free", target_kind="SELF", **{**common, "economy": economy},
            parameters={"typed": {"effects": [{"type": "escape_option_attempt"}], "numbers": {}, "duration": {"kind": "instant"}},
                        "expected_damage": 0, "escape_option": "self",
                        "description": f"Use your {words} to try to end a hold on you, as the hold's own text allows (a check or a repeated save)."})
    engine.action_catalog[HELP_ACTION] = ActionDefinition(
        source_definition_id=HELP_ACTION, display_name="Help a creature next to you break free", target_kind="ALLY_OR_SELF", range_ft=5,
        **common, parameters={"typed": {"effects": [{"type": "escape_option_attempt"}], "numbers": {}, "duration": {"kind": "instant"}},
                              "expected_damage": 0, "escape_option": "help",
                              "description": "Use your Action to try to free an ally next to you from a hold whose text lets another creature help."})


def _helpable(engine: Any, helper: Any, held: Any) -> bool:
    return allowed(engine, helper, held) and held is not helper and held.active and any((c.data or {}).get("help") and live(held, c) for _k, c in options(held)) \
        and engine._distance_actor_to_actor(helper, held) <= 5


def _quick(actor: Any) -> bool:
    """A condition rule ``quick_escape``: it tries to break free of any hold as a Bonus Action too."""
    from .typed_executor import condition_rules

    return any(rule.get("quick_escape") for rule in condition_rules(actor))


def tries(actor: Any, action: Any) -> list[tuple[str, Any]]:
    """The holds on this creature that its own Break free button can go against."""
    bonus = action.economy == "BONUS_ACTION"
    return [(key, c) for key, c in options(actor) if live(actor, c) and (bool(c.data.get("bonus")) == bonus or bonus and _quick(actor))]


def _offered(engine: Any, actor: Any) -> list[str]:
    if SELF_ACTION not in engine.action_catalog:
        return []
    out = [key for key in (SELF_ACTION, BONUS_ACTION) if tries(actor, engine.action_catalog[key])]
    if any(_helpable(engine, actor, other) for other in engine.state.actors.values() if other is not actor):
        out.append(HELP_ACTION)
    return out


def _allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    kind = (getattr(action, "parameters", None) or {}).get("escape_option")
    if kind == "self":
        return bool(tries(actor, action))
    if kind == "help":
        targets = [engine.state.actors.get(t) for t in getattr(candidate, "target_ids", None) or ()]
        return bool(targets) and all(t is not None and _helpable(engine, actor, t) for t in targets)
    return None


def _button(action: dict[str, Any]) -> str | None:
    parameters = (action or {}).get("parameters") or {}
    return parameters.get("description") if parameters.get("escape_option") else None


def _grips(held: Any, data: dict[str, Any]) -> tuple[list[Any], tuple[str, ...]]:
    """The live holds a record ends, and what they count as. Only the selected hold supplies hazard scope, including
    custom conditions that carry the complete base Grappled/Restrained rule."""
    from .typed_executor import rules

    grips = [held.conditions[iid] for iid in data.get("guards") or [] if iid in held.conditions]
    hazards = {c.condition_id.removeprefix("condition:typed.") for c in grips}
    for grip in grips:
        rule = (grip.data or {}).get("rule") or {}
        for name in ("grappled", "restrained"):
            base = rules()["conditions"][name]
            if all(rule.get(k) == v for k, v in base.items()):
                hazards.add(name)
    return grips, tuple(sorted(hazards))


def _abilities(data: dict[str, Any]) -> list[str]:
    return [a for a in data.get("abilities") or ["STR"] if a in _ABILITY] or ["STR"]


def _bonus(engine: Any, roller: Any, data: dict[str, Any], ability: str) -> int:
    from .ability_checks import ability_modifier, ordinary_check_bonus
    from .source_expressions import numbers_of

    bonus = ability_modifier(roller, ability)
    if skill := _skill(data, ability):  # training in the printed skill counts
        bonus = ordinary_check_bonus(engine, roller, ability, skill, numbers={"ability_mods": {ability: bonus}})
    if data.get("cultivation"):
        own = numbers_of(engine, roller)
        cultivated = int(own["pb"]) + int(own["key_mod"])
        bonus = max(bonus, cultivated) if data["cultivation"] == "or" else cultivated
    return bonus


def _odds(engine: Any, roller: Any, held: Any, data: dict[str, Any], ability: str) -> float:
    """How likely one try with this ability ends the hold."""
    from .ability_checks import escape_hook_modes
    from .typed_executor import check_modes

    if data.get("kind") == "certain":
        return 1
    dc = int(data.get("dc") or 10)
    if data.get("kind") == "save":
        return min(20, max(0, 21 + held.saving_throws.get(ability, 0) - dc)) / 20
    grips, hazards = _grips(held, data)
    modes = check_modes(roller, ability, _skill(data, ability) or None, engine=engine, hazards=hazards)
    modes.update(escape_hook_modes(engine, roller, grips, ability, _skill(data, ability) or None))
    chance = min(20, max(0, 21 + _bonus(engine, roller, data, ability) - dc)) / 20
    if modes == {"ADVANTAGE"}:
        return 1 - (1 - chance) ** 2
    if modes == {"DISADVANTAGE"}:
        return chance ** 2
    return chance


def _hold(engine: Any, actor: Any, record: Any) -> tuple[float, int]:
    """What the conditions that end with this way out cost their bearer, against a hold that stops it where it stands (1); the
    damage getting out deals it."""
    from .rider_value import RULE_HARM, WEAKENS, _rule_points
    from .source_expressions import numbers_of
    from .typed_amounts import average_amount
    from .typed_executor import condition_rule_instances

    guards, then = record.data["guards"], record.data.get("on_success") or ()
    wipes = any(row["type"] == "end_effect" for row in then)  # all its maker laid on it goes
    ends = {id(c): WEAKENS.get(c.condition_id.removeprefix("condition:typed."), 1) for iid, c in actor.conditions.items()
            if iid in guards or c.data.get("ends_with_instance") in guards or wipes and c.source_actor_id == record.source_actor_id}
    harm = max(*ends.values(), *(_rule_points(row)[0] for c, row in condition_rule_instances(actor) if id(c) in ends), 1)
    numbers = numbers_of(engine, engine.state.actors[record.source_actor_id])
    return min(1, harm / RULE_HARM["speed_zero"]), sum(average_amount(row, numbers) for row in then if row["type"] == "damage")


def way_out(engine: Any, actor: Any, action: Any) -> tuple[float, int]:
    """How likely its user gets out of a hold with this action, by what that hold costs it (0: that is not what it does); the
    damage it takes for it."""
    if action.parameters.get("escape_option") == "self":
        return max(((max(_odds(engine, actor, actor, c.data, ability) for ability in _abilities(c.data)) * share, pain)
                    for _k, c in tries(actor, action) for share, pain in [_hold(engine, actor, c)]), default=(0, 0))
    typed = action.parameters.get("typed") or {}
    if escape := next((e for e in typed.get("effects") or () if e.get("type") == "escape_grapple"), None):
        from .posture import HOLDS
        dcs = [int(c.data["escape_dc"]) for c in actor.conditions.values()
               if c.data.get("escape_dc") and c.condition_id.removeprefix("condition:typed.") in HOLDS]
        return (min(20, max(0, 21 + int(escape.get("bonus", typed["numbers"].get("escape_bonus"))) - max(dcs))) / 20 if dcs else 0), 0
    return 0, 0


def attempt(ctx: Any, roller: Any, held: Any, key: str, record: Any) -> bool:
    """One try: ``roller`` rolls (the held creature, or a helper for a check). Success ends the guarded holds and the record."""
    from copy import copy
    from . import zones
    from .source_expressions import numbers_of
    from .typed_executor import run_effects
    from .needle import ask, checkpoint_id
    from .condition_requirements import remove_instance
    from .ability_checks import resolve_escape_check

    data = record.data or {}
    dc = int(data.get("dc") or 10)
    abilities = _abilities(data)
    engine = ctx.engine
    grips, hazards = _grips(held, data)

    if data.get("price"):
        payer = engine.state.actors[record.source_actor_id]
        run_effects(zones.context(engine, payer, record.source_definition_id, numbers_of(engine, payer), [held]), data["price"])
    ability = abilities[0]
    if len(abilities) > 1 and data.get("kind") != "certain":
        ability = max(abilities, key=lambda one: _odds(engine, roller, held, data, one))
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "escape_ability", held.entity_id, key),
                     roller, "choice:needle.escape_ability", abilities,
                     preferred=[ability], labels={a: _ABILITY[a] for a in abilities},
                     prompt=f"{data.get('name') or 'This hold'} — {ctx.action.display_name} by {roller.display_name}: "
                            f"choose the ability for the {'saving throw' if data.get('kind') == 'save' else 'check'} "
                            f"to free {held.display_name} (DC {dc}). Success ends this hold; "
                            "no cultivation-point or Stamina cost.")
        ability = (picked or [ability])[0]
    if data.get("kind") == "certain":  # "may use an Action to wipe it clear": nothing to roll
        success = True
    elif data.get("kind") == "save":
        # Recorded save holds use the same escape-specific modifiers as direct
        # escape saves. Scope those modifiers to the live instances guarded by
        # this record; keep the record's source and DC for roll provenance.
        from .ability_checks import resolve_escape_save
        live_grips = [held.conditions[iid] for iid in data.get("guards") or []
                      if iid in held.conditions]
        success = resolve_escape_save(engine, held, ability, dc,
                                      record.source_definition_id, live_grips, **({"extra_mode": "ADVANTAGE"} if data.get("advantage") else {}))
    else:
        check_ctx = copy(ctx)
        check_ctx.actor = roller
        success = resolve_escape_check(
            check_ctx, {"bonus": _bonus(engine, roller, data, ability), "check_mode": data.get("check_mode")},
            dc, grips, hazards, target_id=held.entity_id, source_id=record.source_definition_id,
            source_actor_id=record.source_actor_id, check_ability=ability, check_skill=_skill(data, ability) or None,
            check_name=f"{data.get('name') or 'Hold'}: {_ABILITY.get(ability, ability)}"
                       + (f" ({_skill(data, ability)})" if _skill(data, ability) else ""))
    for iid, assistance in list(held.conditions.items()):
        if assistance.condition_id == ASSIST and assistance.data.get("escape_record") == key:
            remove_instance(engine, held, iid, ctx.source)
    who = held.display_name if roller is held else f"{roller.display_name} helps {held.display_name}, who"
    if success and data.get("damages"):
        from .object_interaction import KEY, formula
        from .objects import deal

        for obj in list(engine.state.objects.values()):
            if not obj.destroyed and set(data["guards"]) & set(((obj.component or {}).get(KEY) or {}).get("conditions") or ()):
                deal(engine, roller, obj, [(formula(data["damages"], numbers_of(engine, roller)), "FORCE")], ctx.source)
    if success and data.get("keeps_hold"):
        payer = engine.state.actors[record.source_actor_id]
        run_effects(zones.context(engine, payer, record.source_definition_id, numbers_of(engine, payer), [held]), data["on_success"])
    elif success and not data.get("damages"):  # a blow to what holds it ends the hold only when that breaks
        from .posture import escaped, how_for

        freed = [held.conditions[iid] for iid in data.get("guards") or [] if iid in held.conditions]
        for iid in data.get("guards") or []:
            if iid in held.conditions:
                remove_instance(engine, held, iid, ctx.source)
        if key in held.conditions:
            remove_instance(engine, held, key, ctx.source)
        note(engine, ctx.source, roller, f"{who} breaks free of {data.get('name') or 'the hold'}.", targets=[held])
        escaped(engine, held, freed, how_for(ability, held, roller), by=roller, source=ctx.source,
                way="save" if data.get("kind") == "save" else "check")
        owner = engine.state.actors[record.source_actor_id]
        for grip in freed:
            if grip.condition_id.startswith("condition:typed.mark."):
                from .typed_reactions import on_creature_event

                on_creature_event(engine, roller, "mark_removed", by=owner, condition=grip.condition_id.split(".")[2],
                                  source_id=record.source_definition_id)
        if data.get("on_success"):
            run_effects(zones.context(engine, owner, record.source_definition_id, numbers_of(engine, owner), [held], action=engine.action_catalog.get(record.source_definition_id) or ctx.action), data["on_success"])
        if data.get("frees_another_by") and _last_check(engine) >= dc + data["frees_another_by"]:
            _free_another(ctx, roller, held, record)
    elif not success:
        note(engine, ctx.source, roller, f"{who} fails to break free of {data.get('name') or 'the hold'}.", targets=[held])
        if data.get("on_fail"):
            owner = engine.state.actors[record.source_actor_id]
            run_effects(zones.context(engine, owner, record.source_definition_id, numbers_of(engine, owner), [held], action=engine.action_catalog.get(record.source_definition_id) or ctx.action), data["on_fail"])
    return success


def _last_check(engine: Any) -> int:
    return next(event.payload["actor"]["total"] for event in reversed(engine.events) if event.event_type == "CHECK_ROLLED")


def _free_another(ctx: Any, roller: Any, held: Any, record: Any) -> None:
    """The roller also ends the same hold on one other creature it can perceive."""
    from .condition_requirements import remove_instance
    from .needle import ask, checkpoint_id
    from .senses import perceives

    engine = ctx.engine
    same = {other.entity_id: (key, row) for other in engine.state.actors.values() if other is not held and perceives(engine, roller, other)
            for key, row in options(other) if live(other, row) and row.source_definition_id == record.source_definition_id
            and row.source_actor_id == record.source_actor_id}
    if not same:
        return
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "escape_another", roller.entity_id), roller, "choice:needle.escape_another", list(same),
                 labels={one: engine.state.actors[one].display_name for one in same}, preferred=list(same)[:1],
                 prompt=f"{record.data['name']}: choose one other creature to free as well.")
    for one in picked or []:
        other, (key, row) = engine.state.actors[one], same[one]
        for iid in [*(iid for iid in row.data["guards"] if iid in other.conditions), key]:
            remove_instance(engine, other, iid, ctx.source)
        note(engine, ctx.source, roller, f"{roller.display_name} frees {other.display_name} of {record.data['name']} too.", targets=[other])


def _sweep(engine: Any, actor: Any) -> None:
    from .condition_requirements import remove_instance

    for key, record in options(actor):
        if not live(actor, record):
            remove_instance(engine, actor, key, SOURCE)
    # Assistance depends on a live escape record, so prune dead records first.
    for iid, assistance in list(actor.conditions.items()):
        if assistance.condition_id == ASSIST and assistance.data.get("escape_record") not in actor.conditions:
            remove_instance(engine, actor, iid, SOURCE)


def _event(engine: Any, event_type: str, kwargs: Any) -> None:
    if event_type not in ("CONDITION_REMOVED", "TURN_STARTED", "TURN_ENDED", "CONCENTRATION_ENDED"):
        return
    for actor in list(engine.state.actors.values()):
        if any(c.condition_id in (OPTION, ASSIST) for c in actor.conditions.values()):
            _sweep(engine, actor)


def _free_try(engine: Any, actor: Any) -> None:
    """Offer the printed optional free attempt; AI accepts through the choice transport."""
    from . import typed_executor
    from .needle import ask, checkpoint_id

    for key, record in options(actor):
        if not (record.data or {}).get("end_of_turn") or not live(actor, record) or key not in actor.conditions:
            continue
        action = engine.action_catalog.get(SELF_ACTION)
        if action is None:
            return
        ctx = typed_executor.Context(engine, actor, action, getattr(engine, "_active_intent", None), {"numbers": {}}, [actor], actor)
        name = (record.data or {}).get("name") or "This hold"
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "escape_free", actor.entity_id, key), actor,
                     "choice:needle.escape_free", ["study"], allow_decline=True,
                     labels={"study": f"Study {name}: try to end the hold on {actor.display_name}"},
                     prompt=f"{name} — end of {actor.display_name}'s turn: make the optional free Study check? "
                            "Success ends this hold. No Action, cultivation-point or Stamina cost.")
        if not picked:
            continue
        attempt(ctx, actor, actor, key, record)


def _status(engine: Any, holder: Any, row: Any, data: Any) -> dict[str, Any] | None:
    if (row or {}).get("condition_id") != OPTION:
        return None
    text = str((data or {}).get("label") or "")
    return {"text": text, "handling": f"Use the Break free button ({'a Bonus Action' if data.get('bonus') else 'an Action'}) to try it; it goes away when the hold ends."} if text else None


def assistance_mode(engine: Any, roller: Any, grips: list[Any]) -> str | None:
    ids = {c.instance_id for c in grips}
    if any(c.condition_id == ASSIST and ids.intersection(c.data.get("guards") or [])
           and c.data.get("escape_record") in roller.conditions for c in roller.conditions.values()):
        return "ADVANTAGE"
    return None
