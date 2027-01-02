"""A small fight to try a Foundation's powers, or any abilities: me, an ally and a foe beside me.

  f = Fight("sword_bones_v0_2B", "Awakened", held=1)      # held = points in the pool; loud=True prints what happens
  f = Fight(["<ability id>", ...], qi=5, focus=1)          # these abilities instead, with points in the pools they use
  f.rows()                                                 # what the character compiled to: passives, reactions, buttons
  f.pool() / f.pool("qi")                                 # points held now
  f.me_hits() / f.me_misses()                              # my Unarmed Strike (or f.me_hits("a button")) at the foe
  f.me_uses("Button name", target=FOE)                     # press one of my buttons
  f.foe_hits(24, "SLASHING", who=ME) / f.foe_misses(ME)    # the foe attacks (24 before reductions)
  f.save(ME, "CON", success=True, condition="prone")       # the foe forces a save; or on_fail=[effects]; the pool may answer it
  f.i_force_save(FOE, "WIS", success=False, condition="frightened")
  f.heal(ALLY, 5) / f.temp(ALLY, 5)                        # I heal or shield somebody
  f.my_turn_ends(); f.next_round()
With loud=True each call prints the events that followed. ME, ALLY, FOE are the fighters' ids; f.me, f.ally, f.foe the fighters."""
from contextlib import contextmanager

from combat import needle, typed_executor, typed_reactions
from combat import ability_checks, effect_endings, loadout, save_context  # noqa: F401  they keep needle.ask as they find it: load them before a test puts another in its place
from combat.gate2_runtime_models import ActionIntent, DiceSpec, ReactionDecision
from combat.reaction_moment import QUESTION
from non_aspect_authority.foundation_features import features_for_stage
from non_aspect_authority.foundation_mechanics import verified_foundation_records
from tests.h1_support import ALLY, FOE, ME, amount, duel, force_save, give, mechanics, ready, script, use

DUEL = {"foe_cl", "surprised", "method", "picks", "primary", "seed", "dc", "key", "body_key", "score", "kit", "name", "foundation", "forged", "arts"}


RAY = "FIRE_TAL_SCORCHING_RAY_ART"  # a CP attack technique, for "when you pay for a technique"


def _fighter(f):
    """Every ability id the character fights with: its buttons, its reactions and its lasting rules."""
    return " ".join([*f.e.action_catalog, *(str(r.get("feature_id")) for r in (*f.e.typed_reaction_rows[ME], *f.e.typed_passive_rows[ME]))])


def _stand(f):
    for who, x, y in ((f.me, 3, 6), (f.ally, 3, 7), (f.foe, 4, 6)):
        who.position = who.position.model_copy(update={"x": x, "y": y})
        who.current_hp = who.maximum_hp


def _no_faults(f, caplog):
    assert [e.payload["rider"] for e in f.e.events if "could not" in str((e.payload or {}).get("rider"))] == [] and not caplog.records


class Fight:
    def __init__(self, fid, stage="Awakened", held=0, cl=None, loud=False, **kw):
        self.loud = loud
        cl = cl or (10 if isinstance(fid, list) else {"Refined": 10, "Perfected": 15}.get(stage, 9))  # the CL sets the stage
        if isinstance(fid, list):
            allies = kw.pop("allies", [])
            pools = {name: kw.pop(name) for name in list(kw) if name not in DUEL}
            self.name = None
            self.e = duel(fid, ally_mids=allies, cl=cl, **kw)
            give(self.e, ME, **pools)
        else:
            self._foundation(fid, stage, held, cl, kw)
        a = self.e.state.actors
        self.me, self.ally, self.foe = a[ME], a[ALLY], a[FOE]
        for who in (self.me, self.ally): who.current_hp = who.maximum_hp
        if held: self.me.resources[self._pool()] = held
        self.mark = len(self.e.events)
    def _foundation(self, fid, stage, held, cl, kw):
        ids = [r["id"] for r in features_for_stage(fid, stage)]
        auth = [r for r in ids if r in mechanics()]
        self.name = pool_name(fid)
        self.e = duel(auth[:1], ally_mids=[], cl=cl, foundation={"foundation_id": fid, "stage": stage, "resource": {"name": self.name, "resource_id": "foundation.resource." + fid, "maximum": pool_size(fid), "current": held, "initial_current": held}}, **kw)
    def _pool(self): return "resource:foundation." + self.name.lower().replace("-", "_").replace(" ", "_").replace("'", "").replace("’", "")
    def fill(self, points=None): self.me.resources[self._pool()] = self.me.resource_maximums[self._pool()] if points is None else points
    def pool(self, name=None): return amount(self.e, ME, name) if name else self.name and self.me.resources.get(self._pool())
    def rows(self):
        for r in self.e.typed_passive_rows[ME]: print("passive ", {k: v for k, v in r.items() if v not in (None, [], {}, 0, False, "")})
        for r in self.e.typed_reaction_rows[ME]: print("reaction", {k: v for k, v in r.items() if v not in (None, [], {}, 0, False, "")})
        print("buttons ", sorted({c.display_name for c in self.e.legal_candidates() if not c.display_name.startswith(("Move", "Jump"))}))
    def show(self, title):
        new, self.mark = self.e.events[self.mark:], len(self.e.events)
        if not self.loud: return
        print(f"== {title}: pool {self.pool()}, hp me {self.me.current_hp}+{self.me.temporary_hp} ally {self.ally.current_hp}+{self.ally.temporary_hp} foe {self.foe.current_hp}")
        for x in new:
            keep = {k: v for k, v in (x.payload or {}).items() if k in ("hp_damage", "damage_type", "total", "success", "resource_id", "amount", "condition_id", "text", "reason", "error", "name", "distance_ft", "healing", "bonus")}
            print("   ", x.event_type, (x.actor_id or "").split(".")[-1], "->", [t.split(".")[-1] for t in x.target_ids or ()], keep)
    def _strike(self, die, button="Unarmed Strike"):
        self.e.state.current_actor_id = ME; ready(self.e); script(self.e, [die]); use(self.e, button, FOE)
    def me_hits(self, button="Unarmed Strike"): self._strike(15, button); self.show("I hit")
    def me_misses(self): self.foe.armor_class = 40; self._strike(2); self.foe.armor_class = 10; self.show("I miss")
    def me_uses(self, name, target=None): self.e.state.current_actor_id = ME; ready(self.e); use(self.e, name, target); self.show("I use " + name)
    def player_uses(self, word):
        """A player holds this fighter and always picks these answers; what else there is stays on Auto."""
        for row in self.e.typed_reaction_rows[ME]:
            if word in row["feature_id"]: row["ask"] = True
        def decide(intent, checkpoint, reactor_id, source, context=None):
            if "window" not in (getattr(self.e, "_reaction_trigger", None) or {}): return None  # a choice within an ability
            asked = self.e._reaction_trigger["window"]["answers"]
            picks = tuple(one["usual"] for one in asked if word in one["feature_id"])
            return ReactionDecision(checkpoint=checkpoint, reactor_id=reactor_id, reaction_source_id=source, selection="USE" if picks else "DECLINE",
                                    option_ids=picks if source.startswith(QUESTION) else ())
        self.e.typed_ask_reactors, self.e._reaction_decision = frozenset({ME}), decide
    def foe_hits(self, damage=24, kind="SLASHING", who=ME, die=19, reach=5, source="test:attack", **more):
        self.me.reaction_available = True; self.e.state.current_actor_id = FOE; script(self.e, [die, 4])
        self.foe.action_available = False  # spent on this blow
        spec = {"attack_bonus": 40 if die > 2 else -40, "damage": DiceSpec(count=1, sides=4, modifier=damage - 4), "damage_type": kind, "reach_ft": reach, "source_definition_id": source, **more}
        i = self.e._active_intent = self._intent(FOE, who)
        hit = self.e._resolve_attack_spec(self.foe, self.e.state.actors[who], spec, i, source_definition_id=source, attack_index=1)
        if not hit: typed_reactions.on_attack_missed(self.e, self.foe, self.e.state.actors[who], spec, i)
        self.e._active_intent = None; self.show(f"foe attacks {who.split('.')[-1]} for {damage} {kind}" if die > 2 else "foe misses")
    def _intent(self, by, who): return ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=self.e.state.state_version, actor_id=by, target_ids=(who,))
    def foe_misses(self, who=ME): self.foe_hits(who=who, die=2)
    def _save(self, by, who, ability, success, condition, on_fail, source=None):
        self.me.reaction_available = True; self.e.state.current_actor_id = by
        self.e._active_intent = self._intent(by, who)  # a save is forced by somebody's action
        script(self.e, [20 if success else 1] * 2); force_save(self.e, who, ability, dc=15, typed=True, condition=condition, forcer=by, on_fail=on_fail)
        self.e._active_intent = None
        self.show(f"{who.split('.')[-1]} {'makes' if success else 'fails'} a {ability} save vs {condition or on_fail}")
    def save(self, who, ability, success=True, condition=None, on_fail=None): self._save(FOE, who, ability, success, condition, on_fail)
    def i_force_save(self, who, ability, success=False, condition=None, on_fail=None): self._save(ME, who, ability, success, condition, on_fail)
    def _give(self, who, effect):
        action = next(a for a in self.e.action_catalog.values() if a.owner_id == ME)
        t = self.e.state.actors[who]
        ctx = typed_executor.Context(self.e, self.me, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [t], t, {})
        typed_executor.run_effects(ctx, [effect])
    def heal(self, who, amount): self.e.state.actors[who].current_hp -= amount; self._give(who, {"type": "healing", "flat": amount, "applies_to": "target"}); self.show("I heal")
    def temp(self, who, amount): self._give(who, {"type": "temp_hp", "flat": amount, "applies_to": "target"}); self.show("I give temporary HP")
    def my_turn_ends(self): self.e._append_event("TURN_ENDED", "test", actor_id=ME, payload={}); self.show("my turn ends")
    def next_round(self):
        self.e.state.round_number += 1
        for who in self.e.state.actors.values():  # as each turn begins
            who.turn_flags = {key: value for key, value in who.turn_flags.items() if "_round_" in key or key.startswith("once_per_round:")}

def turns(f, *dice):
    """Everybody else's turn goes by, and it is mine again."""
    while True:
        script(f.e, list(dice) or [1] * 9)
        use(f.e, "End turn", None, actor_id=f.e.deciding_actor().entity_id)
        if f.e.deciding_actor().entity_id == ME:
            return


@contextmanager
def picking(*words):
    """While it runs, whoever is asked picks the option that holds one of these words (each once), else what the computer picks."""
    left, ask = list(words), needle.ask

    def answer(engine, intent, key, actor, kind, options, **kw):
        labels, chosen = kw.get("labels") or {}, []
        for word in list(left):
            fits = [option for option in options if word.lower() in str(labels.get(option, option)).lower() and option not in chosen]
            if fits and len(chosen) < int(kw.get("maximum") or 1):
                left.remove(word)
                chosen.append(fits[0])
        return chosen or ask(engine, intent, key, actor, kind, options, **kw)
    needle.ask = answer
    try:
        yield
    finally:
        needle.ask = ask


def foundation_fight_with(technique, *args, **kw):
    """A Fight whose user also knows one technique (None: just the Fight)."""
    global duel
    plain = duel
    duel = lambda mids, **more: plain([*mids, *([technique] if technique else [])], **more)
    try:
        return Fight(*args, **kw)
    finally:
        duel = plain

def pool_name(fid):
    return verified_foundation_records()[fid]["foundation_resource"].rsplit(" ", 1)[0]


def pool_size(fid):
    return int(verified_foundation_records()[fid]["foundation_resource"].rsplit("/", 1)[1])
