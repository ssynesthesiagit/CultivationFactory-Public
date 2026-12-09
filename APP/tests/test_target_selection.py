"""One target selector: printed filters and counts as data (TARGETSEL1).

Each test reads its printed clause from the pinned Bible in this repository, so
the data key it exercises is tied to the rule text, not to an invented case.
Synthetic creatures only; no saved fight, GM screen or owner data.
"""
import json
from pathlib import Path
from types import SimpleNamespace

from combat.canonical import canonical_sha256
from combat.target_selection import has_spec, select_targets
from combat.typed_executor import mark_condition_id
from tests.r1i_service_support import fixture, candidate, FOE, SECOND
from tests.test_r1i_round3 import reload

BIBLE = Path(__file__).resolve().parents[1] / "authority" / "bible"
REVIEWED = Path(__file__).resolve().parents[1] / "authority" / "typed_mechanics" / "reviewed_final.d"
UNBODY = "TAL_UNMAKING_UNBODY_THE_FALSE_VESSEL"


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


def test_unbody_save_honours_the_pinned_bible_target_kinds(tmp_path):
    # Unbody the False Vessel: "Target 1 summon, puppet, clone, spirit projection, construct, or temporary body".
    # Driven through a real table save (the service fixture the kind-recipient
    # tests use), not a hand-built stub context: the menu must offer the
    # Summon and withhold the non-vessel enemy, and committing the save must
    # damage only the Summon.
    bible_line("Target 1 summon, puppet, clone, spirit projection, construct, or temporary body")
    row = json.loads((REVIEWED / "review_sw-thread.json").read_text(encoding="utf-8"))
    effect = row[UNBODY]["effects"][0]
    assert "target_select" not in effect
    assert "summon" in effect["only_kind"]

    def prepare(bundles):
        _owner, foe, _second = bundles
        foe["actor_template"]["creature_types"] = ["Summon"]
        foe.pop("bundle_sha256", None)
        foe["bundle_sha256"] = canonical_sha256(foe)

    _combat, table, mid, _send, commit = fixture(tmp_path, [UNBODY], bundle_transform=prepare)
    before = reload(tmp_path, mid)
    menu = table.state(mid)["menu"]
    offered = {target for group in menu["actions"] if "Unbody the False Vessel" in group["label"]
               for option in group["options"] for target in option.get("target_ids", [])}
    assert FOE in offered
    assert SECOND not in offered
    cid = candidate(table, mid, "Unbody the False Vessel", target=FOE)
    assert commit(cid)["status"] == "COMMITTED"
    after = reload(tmp_path, mid)
    assert after.state.actors[FOE].current_hp < before.state.actors[FOE].current_hp
    assert after.state.actors[SECOND].current_hp == before.state.actors[SECOND].current_hp


def test_no_selector_keys_offers_exactly_todays_list():
    hero = Creature("hero", "A")
    candidates = [Creature("enemy", "B"), Creature("ally", "A")]
    assert not has_spec({})
    assert not has_spec({"effects": [], "applies_to": "target"})
    assert select_targets(context(hero), {}, candidates) == candidates
    assert select_targets(context(hero), {"effects": []}, candidates) == candidates
