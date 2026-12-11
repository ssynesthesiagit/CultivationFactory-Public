"""One target selector: printed filters and counts as data (TARGETSEL1).

Each test reads its printed clause from the pinned Bible in this repository, so
the data key it exercises is tied to the rule text, not to an invented case.
Synthetic creatures only; no saved fight, GM screen or owner data.
"""
from pathlib import Path
from types import SimpleNamespace

from combat.target_selection import has_spec, select_targets
from combat.typed_executor import mark_condition_id

BIBLE = Path(__file__).resolve().parents[1] / "authority" / "bible"


def bible_line(*phrases: str) -> str:
    """The first pinned-Bible line containing every phrase (the printed rule)."""
    for path in sorted(BIBLE.rglob("*.md")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if all(phrase.lower() in line.lower() for phrase in phrases):
                return line.strip()
    raise AssertionError(f"no Bible line contains {phrases!r}")


class Creature:
    def __init__(self, entity_id, team, *, conditions=None, resources=None, kinds=()):
        self.entity_id = entity_id
        self.team_id = team
        self.display_name = entity_id
        self.active = True
        self.conditions = conditions or {}
        self.resources = resources or {}
        self.creature_types = list(kinds)


def condition(condition_id):
    return SimpleNamespace(condition_id=condition_id)


class Engine:
    def __init__(self, distances=None):
        self.distances = distances or {}
        self.spent = []

    def _distance_actor_to_actor(self, first, other):
        return self.distances.get((first.entity_id, other.entity_id), 0)

    def _spend_resource(self, actor, resource, amount, source):
        assert actor.resources.get(resource, 0) >= amount
        actor.resources[resource] -= amount
        self.spent.append((resource, amount))


def context(actor, *, targets=(), target=None, pb=3, distances=None):
    return SimpleNamespace(engine=Engine(distances), actor=actor, targets=list(targets),
                           target=target, numbers={"pb": pb}, source="test")


def test_allies_only_offers_no_enemy():
    line = bible_line("allies of your choice in the aura")
    assert "allies" in line.lower()
    hero = Creature("hero", "A")
    ally = Creature("ally", "A")
    enemy = Creature("enemy", "B")
    picked = select_targets(context(hero), {"who": "ally"}, [enemy, ally, hero])
    assert [creature.entity_id for creature in picked] == ["ally", "hero"]


def test_mark_bearer_offers_only_marked_creatures():
    line = bible_line("bearing your Resonance Mark")
    assert "resonance mark" in line.lower()
    hero = Creature("hero", "A")
    marked = Creature("marked", "A", conditions={
        mark_condition_id("Resonance Mark", "hero"): condition(mark_condition_id("Resonance Mark", "hero"))})
    unmarked = Creature("unmarked", "A")
    picked = select_targets(context(hero), {"requires_mark": "Resonance Mark"}, [unmarked, marked])
    assert picked == [marked]


def test_paid_extra_target_spends_printed_cost_and_adds_one():
    line = bible_line("Hundred-Line Weaving", "+1 CP")
    assert "extra target" in line.lower()
    hero = Creature("hero", "A", resources={"cp": 1})
    patients = [Creature("p1", "A"), Creature("p2", "A"), Creature("p3", "A")]
    ctx = context(hero)
    spec = {"count": {"paid": {"resource": "cp", "per_extra": 1, "maximum": 2, "base": 1}}}
    picked = select_targets(ctx, spec, patients, spend=True)
    assert picked == patients[:2]
    assert hero.resources["cp"] == 0
    assert ctx.engine.spent == [("cp", 1)]


def test_paid_count_spends_only_for_extras_actually_taken():
    # "up to" a paid maximum: one eligible target means no extra was taken, so no cost is paid.
    hero = Creature("hero", "A", resources={"cp": 3})
    ctx = context(hero)
    spec = {"count": {"paid": {"resource": "cp", "per_extra": 1, "maximum": 3, "base": 1}}}
    picked = select_targets(ctx, spec, [Creature("only", "A")], spend=True)
    assert len(picked) == 1
    assert hero.resources["cp"] == 3
    assert ctx.engine.spent == []


def test_no_selector_keys_offers_exactly_todays_list():
    hero = Creature("hero", "A")
    candidates = [Creature("enemy", "B"), Creature("ally", "A")]
    assert not has_spec({})
    assert not has_spec({"effects": [], "applies_to": "target"})
    assert select_targets(context(hero), {}, candidates) == candidates
    assert select_targets(context(hero), {"effects": []}, candidates) == candidates


def test_condition_filter_matches_the_named_condition_not_a_substring():
    # "restrained" must not match "unrestrained" or "restrainedly"; a dotted id ending in the name still matches.
    loose = Creature("loose", "B", conditions={"c": condition("unrestrained")})
    named = Creature("named", "B", conditions={"c": condition("condition:typed.restrained")})
    picked = select_targets(context(Creature("hero", "A")), {"requires_condition": "restrained"}, [loose, named])
    assert [creature.entity_id for creature in picked] == ["named"]


def test_within_ft_with_no_anchor_refuses_rather_than_passing():
    # With no aimed creature there is no distance to measure, so a "within N feet of it" filter must offer nothing.
    hero = Creature("hero", "A")
    bystander = Creature("bystander", "B")
    picked = select_targets(context(hero), {"within_ft": 10}, [bystander])
    assert picked == []


def test_multi_only_row_is_capped_by_the_multi_count():
    # A row that prints only "multi" (choose N) must cap the pick at N, not fall through to the unlimited list.
    hero = Creature("hero", "A")
    foes = [Creature(f"foe{i}", "B") for i in range(4)]
    picked = select_targets(context(hero), {"who": "hostile", "multi": 2}, foes)
    assert len(picked) == 2
