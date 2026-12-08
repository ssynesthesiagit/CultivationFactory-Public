"""Pure typed amounts shared by typed_executor and support_estimates.

Execution keeps deterministic rolling and narration; queries use the same
formula, CL dice and additive terms without those side effects.
"""
from __future__ import annotations
import ast
import re
from functools import lru_cache
from typing import Any
from factory_authoring.typed_mechanics import dice_for_cl


_FORMULA_TERM = re.compile(r"(?:(twice|three times|\d+)\s*(?:[x×*]\s*)?)?(?:your\s+)?(proficiency bonus|pb|cultivation level|cl|"
                           r"(?:path |qi cultivation |cultivation |source )?key ability modifier)", re.I)


def text_formula(text: str, numbers: dict[str, Any]) -> tuple[int | None, str]:
    """A printed amount the typing kept as text (owner 2026-09-29: "twice your proficiency bonus", "your proficiency bonus +
    your path key ability modifier", "`5 × pb`"): the leading sum of PB, CL and the key ability modifier, each optionally
    multiplied; (None, text) when it doesn't start with one. What follows the sum ("and may move 5 feet ...") is returned."""
    rest = text.strip().strip("`").strip()
    total, found = 0, False
    while True:
        match = _FORMULA_TERM.match(rest)
        if not match:
            break
        factor = {"twice": 2, "three times": 3}.get((match.group(1) or "").lower()) or int(match.group(1) or 1)
        term = match.group(2).lower()
        base = int(numbers.get("pb", 0)) if term in ("proficiency bonus", "pb") else int(numbers.get("cl", 0)) if term in ("cultivation level", "cl") \
            else int(numbers.get("key_mod", 0))
        total += factor * base
        found = True
        rest = rest[match.end():].strip().strip("`").strip()
        if rest.startswith("+"):
            rest = rest[1:].strip()
            continue
        break
    if not found:
        return None, text
    rest = re.sub(r"^,?\s*minimum 1\b", "", rest).strip(" ,.")
    return max(total, 1) if "minimum 1" in text else total, rest



def dice_from_text(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    parts = str(text).lower().split("d")
    if len(parts) != 2:
        return None
    count, sides = parts
    return {"count": int(count) if count.isdigit() else None, "count_formula": None if count.isdigit() else "pb",
            "sides": int(sides) if sides.isdigit() else 0}


def formula_value(name, numbers, *, trigger_damage=0, unknown=0, attack_ability_modifier=None,
                  ability_mods=None):
    """Return an integer and optional narration; never mutate state or roll."""
    if not name or name == 'none':
        return 0, None
    if name in {'pb', 'cl'}:
        return int(numbers.get(name, 0)), None
    if name == 'half_pb':
        return int(numbers.get('pb', 0)) // 2, None
    if name in {'double_pb', 'triple_pb'}:
        return int(numbers.get('pb', 0)) * (2 if name == 'double_pb' else 3), None
    if name == 'cl_x5':
        return int(numbers.get('cl', 0)) * 5, None
    if name == 'attack_ability_modifier':
        # Weapon techniques pass their delivered weapon's ability; callers
        # without one retain the printed key-ability fallback.
        return int(numbers.get('key_mod', 0) if attack_ability_modifier is None else attack_ability_modifier), None
    if name == 'key_ability_modifier':
        return int(numbers.get('key_mod', 0)), None
    if name == 'half_trigger_damage':
        return min(int(trigger_damage or 0) // 2, 5 * int(numbers.get('cl', 1) or 1)), None
    if name.startswith('text:'):
        value, rest = text_formula(name[5:], numbers)
        if value is not None:
            return value, f'Also: {rest}' if re.match(r'(?:and|or)\b', rest) else None
    if _EXPRESSION.fullmatch(name):
        # An amount states a sum the same way a modifier does (static_bonus below): the printed
        # "your Proficiency Bonus + your key ability modifier" is one quantity, typed "pb+key".
        # A name outside that vocabulary is still unknown.
        value = _expression_value(name, numbers, ability_mods=ability_mods)
        if value is not None:
            return value, None
    # ``unknown=None`` means the caller has no default to offer: the value is None, so a
    # display that cannot resolve a formula says nothing rather than inventing a number
    # (typed_executor.static_formula). Every other caller passes its own default.
    return (None if unknown is None else int(unknown)), f'Formula not typed: {name}'


_AMOUNT_PREFIXES = (("half_", 1, 2), ("twice_", 2, 1), ("double_", 2, 1), ("triple_", 3, 1))


def amount_value(spec: Any, numbers: dict[str, Any], *, default: int | None = None) -> int | None:
    """One amount written as data: a number, or a PB/CL/key-mod value with a multiplier, divisor and rounding.

    This is the single resolver for amounts stored in typed data (durations, counts, ranges). ``spec`` is:
    an int (itself), a numeric string, a formula name (``pb``, ``cl``, ``key_mod``, ``pb_key``, ``twice_pb``,
    ``half_pb_up`` ...), a dict ``{base, multiplier, divisor, round, flat}``, or None (``default``).
    ``round`` is ``down`` (the default) or ``up``, applied only when a divisor is given, as printed.
    An unknown name returns ``default`` rather than inventing a value. Pure: no state, events or rolls.
    """
    if spec is None:
        return default
    if isinstance(spec, bool):
        return int(spec)
    if isinstance(spec, int):
        return spec
    if isinstance(spec, float):
        return int(spec)
    if isinstance(spec, dict):
        value = amount_value(spec.get("base", spec.get("formula", spec.get("amount", 1))), numbers, default=0)
        value *= int(spec.get("multiplier") or 1)
        divisor = int(spec.get("divisor") or 1)
        if divisor > 1:
            value = _divide(value, divisor, str(spec.get("round") or "down"))
        return value + int(spec.get("flat") or 0)
    text = str(spec).strip().lower()
    if not text or text in {"none", "null"}:
        return default
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    rounding = "down"
    for suffix in ("_up", "_down"):
        if text.endswith(suffix):
            rounding, text = suffix[1:], text[:-len(suffix)]
            break
    multiplier = divisor = 1
    for prefix, times, by in _AMOUNT_PREFIXES:
        if text.startswith(prefix):
            multiplier, divisor, text = times, by, text[len(prefix):]
            break
    base = _amount_base(text, numbers)
    if base is None:
        return default
    value = base * multiplier
    if divisor > 1:
        value = _divide(value, divisor, rounding)
    return value


def _divide(value: int, divisor: int, rounding: str) -> int:
    """Integer division as printed: ``up`` rounds a positive remainder up (ceil), anything else floors."""
    if rounding == "up":
        return -((-value) // divisor)
    return value // divisor


_AMOUNT_TERMS = {
    "pb": "pb", "proficiency": "pb", "proficiency_bonus": "pb",
    "cl": "cl", "level": "cl", "cultivation_level": "cl",
    "key": "key_mod", "keymod": "key_mod", "key_mod": "key_mod",
    "key_ability_modifier": "key_mod",
}


def _amount_base(text: str, numbers: dict[str, Any]) -> int | None:
    """A sum of named terms (``pb_key`` = PB + key modifier); None when one term is not a known number.

    A whole name is matched before the sum is split, so a name that spells its own underscore
    (``key_mod``) is one term rather than "key" + an unknown "mod".
    """
    whole = _AMOUNT_TERMS.get(text)
    if whole:
        return int(numbers.get(whole, 0) or 0)
    total = 0
    for part in (piece for piece in re.split(r"[_+]", text) if piece):
        name = _AMOUNT_TERMS.get(part)
        if name:
            total += int(numbers.get(name, 0) or 0)
        elif part in numbers:
            total += int(numbers.get(part) or 0)
        else:
            value, _rest = formula_value(part, numbers, unknown=None)
            if value is None:
                return None
            total += int(value)
    return total


_EXPRESSION = re.compile(r"[0-9a-z_+*\-() ]+")


def _expression_value(name: str, numbers: dict[str, Any], *, ability_mods=None) -> int | None:
    """One typed arithmetic amount over the numbers a row carries; None when it names anything else.

    The vocabulary static_bonus has always executed for modifiers -- pb, cl, key and con combined
    with + - * and parentheses -- now also spells amounts, so one printed quantity has one typed
    form whether it is delivered as damage or as a modifier.
    """
    # Resolve only supplied numeric inputs (and the execution defaults) before
    # using the same integer arithmetic grammar as the query-side bounds.
    # Do not evaluate Python expressions: ** and floating literals are not
    # typed arithmetic even though their spelling passes _EXPRESSION.
    names = _name_values(numbers, ability_mods, execution=True)
    low, high = _expression_bounds(name, names)
    return low if low is not None and low == high else None


def static_bonus(effect, numbers=None, *, ability_mods=None, weapon=None):
    """The roll-free part of a generic amount: its ``formula`` (typed_executor's table plus the
    ``pb``/``cl``/``key`` arithmetic expressions a typed row may carry) and its ``flat``.

    The same table ``combat/typed_reactions._generic_amount`` resolves, split out so a caller that
    must judge an amount *without rolling it* -- an admission gate asking "is this a penalty?" --
    reads the engine's own vocabulary instead of re-guessing it from whichever key happens to be
    present. Pure: no roller, no events, no state. An unknown formula contributes zero,
    preserving the generic reader's existing fallback. Printed-text formulas remain
    unresolved here; they require execution's narration path.
    """
    formula = str(effect.get('formula') or 'none')
    if formula.startswith('text:'):
        return int(effect.get('flat') or 0)
    bonus, _notice = formula_value(
        formula, numbers or {},
        attack_ability_modifier=(weapon or {}).get('ability_modifier'),
        ability_mods=ability_mods,
    )
    return bonus + int(effect.get('flat') or 0)


# --- Query-side intervals over inputs the caller did not supply ----------------------
#
# Execution (``static_bonus`` above) resolves an absent input to zero because it must produce a
# number to apply. A gate that must *classify* a row before anything is rolled cannot do that: the
# absent input is not zero, it is a domain the gate has not been told. Substituting one invented
# reading of it (PB = 1) makes the sign of the whole row a guess -- ``half_pb`` floors to 0 at the
# invented value while execution reduces an attack at PB 2, and ``pb`` with ``flat: -2`` reads as a
# penalty at the invented value while execution grants an attack bonus at PB 3. So the query side
# bounds each absent input instead, using only what the rules fix.
_LEVEL_INPUTS = frozenset({'pb', 'cl'})
"""Progression inputs: a Proficiency Bonus and a Cultivation Level are derived from level and are
never negative (spheres5e, D&D 5.5e). ``[0, +inf)`` is that rule, not an invented magnitude."""


def _sum(left, right):
    return None if left is None or right is None else left + right


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _name_values(numbers=None, ability_mods=None, weapon=None, *, execution=False):
    """Every name an arithmetic expression may read, matching ``static_bonus``'s table exactly.

    ``key`` is the expression spelling of the key ability modifier, which execution reads from
    ``key_mod``; ``ability_mods`` rides on the row and wins over both, as it does there.
    Missing execution inputs default to zero; query inputs stay unknown.
    Explicitly malformed execution values retain the existing conversion error.
    """
    numbers = numbers or {}
    convert = int if execution else _as_int
    default = 0 if execution else None
    values = {'pb': convert(numbers.get('pb', default)), 'cl': convert(numbers.get('cl', default)),
              'key': convert(numbers.get('key_mod', default)), 'key_mod': convert(numbers.get('key_mod', default)),
              'con': convert(numbers.get('con_mod', default)), 'con_mod': convert(numbers.get('con_mod', default))}
    for ability, value in (ability_mods or {}).items():
        values[str(ability).lower()] = convert(value)
    return values


def _input_bounds(name, values):
    """``(low, high)`` for one formula input. A supplied value is exact; ``pb``/``cl`` keep their
    rule floor; anything else (an ability modifier, an unknown name) has no rule-fixed sign, so no
    bound is proved and both ends stay open."""
    value = values.get(name)
    if value is not None:
        return value, value
    if name in _LEVEL_INPUTS:
        return 0, None
    return None, None


def _scale(bounds, factor):
    low, high = bounds
    return None if low is None else low * factor, None if high is None else high * factor


def _floor_half(bounds):
    """``pb // 2`` at both ends: pb is nonnegative, so flooring each bound keeps the interval."""
    low, high = bounds
    return (None if low is None else low // 2, None if high is None else high // 2)


# Only arithmetic over named inputs is understood. Division, power, calls and attribute access are
# rejected whole: this answers "what can this row do", never "run this row".
_EXPRESSION_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name,
                     ast.Add, ast.Sub, ast.Mult, ast.UAdd, ast.USub, ast.Load)


def _node_bounds(node, values):
    if isinstance(node, ast.Constant):
        return (node.value, node.value) if isinstance(node.value, int) else (None, None)
    if isinstance(node, ast.Name):
        return _input_bounds(node.id, values)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        low, high = _node_bounds(node.operand, values)
        return (low, high) if isinstance(node.op, ast.UAdd) else \
            (None if high is None else -high, None if low is None else -low)
    if isinstance(node, ast.BinOp):
        low1, high1 = _node_bounds(node.left, values)
        low2, high2 = _node_bounds(node.right, values)
        if isinstance(node.op, ast.Add):
            return _sum(low1, low2), _sum(high1, high2)
        if isinstance(node.op, ast.Sub):
            return _sum(low1, None if high2 is None else -high2), _sum(high1, None if low2 is None else -low2)
        if isinstance(node.op, ast.Mult):
            if None in (low1, high1, low2, high2):
                return None, None  # an unbounded operand can carry the product either way
            corners = (low1 * low2, low1 * high2, high1 * low2, high1 * high2)
            return min(corners), max(corners)
    return None, None


@lru_cache(maxsize=256)
def _expression_tree(formula):
    """Parse immutable typed syntax once; numeric inputs are never cached."""
    try:
        tree = ast.parse(formula.strip(), mode='eval')
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return None
    if any(not isinstance(child, _EXPRESSION_NODES) for child in ast.walk(tree)):
        return None
    if any(isinstance(child, ast.Constant) and type(child.value) is not int for child in ast.walk(tree)):
        return None
    return tree.body


def _expression_bounds(formula, values):
    try:
        tree = _expression_tree(formula)
        return (None, None) if tree is None else _node_bounds(tree, values)
    except (RecursionError, MemoryError):
        # A deeply nested but parseable expression remains unresolved instead
        # of crashing an amount reader. Numeric input validation happens before
        # this boundary and retains its existing conversion errors.
        return None, None


def formula_bounds(name, numbers=None, *, ability_mods=None, weapon=None):
    """The smallest and largest a formula ``name`` can resolve to, as ``(low, high)``.

    The same vocabulary ``static_bonus`` and execution resolve, read as an interval instead of one
    number. Each input the caller supplied is exact; each one it did not supply is bounded by what
    the rules fix about it (``pb``/``cl`` nonnegative, unbounded above) or left open when its sign is
    the creature's own rather than the rule's (an ability modifier, a delivered weapon's ability).
    ``None`` for an end means no bound is proved that way -- the caller must read the row's meaning
    as unresolved and choose its own conservative answer, never as zero.
    """
    name = str(name or 'none')
    if name in ('', 'none'):
        return 0, 0
    values = _name_values(numbers, ability_mods, weapon)
    if name in values or name in _LEVEL_INPUTS:
        return _input_bounds(name, values)
    if name == 'half_pb':
        # ``//`` floors, and pb is nonnegative, so each end floors with it.
        return _floor_half(_input_bounds('pb', values))
    if name in {'double_pb', 'triple_pb'}:
        return _scale(_input_bounds('pb', values), 2 if name == 'double_pb' else 3)
    if name == 'cl_x5':
        return _scale(_input_bounds('cl', values), 5)
    if name == 'key_ability_modifier':
        return _input_bounds('key', values)
    if name == 'attack_ability_modifier':
        # Execution reads the delivered weapon's ability first and falls back to the key modifier.
        modifier = _as_int((weapon or {}).get('ability_modifier'))
        return (modifier, modifier) if modifier is not None else _input_bounds('key', values)
    if name.startswith('text:'):
        # A printed sum is read by ``text_formula`` at execution; nothing here can bound its parts.
        return None, None
    if _EXPRESSION.fullmatch(name):
        return _expression_bounds(name, values)
    return None, None


def amount_bounds(effect, numbers=None, *, ability_mods=None, weapon=None):
    """The smallest and largest a generic amount can resolve to, as ``(low, high)``.

    One reading of "how big is this effect", shared by every gate that must classify a row before
    anything is rolled. ``static_bonus`` gives the fixed part; a ``dice``/``dice_by_cl`` term
    contributes ``count`` at its minimum (every die counts at least 1) and ``count * sides`` at its
    maximum. Nothing here rolls, records an event or touches the engine, so an admission gate can
    read it without spending state or revealing an outcome the player has not seen.

    An input the caller did not supply widens the interval instead of being read as zero: the
    bounds cover the whole domain such an input may take, so an offset that can push the amount
    across zero at one level and not another is reported as such. See ``formula_bounds`` for the
    two domains. ``None`` for an end means *no bound is proved in that direction*.

    A caller reads ``low`` when it needs certainty the amount *reaches* a magnitude -- "this row
    can only ever help" is ``low is not None and low >= 0`` -- and ``high`` when it needs certainty
    the amount *stays under* one: ``high is None or high <= 0`` is the only safe reading for "can
    this ever be a penalty", because a die that might land high, or an input whose size is unknown,
    is a penalty that might happen.
    """
    low, high = formula_bounds(effect.get('formula'), numbers, ability_mods=ability_mods, weapon=weapon)
    flat = int(effect.get('flat') or 0)
    low = _sum(low, flat)
    high = _sum(high, flat)
    dice = effect_dice(effect, numbers or {})
    if isinstance(dice, dict):
        count, sides = int(dice.get('count') or 0), int(dice.get('sides') or 0)
        if count > 0 and sides > 1:
            low = _sum(low, count)
            high = _sum(high, count * sides)
    return low, high


def dice_terms(spec, *, flat=0, formula=None, resolve):
    """Shared dice count, sides and modifier for execution and mean estimates."""
    spec = spec or {}
    count = spec.get('count')
    if count is None and spec.get('count_formula'):
        count = resolve(spec['count_formula'])
    modifier = int(spec.get('bonus') or 0) + resolve(spec.get('bonus_formula')) + int(flat or 0) + resolve(formula)
    return int(count or 0), int(spec.get('sides') or 0), modifier


def effect_dice(effect, numbers):
    """Select the same CL-scaled dice used by typed execution."""
    base = effect.get('dice') if isinstance(effect.get('dice'), dict) else dice_from_text(effect.get('dice'))
    scaled = dice_for_cl(effect.get('dice_by_cl'), numbers.get('cl'))
    if scaled:
        return {**(base or {}), **scaled}
    return base


def effect_flat(effect, numbers):
    """Only Temporary HP currently supports a level-specific flat grant."""
    if effect.get('type') == 'temp_hp':
        return next((int(value) for low, high, value in effect.get('flat_by_cl') or []
                     if low <= int(numbers.get('cl') or 1) <= high), int(effect.get('flat') or 0))
    return int(effect.get('flat') or 0)


def average_amount(effect, numbers, *, trigger_damage=0, unknown=0):
    resolve = lambda name: formula_value(name, numbers, trigger_damage=trigger_damage, unknown=unknown)[0]
    count, sides, modifier = dice_terms(effect_dice(effect, numbers), flat=effect_flat(effect, numbers),
                                        formula=effect.get('formula'), resolve=resolve)
    return max(0, modifier + (count * (sides + 1) // 2 if count > 0 and sides >= 2 else 0))
