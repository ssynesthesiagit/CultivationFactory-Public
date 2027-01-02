"""Source-bound build choices shared by creation clients and table level acquisition.

This contract records acquisition decisions, not combat effects. Choices and
derived grants are authored in rules data; callers cannot supply derived values.
CharacterSheetService and the owner-sheet API derive pending creation choices;
TabletopService, table_advance and table_levelup validate and replay gains through
the same menu/resolver, projecting only the source-authored character fields.
"""
import copy
import json
import re
from functools import lru_cache
from pathlib import Path

from app.core import FoundryError
from path_keys import path_name
from rule_files import rule_json

from .starting_proficiency_authority import _tool_key

RULES = Path(__file__).resolve().parents[1] / "rules"


@lru_cache(maxsize=1)
def contracts():
    rows = json.loads((RULES / "feature_build_choices.json").read_text())
    return {key: {**row, "options": rows[row["options_of"]]["options"]} if row.get("options_of")
            else {**row, "options": _techniques(**row["options_from"])} if row.get("options_from") else row for key, row in rows.items()} | _gifts()


def _gifts():
    """What each Aspect teaches by itself (rules/way_gifts.json), each as a choice: ``one_of`` the trainings it prints, and for
    somebody who has ``talent_from`` of them a Mortal Realm talent, or for one who has them all something ``else``."""
    from combat.borrowed_abilities import _realm
    from combat.typed_numbers import AUTHORITY_PATH, authority_mechanics

    talents = {}
    for key, record in authority_mechanics().items():
        if record.get("kind") == "talent" and "#" not in key and _realm(record) == "Mortal":
            talents.setdefault(record["aspect_id"], []).append((key, record["name"]))
    out = {}
    for aspect_id, gifts in rule_json(RULES / "way_gifts.json").items():
        for number, gift in enumerate(gifts):
            key = f"{aspect_id}.training{number or ''}"
            name = f"Training in the {rule_json(AUTHORITY_PATH)['aspect_names'][aspect_id]}"
            trainings = [(re.sub(r"\W+", "_", each.lower()), each) for each in (*gift["one_of"], *gift.get("else", ()))]
            arts = [row for row in talents[aspect_id] if row[0] not in gift.get("without", ()) and (not gift.get("first_talents") or row[0] in begins(aspect_id))] if "talent_from" in gift else []
            out[key] = {"source_id": aspect_id, "name": name, "prompt": f"{name}: choose one", "gift": gift, "acquisition": {"aspect_id": aspect_id, "field": key},
                        "options": [{"id": each, "name": label, "grants": {key: [each]}} for each, label in (*trainings, *sorted(arts, key=lambda row: row[1]))]}
    return out


def trainings(block):
    """The names of what the Aspects have trained somebody in, out of their ``aspects_and_talents``."""
    return [option["name"] for key, contract in contracts().items() if "gift" in contract and block.get(key)
            for option in contract["options"] if option["id"] in block[key] and option["name"] in (*contract["gift"]["one_of"], *contract["gift"].get("else", ()))]


def open_gifts(contract, trained, paths, talents):
    """What an Aspect still has to teach somebody ``trained`` in all this, who knows these ``talents``. Where that is one thing, nobody is asked."""
    from combat.factory_compiler import weapon_classes

    gift, held = contract["gift"], {_tool_key(name) for name in trained}
    if "martial" in weapon_classes(paths, trained):
        held.add("martial weapons")
    lacks = lambda names: [name for name in names if not held & {_tool_key(name), _tool_key(gift.get("known_by", name))}]
    new = lacks(gift["one_of"])
    had = len(gift["one_of"]) - len(new)
    names = {*(gift["one_of"] if gift.get("still") else new), *(lacks(gift.get("else", ())) if not new else ())}
    printed = len(gift["one_of"]) + len(gift.get("else", ()))
    return [option for at, option in enumerate(contract["options"])
            if (option["name"] in names if at < printed else had >= gift["talent_from"] and option["id"] not in talents)]


def untaught(sheet):
    """What the Aspects of this sheet have still to teach by themselves."""
    block = sheet.get("aspects_and_talents") or {}
    return [key for key, contract in contracts().items() if "gift" in contract and contract["source_id"] in (block.get("aspect_record_ids") or ()) and not block.get(key)]


def _left(sheet, contract):
    """The same for somebody with a sheet."""
    from combat.table_growth import training

    block, paths = sheet.get("aspects_and_talents") or {}, (sheet.get("identity") or {}).get("path_ids") or (sheet.get("path_and_subpath") or {}).get("path_record_ids") or []
    return open_gifts(contract, training(sheet), paths, {*(block.get("learned_talent_record_ids") or ()), block.get("background_talent_record_id")})


def _train(sheet, feature_id, option):
    """One thing that an Aspect has taught, in its place on the sheet: a skill with its bonus, or a talent. A tool stands in the Aspect's own field."""
    from combat.ability_checks import proficiency_rank
    from combat.sheet_fields import canonical_skill_name, decode, skill_ability

    name, block, stats = option["name"], sheet["aspects_and_talents"], sheet.get("ability_scores_and_statistics") or {}
    if name not in trainings({feature_id: [option["id"]]}):
        learned = block.setdefault("learned_talent_record_ids", [])
        learned += [option["id"]] * (option["id"] not in learned)
    elif ability := skill_ability(name):
        rows = decode(stats.get("skills")) or []
        if not any(canonical_skill_name(row["skill"]) == name and proficiency_rank(row) for row in rows):
            modifier = next(row["modifier"] for row in stats["abilities"] if row["ability"] == ability)
            stats["skills"] = [*(row for row in rows if canonical_skill_name(row["skill"]) != name),
                               {"skill": name, "ability": ability, "sources": [contracts()[feature_id]["source_id"]], "proficiency": "proficient",
                                "proficiency_multiplier": 1, "bonus": modifier + sheet["identity"]["proficiency_bonus"]}]


def _techniques(realms, max_cp=None):
    """Every technique of these realms in the Aspect chapters (one that is activated, finished, not Secret), for a choice of one to hold."""
    from combat.borrowed_abilities import _realm
    from combat.typed_numbers import authority_mechanics

    out = []
    for key, record in authority_mechanics().items():
        if record.get("kind") not in ("base_ability", "talent") or not record.get("aspect_id") \
                or (record.get("activation") or {}).get("economy") not in ("action", "bonus_action", "reaction", "no_action") \
                or "secret" in f"{record['name']} {record.get('tags')}".lower() or _realm(record) not in realms \
                or max_cp and max((part.get("amount") or 0 for way in record.get("cost") or [] for part in way if part.get("resource") == "cp"), default=0) > max_cp:
            continue
        aspect = record["aspect_id"].rpartition(".")[2].replace("_", " ").title()
        out.append({"id": key, "name": f"{aspect}: {record['name']}", "grants": {}})
    return sorted(out, key=lambda option: option["name"])


def fill(row, pick, grants=None):
    """What an ability says once the character has chosen: "$pick" ("$PICK" in capitals) is the choice, "$pick_1", "$pick_2" the
    parts of one made of several ("fire+water"), "$<name>" what the choice ``grants``, and anything that carries a ``pick`` (one or
    several words) stays only when the choice has or grants one of them; a word "a+b" needs both, "alone" that nothing else was chosen."""
    parts = pick.split("+")
    grants = {name: value for name, value in (grants or {}).items() if isinstance(value, str)}
    made = {pick, *parts, *grants.values(), *(["alone"] if len(parts) == 1 else [])}
    text = json.dumps(row)
    for index, part in enumerate(parts, 1):
        text = text.replace(f"$pick_{index}", part)

    for name, value in grants.items():
        text = text.replace(f"${name}", value)

    def stays(item):
        return not isinstance(item, dict) or not item.get("pick") or any(made >= {*word.split("+")} for word in item["pick"].split())

    def kept(value):
        if isinstance(value, list):
            return [kept(item) for item in value if stays(item)]
        return {key: kept(item) for key, item in value.items() if stays(item)} if isinstance(value, dict) else value

    return kept(json.loads(text.replace("$pick", pick).replace("$PICK", pick.upper())))


def _printed_prompt(feature_id: str, name: str) -> str:
    """The feature's own pinned Bible line, for the choice heading.

    The stored prompt sentences are gone; the heading now
    reads the same entry through the existing printed-rules/Bible readers.
    A feature with no Bible passage keeps a plain name label.
    """
    text = ""
    try:
        from combat.status_text import printed_rules

        text = printed_rules().get(feature_id) or ""
    except Exception:
        text = ""
    if not text:
        try:
            from non_aspect_authority.subpath_excerpts import resolve_bible

            resolved = resolve_bible(feature_id, name)
            text = resolved[0] if resolved else ""
        except Exception:
            text = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(("#", "|")):
            # A whole chapter section is not a heading; keep the name label.
            return f"{name}: {stripped.replace('**', '')}" if len(stripped) <= 160 else f"{name}: choose one"
    return f"{name}: choose one"


def pool(feature_id):
    """The features that pick from one printed list ("a second ...") share a pool: each of their picks must differ."""
    contract = contracts()[feature_id]
    return contract.get("pool") or contract.get("parts_of") or contract.get("adds_to") or feature_id


def _taken(built):
    out = {}
    for feature_id, value in (built or {}).items():
        if feature_id in contracts():  # a choice the rules no longer ask for is none
            out.setdefault(pool(feature_id), set()).update([value["choice"], *value["choice"].split("+")])
    return out


def wheels(built, cl):
    """Derive Wheel ranks from the recorded picks and the level of the owning Path."""
    picks = {role: [] for role in ("open", "foundation", "apex", "center")}
    for key, row in contracts().items():
        if key in built and (role := row.get("wheel")):
            picks[role].append(built[key]["choice"])
    opened = picks["open"]
    picks["primary"] = opened[:1]
    if cl >= 33:
        picks["apex"] = opened
    if cl >= 40:
        picks["center"] = opened
    picks["deepened"] = opened if cl >= 14 else opened[:2] if cl >= 6 else opened[:1] if cl >= 3 else []
    return picks


def menu(features, existing=None):
    """What each feature offers: its printed options without those its pool already recorded in ``existing``."""
    rows, taken = [], _taken(existing)
    for row in features:
        contract = contracts().get(row["canonical_id"])
        if not contract or contract.get("automatic"):
            continue
        entry = {"feature_id": row["canonical_id"], "name": row["display_name"], **copy.deepcopy(contract), "pool": pool(row["canonical_id"])}
        entry["options"] = [option for option in entry["options"] if option["id"] not in taken.get(entry["pool"], ())]
        if entry.get("wheel") in ("apex", "foundation", "center"):
            held = wheels(existing or {}, 0)
            allowed = held["open"]
            if entry["wheel"] == "apex" and not held["apex"]:
                allowed = held["primary"] + held["foundation"]
            entry["options"] = [opt for opt in entry["options"] if opt["id"] in allowed]
        if not entry.get("prompt"):
            entry["prompt"] = _printed_prompt(row["canonical_id"], str(entry.get("name") or row["display_name"]))
        rows.append(entry)
    return rows


def owed(sheet):
    """The owned features that take a build pick and have none recorded: Path features, Insights and talents."""
    paths = sheet.get("path_and_subpath") or {}
    owned = list(paths.get("path_feature_record_ids") or [])
    for key, rule in contracts().items():
        if rule.get("wheel_cl") and rule["source_id"] in owned:
            from combat.table_advance import path_levels
            if rule["wheel_cl"] <= path_levels(sheet)[key.partition(".feature.")[0]] < 40:
                owned.append(key)
    block = sheet.get("aspects_and_talents") or {}
    owned += block.get("cultivation_insight_record_ids") or []
    # "<talent>#<part>" is the choice of one part of a talent.
    learned = {*(block.get("learned_talent_record_ids") or []), block.get("background_talent_record_id")}
    owned += [key for key, row in contracts().items() if key.split("#")[0] in learned and not row.get("acquisition")]
    built = paths.get("feature_build_choices") or {}
    return [key for key in owned if key in contracts() and key not in built]


def picked(sheet, feature_id):
    """What the character chose for this feature, by option id; until the choice is made, the first printed option its pool has free."""
    built = (sheet.get("path_and_subpath") or {}).get("feature_build_choices") or {}
    if feature_id in built:
        return built[feature_id]["choice"]
    group = [key for key in contracts() if pool(key) == pool(feature_id)]
    taken = {built[key]["choice"] for key in group if key in built}
    free = [option["id"] for option in contracts()[feature_id]["options"] if option["id"] not in taken]
    return free[[key for key in group if key not in built].index(feature_id)]


def known(sheet, feature_id, owned):
    """What the character knows of this feature's list: its own choice, what its later features add (their ``adds_to``), and the
    whole list from the level ``all_from_cl``."""
    contract = contracts()[feature_id]
    if int((sheet.get("identity") or {}).get("cultivation_level") or 1) >= contract.get("all_from_cl", 99):
        return "+".join(dict.fromkeys(part for option in contract["options"] for part in option["id"].split("+")))
    learned = (sheet.get("aspects_and_talents") or {}).get((contract.get("acquisition") or {}).get("field"))
    if learned:
        return "+".join(learned)
    more = [key for key in owned if (contracts().get(key) or {}).get("adds_to") == feature_id]
    return "+".join(picked(sheet, key) for key in [feature_id, *more])


def creation_features(path_ids):
    """The CL1 Path features a new character gains, which are offered for a Defensive Discipline pick at creation."""
    from stage2.ability_changes import published_path_records

    records = published_path_records()
    return [{"canonical_id": row["canonical_id"], "display_name": row["display_name"]}
            for path in path_ids
            for row in records[path]["compatibility"]["factory"]["stage2_authority"]["progression_by_cl"]["1"]["features"]]


def resolve(features, selections, *, required=True, existing=None):
    """The recorded picks for these features. A new level must answer every feature (required=True). A level already
    in a character's history may have no pick (it was levelled before the choice existed): required=False records
    only the picks it has, and the compiler then reads the feature as unchosen. Unknown picks are rejected either way."""
    offered = menu(features, existing)
    keys = {r["feature_id"] for r in offered}
    if (set(selections) != keys) if required else not set(selections) <= keys:
        raise FoundryError("TABLETOP_LEVEL_NOT_LEGAL", "Choose each feature's required build option before recording these choices.", status_code=409)
    selected = []
    recorded = dict(existing or {})
    for row in offered:
        if row["feature_id"] not in selections:
            continue
        if row.get("wheel"):
            row, = menu([{"canonical_id": row["feature_id"], "display_name": row["name"]}], recorded)
            recorded[row["feature_id"]] = {"choice": selections[row["feature_id"]]}
        option = next((r for r in row["options"] if r["id"] == selections[row["feature_id"]]), None)
        if option is None:
            raise FoundryError("TABLETOP_LEVEL_NOT_LEGAL", "Choose an offered option for " + row["name"] + ".", status_code=409)
        selected.append((row, option))
    if len({(row["pool"], option["id"]) for row, option in selected}) < len(selected):
        raise FoundryError("TABLETOP_LEVEL_NOT_LEGAL", "Choose a different option for each of these choices.", status_code=409)
    out = {}
    for row, option in selected:
        out[row["feature_id"]] = {"choice": option["id"], **copy.deepcopy(option["grants"])}
    return out


def repeatable(record_id):
    """Only a source-authored repeatable acquisition can bypass known-talent gates."""
    return bool((contracts().get(record_id, {}).get("acquisition") or {}).get("repeatable"))


def gained(block):
    """By field, the features that each let the character pick one, answered or not."""
    aspects = block.get("aspect_record_ids") or []
    learned = block.get("learned_talent_record_ids") or []
    trained = block.get("trained_choices") or []
    due = {}
    for feature_id, contract in contracts().items():
        acquisition = contract.get("acquisition")
        if not acquisition:
            continue
        if acquisition.get("aspect_id"):
            count = int(acquisition["aspect_id"] in aspects)
        else:
            tid = acquisition["talent_id"]
            # Creation's card index is deduplicated; its training ledger retains
            # repeated selections. Table growth retains repeated learned IDs.
            creation_count = sum(r.get("record_id") == tid for r in trained)
            creation_count += int(block.get("background_talent_record_id") == tid)
            count = max(learned.count(tid), creation_count)
        due.setdefault(acquisition["field"], []).extend([feature_id] * count)
    return due


def picked_components(block):
    """An Aspect's own base abilities, each with its parts. Of a base the player picks one of ("Choose 1 when learning ..."), only
    the picked ones, the next printed for every pick not made yet, and one that an Insight of the character comes ``with``."""
    ids = list(block.get("automatic_aspect_component_record_ids") or [])
    insights, due = set(block.get("cultivation_insight_record_ids") or []), gained(block)
    for contract in contracts().values():
        records = {option["id"]: option.get("record", option["id"]) for option in contract["options"]}
        options = list(records.values())
        if contract.get("acquisition") and options[0] in ids:
            field = contract["acquisition"]["field"]
            made = [records[key] for key in block.get(field) or []]
            picked = [*[*made, *(key for key in options if key not in made)][:max(1, len(made), len(due.get(field, ())))],
                      *(records[option["id"]] for option in contract["options"] if insights.intersection(option.get("with", ())))]
            ids = [key for key in ids if key.split("#")[0] not in options or key.split("#")[0] in picked]
    return ids


def unmet(option, paths, aspects):
    """What somebody on these Paths, with these Aspects, lacks for an option that ``needs`` something."""
    needs = option.get("needs") or {}
    if len(aspects) <= needs.get("other_aspects", -1):
        return f"Needs {needs['other_aspects']} other Aspects."
    if needs.get("paths") and not set(paths).intersection(needs["paths"]):
        return f"Needs the Path of {' or '.join(map(path_name, needs['paths']))}."
    return None


def begins(owner):
    """The talents that the page of an Aspect names for the first one: for the Aspect, or for one of the forms to pick from."""
    return rule_json(RULES / "first_talents.json").get(owner, ())


def first_talents(aspect_id, forms, talents):
    """Those of these talents that a new Aspect may begin with in one of these ``forms``: the named ones, and every one where
    the page names none or none of them is left."""
    named = {key for owner in (aspect_id, *forms) for key in begins(owner)}
    return [key for key in talents if key in named] or list(talents)


def acquisition_menu(sheet, record_id=None, *, replay=False):
    """The same source-bound menu for Aspect gains, talent gains and missing choices. A ``replay`` of recorded choices does not
    ask again what they needed.

    Pending choices are counted from ownership, never inferred from combat options.
    One pending choice is offered at a time so repeated selections must differ.
    """
    block = sheet.get("aspects_and_talents") or {}
    aspects = block.get("aspect_record_ids") or []
    identity = sheet.get("identity") or {}
    paths = identity.get("path_ids") or (sheet.get("path_and_subpath") or {}).get("path_record_ids") or []
    due, recorded = gained(block) if record_id is None else {}, {}
    for feature_id, contract in contracts().items():
        acquisition = contract.get("acquisition")
        if not acquisition:
            continue
        field = acquisition["field"]
        aliases = {value.casefold(): o["id"] for o in contract["options"] for value in (o["id"], o["name"])}
        recorded[field] = [aliases.get(str(v).casefold(), v) for v in block.get(field) or []]
        if record_id and record_id in (feature_id, acquisition.get("aspect_id"), acquisition.get("talent_id")):
            due.setdefault(field, []).append(feature_id)
    result = []
    for field, features in due.items():
        if record_id is None:
            features = features[len(recorded[field]):len(recorded[field]) + 1]
        for feature_id in features:
            contract = contracts()[feature_id]
            row, = menu([{"canonical_id": feature_id, "display_name": contract["name"]}])
            row["exhausted_reason"] = "All options for " + row["name"] + " are already known."
            row["options"] = [o for o in row["options"]
                              if not set(o["grants"][field]).intersection(recorded[field]) and (replay or not unmet(o, paths, aspects))]
            if "gift" in contract and not replay:
                row["options"] = _left(sheet, contract)
                if len(row["options"]) < 2:
                    continue
            if row["options"] or record_id is not None:
                result.append(row)
    return result


def unavailable_reason(rows):
    """Why a gain has no legal answer; shared by Grow and table_levelup menus."""
    return " ".join(row["exhausted_reason"] for row in rows if not row["options"])


def answer_label(answer):
    """Source names for TabletopService removal rows and table_levelup undo advice."""
    contract = contracts()[answer["feature_id"]]
    option = next(o for o in contract["options"] if o["id"] == answer["choice"])
    return contract["name"] + ": " + option["name"]


def pending_for_acquisition(sheet, record_id):
    """Only an unresolved earlier choice in the same grant list blocks its next gain."""
    fields = {r["acquisition"]["field"] for r in acquisition_menu(sheet, record_id)}
    return any(r["acquisition"]["field"] in fields for r in acquisition_menu(sheet))


def resolve_acquisition(sheet, record_id, selections):
    """Validate a new gain with the feature resolver; return only offered answers."""
    rows = acquisition_menu(sheet, record_id)
    # Reuse the resolver's exact-choice validation with the filtered options.
    _resolve_menu(rows, selections)
    return [{"feature_id": row["feature_id"], "choice": selections[row["feature_id"]]} for row in rows]


def _resolve_menu(rows, selections):
    if set(selections) != {r["feature_id"] for r in rows}:
        raise FoundryError("FEATURE_CHOICE_REQUIRED", "Choose each required learning option before recording this gain.", status_code=409)
    out = {}
    for row in rows:
        if not row["options"]:
            raise FoundryError("FEATURE_CHOICE_INVALID", row["exhausted_reason"], status_code=409)
        option = next((o for o in row["options"] if o["id"] == selections[row["feature_id"]]), None)
        if option is None:
            raise FoundryError("FEATURE_CHOICE_INVALID", "Choose an offered, different option for " + row["name"] + ".", status_code=409)
        out[row["feature_id"]] = {"choice": option["id"], **copy.deepcopy(option["grants"])}
    return out


def normalize_acquisition_occurrences(sheet):
    """Retain creation's repeated talent grants before adding table occurrences.

    Creation's presentation cards are unique, but its training events are not.
    The learned-ID list must retain that multiplicity for later gains and exports.
    Used by the sheet producer and table_advance before appending new gains.
    """
    block = sheet.get("aspects_and_talents") or {}
    learned = block.get("learned_talent_record_ids") or []
    trained = block.get("trained_choices") or []
    for contract in contracts().values():
        acquisition = contract.get("acquisition") or {}
        if not acquisition.get("repeatable"):
            continue
        tid = acquisition["talent_id"]
        count = sum(r.get("record_id") == tid for r in trained)
        count += int(block.get("background_talent_record_id") == tid)
        if count > learned.count(tid):
            learned.extend([tid] * (count - learned.count(tid)))
            block["learned_talent_record_ids"] = learned
    return sheet


def project_acquisitions(sheet, answers=None):
    """Project validated acquisition history into its sole character-owned field. Without ``answers`` the table has yet to
    lay its own over this sheet.

    Used by the creation sheet producer and table growth replay. No combat option
    or separate feature-choice store is consulted to decide what is known.
    """
    normalize_acquisition_occurrences(sheet)
    block = sheet.setdefault("aspects_and_talents", {})
    for answer in answers or ():
        feature_id = answer["feature_id"]
        rows = [r for r in acquisition_menu(sheet, replay=True) if r["feature_id"] == feature_id]
        grant = _resolve_menu(rows, {feature_id: answer["choice"]})[feature_id]
        field = contracts()[feature_id]["acquisition"]["field"]
        block.setdefault(field, []).extend(grant[field])
        if "gift" in contracts()[feature_id]:
            _train(sheet, feature_id, next(option for option in contracts()[feature_id]["options"] if option["id"] == answer["choice"]))
    for feature_id in untaught(sheet) if answers is not None else ():
        if len(left := _left(sheet, contracts()[feature_id])) == 1:  # nobody was asked
            block[feature_id] = [left[0]["id"]]
            _train(sheet, feature_id, left[0])
    pending = acquisition_menu(sheet)
    known = known_acquisitions(sheet)
    if pending or known or "pending_feature_choices" in block:
        for row in pending:
            block.setdefault(row["acquisition"]["field"], [])
        block["pending_feature_choices"] = pending
        block["known_feature_choices"] = known
    return sheet


def known_acquisitions(sheet):
    """Plain names for recorded learning grants, grouped by their source-owned field."""
    block = sheet.get("aspects_and_talents") or {}
    seen, labels = set(), []
    for contract in contracts().values():
        acquisition = contract.get("acquisition")
        if not acquisition or acquisition["field"] in seen:
            continue
        field = acquisition["field"]
        seen.add(field)
        names = {v.casefold(): o["name"] for o in contract["options"] for v in (o["id"], o["name"])}
        labels.extend(names[str(v).casefold()] for v in block.get(field) or [] if str(v).casefold() in names)
    return labels


def shown(sheet):
    """The lasting choices as the sheet shows them: what was picked for each ability, and the abilities still waiting."""
    built = (sheet.get("path_and_subpath") or {}).get("feature_build_choices") or {}
    block = sheet.get("aspects_and_talents") or {}
    made, fields = [], set()
    for feature_id, contract in contracts().items():
        names = {value: option["name"] for option in contract["options"] for value in (option["id"], option["name"])}
        acquisition = contract.get("acquisition")
        if acquisition and acquisition["field"] not in fields:
            fields.add(acquisition["field"])
            picks = block.get(acquisition["field"]) or []
        else:
            picks = [built[feature_id]["choice"]] if feature_id in built else []
        if picks:
            made.append({"id": feature_id, "name": feature_name(feature_id), "picked": ", ".join(names[pick] for pick in picks)})
    waiting = [key for key in owed(sheet) if not contracts()[key].get("automatic")]
    waiting += [row["feature_id"] for row in acquisition_menu(sheet)]
    return {"made": made, "open": [{"id": key, "name": feature_name(key)} for key in waiting]}


def feature_name(feature_id):
    return contracts()[feature_id].get("name") or feature_id.rsplit(".", 1)[-1].replace("_", " ").title()
