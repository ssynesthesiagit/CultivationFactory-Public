"""Read-only selector presentation shared by action, sheet and status surfaces."""
import re
import json
from pathlib import Path
from functools import lru_cache

from factory_authoring.record_display import record_display
from rule_files import rule_json

# Default free-selection contract; owning plug-ins can replace its lifetime.
CHOICE_LINE = "Choosing this option takes no action and costs nothing; it stays selected until you change it."


@lru_cache(maxsize=1)
def _chapter_options():
    """{name: words} for the options a chapter lists under a bullet that ends "pick one:": what the option does, then the
    list's own rule (how long it lasts, how many a creature can bear)."""
    from .condition_text import _BIBLE
    from .status_text import plain

    found = {}
    for path in sorted(_BIBLE.rglob("*.md")):
        head = None  # (indent, the list's rule)
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            if head and indent > head[0]:
                if item := re.match(r"\s*(?:\d+\.|[-*])\s+\*\*(.+?):\*\*\s*(.+)", line):
                    found[item[1]] = plain(f"{item[2]} {head[1]}").strip()
                continue
            parent = re.match(r"\s*(?:\d+\.|[-*])\s+(.*\b(?:pick|choose) one\b[^.:]*:)\s*$", line, re.I)
            head = (indent, re.sub(r"[^.]*\b(?:pick|choose) one\b[^.:]*:$", "", parent[1], flags=re.I)) if parent else None
    return found


def chapter_option(label):
    """The printed words of an option a chapter names, "" when none does. One source for the button and the question."""
    return _chapter_options().get(str(label).split(" (")[0], "")


@lru_cache(maxsize=None)
def printed_choice(record, label):
    """The ability's own printed lines for one of its choices: the list item or named paragraph that opens with
    ``label``, else the heading of that name.  "" when the ability prints none."""
    from factory_authoring.record_display import _rule_section
    from .status_text import plain, printed_rules

    text = printed_rules().get(str(record or ""), "")
    bare = ""  # an entry that is only its name: what it says when no section says more
    for name in dict.fromkeys((str(label), str(label).split(" (")[0])):
        lead = rf"(?mi)^[ \t]*(?:(?:[-*]|\d+\.)[ \t]+\**|\*\*){re.escape(name)}(?!\w| +\w).*$"
        if found := re.search(lead, text):
            said = re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", found[0]).rstrip().rstrip(";")
            if plain(said).strip(" *:.").casefold() != name.casefold():
                return plain(said)
            # A bare name: its words are the lines under it. In a list, only the ones set in under the entry.
            under = text[found.end():].lstrip("\n")
            if item := re.match(r"([ \t]*)(?:[-*]|\d+\.)[ \t]", found[0]):
                under = re.match(rf"(?:(?:{item[1]}[ \t]+\S.*)?\n)*", under + "\n")[0]
            else:
                under = re.split(r"(?m)^(?:#|\*\*)", under)[0]
            if under.strip():
                return plain(f"{said}\n{under.rstrip()}")
            bare = bare or plain(said)
        if found := re.search(rf"(?i)\*\*{re.escape(name)}\*\*\s*\(((?:[^()]|\([^()]*\))*)\)", text):  # "**A** (what it does) or **B** (…)"
            return plain(f"{name}: {found[1]}")
        if name and (section := _rule_section(text, name)):
            return plain(section)
    # A record's text stops at the next heading of its own depth: a choice's section may stand past it.
    part = _own_part(str(record or ""))
    for name in dict.fromkeys(each.split(" (")[0] for each in (str(label), str(label).split(": ")[-1])):
        if re.search(rf"(?mi)^#+ {re.escape(name)}$", part) and (section := _rule_section(part, name)):
            return plain(section)
    return bare


@lru_cache(maxsize=None)
def _own_part(record):
    """The part of the book that prints this ability: its ``###`` (or higher) heading and what stands under it."""
    app = Path(__file__).resolve().parents[1]
    source = (rule_json(app / "authority/Tianxia_Typed_Mechanics_Authority_R1.json")["mechanics"].get(record) or {}).get("source")
    if not source or not source.get("line"):
        return ""
    book = (app / source["path"]).read_text(encoding="utf-8").split("\n")
    start = max((n for n in range(source["line"]) if re.match(r"#{1,3} ", book[n])), default=0)
    depth = len(book[start].split(" ")[0])
    end = next((n for n in range(start + 1, len(book)) if (m := re.match(r"(#+) ", book[n])) and len(m[1]) <= depth), len(book))
    return "\n".join(book[start:end])


def _sentence(words):
    return f"{words[0].upper()}{words[1:].rstrip('.')}." if words else ""


def _said(effect, typed, who="it"):
    """One compiled effect of a choice, in words; "" for one that has none here."""
    from .action_text import _condition_name, _outcomes, _words

    if effect.get("applies_to") == "self":
        who = "you"
    if rows := _outcomes([effect], typed, who=who):
        return rows[0]
    kind, s = effect.get("type"), "" if who == "you" else "s"
    inner = [_said(each, typed, who) for each in effect.get("effects") or [] if isinstance(each, dict)]
    inner = "; ".join(filter(None, inner))
    if kind == "state":
        label = str(effect.get("label") or "").rstrip(".")
        if label and not label.istitle():
            return label
        name = label or _words(str(effect.get("name") or "").removeprefix("state.")).title()
        return f"{who} gain{s} {name}" if name else ""
    if kind == "zone":
        return f"raises {effect['name']}" if effect.get("name") else ""
    if kind in ("remove_condition", "end_effect"):
        ends = [_condition_name(str(name).removeprefix("state.")) for name in effect.get("conditions") or [effect.get("condition")] if name and name != "none"]
        return f"ends {' or '.join(ends) or 'one effect'} on {who}"
    if kind == "teleport" and effect.get("distance_ft"):
        return f"{who} teleport{s} up to {effect['distance_ft']} feet"
    if kind == "general_flight" and effect.get("speed_ft"):
        return f"{who} gain{s} a Fly Speed of {effect['speed_ft']} feet" + (" and can hover" if effect.get("hover") else "")
    if kind == "gain_resource" and effect.get("resource_id"):
        from .resource_labels import resource_name
        return f"{who} regain{s} {effect.get('flat') or 'some'} {resource_name(effect['resource_id'])}"
    if kind == "spend_mark":
        mark, count = str(effect['mark']).removesuffix(' Mark'), effect.get("count")
        return f"spends {count} of your {mark} marks" if isinstance(count, int) and count > 1 else f"spends your {mark} mark"
    if kind in ("ac_bonus", "save_bonus"):
        amount = effect.get("amount") or effect.get("flat")
        to = "AC" if kind == "ac_bonus" else f"{' and '.join(effect.get('abilities') or [])} saving throws".strip()
        return f"{who} gain{s} +{amount} to {to}" if amount else ""
    if kind in ("advantage", "disadvantage") and (effect.get("roll_target") or {}).get("kind"):
        return f"{who} {'have' if who == 'you' else 'has'} {kind.title()} on {effect['roll_target']['kind']} rolls"
    if kind == "target_resistance_ignored":
        return f"{' and '.join(map(_words, effect.get('damage_types') or []))} Resistance is ignored"
    if kind == "repeat_save":
        return f"{who} repeat{s} its save against {' or '.join(map(_condition_name, effect.get('conditions') or []))}"
    if kind == "mend_object" and effect.get("bound"):
        return f"restores hit points to your {effect['bound']}"
    if kind == "restore_area":
        return "clears the disruption"
    if kind == "object_damage" and (dice := effect.get("dice")):
        check = effect.get("check") or {}
        return f"deals {dice.get('count')}d{dice.get('sides')} damage to an object" + (f" ({check.get('name')} DC {check.get('dc')})" if check.get("dc") else "")
    if kind == "chosen_weapon":
        return inner and f"the weapon you choose: {inner}"
    if kind in ("if_marked", "if_not_marked") and inner:
        marks = effect["mark"] if isinstance(effect["mark"], list) else [effect["mark"]]
        bears = "does not bear" if kind == "if_not_marked" else "bears"
        return f"if {who} {bears} your {' or '.join(map(_words, marks))} mark, {inner}"
    if kind == "if_state" and inner:
        return f"while you have {' or '.join(_words(n).title() for n in effect.get('names') or [effect.get('state') or effect.get('name')] if n)}, {inner}"
    if kind == "if_target_state" and inner:
        states = effect.get("states") or [effect.get("state")]
        return f"against a creature that is {' or '.join(map(str, filter(None, states)))}, {inner}"
    if kind == "extra_targets" and inner:
        count = "every" if effect.get("count") in ("any", "all") else f"up to {effect.get('count')}"
        near, far = effect.get("within_ft_of_first"), effect.get("range_ft")
        where = f" within {near} feet of the first" if near else " in reach" if far == "reach" else f" within {far} feet" if far else ""
        return f"reaches {count} {'foe' if effect.get('who') == 'hostile' else 'creature'}{where}: {inner}"
    if kind == "attack":
        hit = "; ".join(filter(None, (_said(each, typed) for each in effect.get("on_hit") or [])))
        return hit and f"you make a {'melee' if 'melee' in str(effect.get('attack_kind')) else 'ranged'} attack; on a hit, {hit}"
    if kind == "choose_effects":
        choices = [each.get("display_label") or _words(each.get("label")) for each in effect.get("options") or []]
        return f"{'it chooses' if effect.get('chooser') == 'target' else 'you choose'}: {', or '.join(choices)}" if choices else ""
    if kind == "roll_modifier" and (amount := str(effect.get("amount") or "")):
        change = f"subtract{s} {amount[1:]} from" if amount.startswith("-") else f"add{s} {amount} to"
        return f"{who} {change} the next {effect.get('roll')} roll"
    if kind == "deny_invisible":
        return f"{who} cannot become Invisible"
    if kind == "take_object":
        return "you take one item it holds"
    if kind == "contest_against":
        check = effect["actor_check"]
        return f"you and it test {' or '.join(one['label'] for one in check.get('options') or [check])} against each other"
    if kind == "recover_weapon":
        return f"{who} pick{s} up your weapon from within {effect.get('within_ft')} feet"
    if kind == "handle_item":
        return f"{who} may {' or '.join(effect.get('ways') or [])} an item"
    if kind in ("terrain_patch", "rename_zone") and effect.get("name"):
        return f"leaves {effect['name']}"
    if kind == "shield_face":
        return f"raises a shield on the {effect.get('edge')} side"
    if kind in ("on_summon", "spend_pool_scaled"):
        return inner
    return str(effect.get("label") or "").rstrip(".")


def compiled_words(effects, typed, parts=()):
    """The compiled effects of one choice, read out.  ``parts`` are its entries in a shared menu table."""
    # Bookkeeping, read out only when the choice does nothing else: dropping a state of your own before taking the new one;
    # and, beside a state that has a printed label, the bare markers other parts of the ability look for.
    labelled = any(e.get("type") == "state" and e.get("label") for e in effects)
    quiet = [e for e in effects if e.get("applies_to") == "self" and (e.get("type") == "remove_condition" and str(e.get("condition")).startswith("state.")
                                                                    or labelled and e.get("type") == "state" and not (e.get("label") or e.get("rule")))]
    said = [_said(effect, typed) for effect in effects if effect not in quiet] or [_said(effect, typed) for effect in quiet]
    said += [_part(part, typed) for part in parts]
    words = re.sub(r" \(\$\w+\)", "", _sentence("; ".join(dict.fromkeys(filter(None, said)))))
    if words and not all(said):
        words += " The rest is in the ability's text."
    return words


def _part(part, typed):
    """One option's entry in the table of a shared effect (an affliction's symptoms, a venom's kinds)."""
    from .action_text import _condition_name, _words
    from .condition_text import mechanics

    said = [line[0].lower() + line[1:] for line in mechanics(part.get("rule") or {})]
    if dice := (part.get("periodic") or {}).get("dice"):
        said.append(f"it takes {dice['count']}d{dice['sides']} {' or '.join(map(_words, part['periodic'].get('types') or []))} damage each turn")
    if part.get("speed"):
        said.append(f"its Speed changes by {part['speed']:+d} feet")
    said += [_said({"type": "condition", "condition": name, "applies_to": "target"}, typed) for name in part.get("companions") or []]
    said += [_said(effect, typed) for effect in part.get("start_effects") or []]
    return "; ".join(filter(None, said))


def _augment_words(params):
    """An augment's switch reads the augment's own printed line; the switch that clears them says so."""
    key, name = params.get("augment_key"), str(params.get("augment_name") or "")
    if not key:
        return f"Turns every augment off for your next {params.get('augment_family_name')}."
    words = dict.fromkeys(_augment_line(part, part_name) for part, part_name in zip(str(key).split("|"), name.split(" + ")))
    picked = name.partition(":")[2].strip()
    return " ".join(filter(None, (f"{picked.rstrip('.')}." if picked else "", *words)))


@lru_cache(maxsize=None)
def _augment_line(key, name):
    """The line of its ability's printed text that describes an augment: the one it heads, else the one naming it."""
    from .status_text import plain, printed_rules

    record, _, slug = key.partition("#")
    head = name.split(":")[0].strip()
    if found := printed_choice(record, head):
        return found
    lines = printed_rules().get(record, "").splitlines()
    for wanted in filter(None, (_name(head), _name(slug.split("#")[0].replace("_", " ")))):
        if line := next((line for line in lines if not line.startswith("#") and wanted in _name(line)), ""):
            return plain(re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", line))
    augments = [line for line in lines if "Augment" in line]
    return plain(augments[0].strip().lstrip("-* ")) if len(augments) == 1 else ""


def _choice_of(row):
    """(label, record) of a button that is one choice of an ability, else None."""
    params = row.get("parameters") or {}
    typed = params.get("typed") or {}
    label, record = typed.get("option_label"), typed.get("option_from") or typed.get("option_of")
    return (label, record) if label and record and not params.get("menu_toggle") and not params.get("augment_toggle") else None


def printed_option(row):
    """The book's own words for this button's choice, "" when it prints none."""
    choice = _choice_of(row)
    return (chapter_option(choice[0]) or printed_choice(choice[1], choice[0])) if choice else ""


def choice_words(row):
    """What this button's own choice does, when the book prints nothing for it: an augment's line, else the choice's
    compiled effects and the reach or shape it has."""
    params = row.get("parameters") or {}
    typed = params.get("typed") or {}
    if params.get("augment_toggle"):
        return _augment_words(params)
    if not _choice_of(row):
        return ""
    label = typed["option_label"]
    words = compiled_words(typed.get("effects") or [], typed)
    area = typed.get("area") or {}
    facts = [f"Range {row['range_ft']} feet." if row.get("range_ft") else "",
             f"Area: {area['size_ft']}-foot {area['shape']}." if area.get("shape") and area.get("size_ft") else ""]
    return " ".join(filter(None, (f"{label}:", words, *facts))) if words or any(facts) else ""


@lru_cache(maxsize=2)
def _names(path):
    """Every printed heading in that rules text, and the records it stands in."""
    from .status_text import printed_rules
    names = {}
    for key, text in printed_rules().items():
        for heading in re.findall(r"(?m)^#+\s+(.+)$", text):
            names.setdefault(_name(heading), []).append(key)
    return names


def _name(text):
    text = re.sub(r"^CL\s*\d+\s*[-—–]\s*", "", text.strip())
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


@lru_cache(maxsize=1)
def _effect_sources():
    return json.loads((Path(__file__).parent / "rules/option_text_sources.json").read_text())


def setting_display(row, line=""):
    """Resolve ONE option record, preferring explicit provenance to unique headings.

    No ownership, selection, execution or AI candidate is changed. A missing
    source leaves the control's own handling instructions intact.
    """
    from . import status_text
    from .status_text import printed_rules
    params = row.get("parameters") or {}
    typed = params.get("typed") or {}
    feature, _, option = str(row.get("display_name") or row.get("label") or "").partition(":")
    section = option.strip()
    feature_section = re.sub(r"^(Shape|Augment|Choose)\s+", "", feature.strip())
    option = option.split(" — ", 1)[0].strip()
    rules = printed_rules()
    candidates = [f"printed_option:{option}", *list(params.get("shape_talents") or []),
                  params.get("augment_key"), (params.get("attack_modifier_setting") or {}).get("modifier"),
                  typed.get("option_from"), typed.get("forged_from"), typed.get("source"), typed.get("option_of")]
    candidates += [(_effect_sources().get(effect.get("type")) or {}).get("record")
                   for effect in typed.get("effects") or []]
    for key in candidates:
        display = record_display(key, section, feature_section=feature_section, line=line)
        if display:
            return display
    for name in (option, feature.strip()):
        matches = list(dict.fromkeys(_names(status_text.RULES_TEXT_PATH).get(_name(name), [])))
        if len(matches) == 1:
            return record_display(matches[0], section, feature_section=feature_section, line=line)
    return None


def setting_context(row, own=""):
    """Builder handling plus one free-selection line; references never promise a choice."""
    from .settings_service import is_setting_action
    if not is_setting_action(row):
        return ""
    params = row.get("parameters") or {}
    parts = [str(params.get("setting_description") or ""), str(params.get("description") or own or "")]
    if params.get("inert"):
        if not parts[0]:
            parts.insert(0, "Rules reference only: this button does not select or store an option.")
    else:
        if params.get("zone_shape") and not params.get("shape_talents"):
            parts.append(f"Use {params.get('zone_name') or 'this area'} without any optional area talents.")
        parts.append(CHOICE_LINE)
    return "\n\n".join(dict.fromkeys(part for part in parts if part))


def setting_text(row, fallback="", *, with_markup=False):
    """One shared card with the selector's own handling instructions first."""
    from .settings_service import is_setting_action
    if not is_setting_action(row):
        return fallback
    from .action_text import action_card_text, action_display
    display = action_display(row)
    if display:
        return action_card_text(row, display)[0]
    return setting_context(row, fallback) or fallback
