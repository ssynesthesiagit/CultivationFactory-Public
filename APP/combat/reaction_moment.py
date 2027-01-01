"""One moment, one question: which answers a moment allows, which of them are used, and what they then do.

A family of answers is a generator over a :class:`Moment`. It checks each row against the fight as it stands and yields an
:class:`Answer` for a row that may be used now. What it gets back says whether the row is used; only then does it roll, pay
and take effect. So the same code says what is possible (:meth:`Moment.possible`: nothing yielded is used) and does it
(:meth:`Moment.run`). Nothing may be rolled, paid or recorded before the yield.

:meth:`Moment._decide` is the one place that says yes or no. A mandatory free trigger happens. A fighter whose answers are
all on Auto, and any fighter of the computer, leaves the choice to :func:`judge`. Otherwise the player gets everything the
moment allows that fighter in one question. After an answer the families go on with the changed numbers, so a pick that no
longer fits is never reached and costs nothing.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .reaction_plan import for_chooser, off, player_decision, quiet

QUESTION = "choice:reaction.answers"  # with the family that asks, so that two questions of one moment stay apart


@dataclass(slots=True)
class Answer:
    row: dict[str, Any]
    reactor: Any
    waits: Callable[[], bool] | None = None  # Auto: as things stand it would not help, or is not worth it
    choose: dict[str, str] | None = None     # a choice that belongs to the answer: id to label
    usual: str = ""                          # the one of them a fighter on Auto takes
    settled: bool = False                    # nobody's choice, or already paid for with an earlier blow: it just happens
    name: str = ""                           # where the row's own name does not say enough
    does: str = ""                           # what it does now, where the rules text does not say it

    @property
    def key(self) -> str:
        """Rows of one ability under one name are parts of one answer: shown once, and used together."""
        source, name = self.row.get("consent_source_id") or self.row["feature_id"], self.row.get("name")
        return source.removeprefix("reaction:typed.") + (f":{name}" if name else "") + (":free" if self.row.get("free") else "")


def offer(ctx: Any, reactor: Any, checkpoint: str, *, does: str = "", choose: dict[str, str] | None = None, costs: Any = ()) -> Any:
    """An ability lets ``reactor`` spend its Reaction on something: what it does with it (True, or one of ``choose``), or False."""
    row = {"feature_id": ctx.source, "name": ctx.action.display_name, "costs": costs}
    return lend(ctx.engine, reactor, checkpoint, row, {"actor_id": ctx.actor.entity_id, "source_id": ctx.source}, ctx.intent, does=does, choose=choose)


def lend(engine: Any, reactor: Any, checkpoint: str, row: dict[str, Any], event: dict[str, Any], intent: Any, *, does: str = "",
         choose: dict[str, str] | None = None, title: str = "") -> Any:
    """The same for what no action in progress offers."""
    row = for_chooser(engine, reactor, {"block": "generic", **row})
    return Moment(engine, checkpoint, _offer_answers, {**event, "target_id": reactor.entity_id},
                  intent=intent, title=title, answer=Answer(row, reactor, choose=choose, usual=next(iter(choose or ()), ""), does=does)).run()


def _offer_answers(m: Any) -> Any:
    from .typed_reactions import can_react

    answer = m.answer
    return can_react(m.engine, answer.reactor, answer.row) and not off(m.engine, answer.reactor.entity_id, answer.row) and (yield answer)


def roll_store(engine: Any) -> dict:
    """Where the picks of everything about the d20 now being rolled wait: its own frame."""
    frames = getattr(engine, "_d20_scopes", ())
    return frames[-1].setdefault("picks", {}) if frames else {}


def judge(engine: Any, reactor: Any, answers: Any, event: dict[str, Any]) -> Answer | None:
    """The one of the possible ``answers`` that Auto spends the Reaction on, or None to keep it (combat/reaction_worth.py). A
    readied act and what an ability lends are used. ``event`` says what happened: actor_id, target_id and damage_amount."""
    from .prepared_actions import READY
    from .reaction_worth import choose

    answers = [a for a in answers if not (a.waits and a.waits()) and not _saved_for_later(engine, reactor, a.row)]
    sure = next((a for a in answers if a.row["feature_id"] == READY or a.row["block"] == "generic" and "kind" not in a.row), None)
    if sure or not answers:
        return sure
    row = choose(engine, reactor, [a.row for a in answers], event)
    return next((a for a in answers if a.row is row), None)


def _saved_for_later(engine: Any, reactor: Any, row: dict[str, Any]) -> bool:
    """What only a long rest brings back is kept for a harder fight of the day, unless it keeps its owner standing."""
    from .ai_tactics import long_rest

    if not getattr(engine, "more_fights", False) or not long_rest(row) or any(
            isinstance(effect, dict) and effect.get("type") == "hold_at_1hp" for effect in row.get("effects") or []):
        return False
    from .ai_worth import saving
    from .knowledge_policy import roster
    from .relations import ALLY, ENEMY, relation
    from .target_knowledge import located

    known = [a for a in roster(engine, reactor) if a.active and a.current_hp > 0]
    friends = {a.entity_id: a for a in known if relation(engine, reactor, a) == ALLY}
    life = {a.entity_id: (a.current_hp + a.temporary_hp,) for a in known
            if relation(engine, reactor, a) == ENEMY and located(engine, reactor, engine.state.actors[a.entity_id])}
    return bool(saving({"more_fights": engine.more_fights}, reactor, life, friends))


class Moment:
    """``answers`` is the generator function of everything that can answer here; it reads and changes the facts given as
    keywords (attacker, target, total, pending ...). ``store`` belongs to the blow: what a player picked in an earlier
    question for this checkpoint waits there. ``ahead``: the later checkpoints of the same blow that this question covers."""

    def __init__(self, engine: Any, checkpoint: str, answers: Callable[["Moment"], Any], event: dict[str, Any], *,
                 store: dict | None = None, ahead: Callable[["Moment"], list["Moment"]] | None = None,
                 later: Callable[["Moment", Any], list[str]] | None = None, **facts: Any) -> None:
        self.engine, self.checkpoint, self.answers, self.event, self.ahead, self.later = engine, checkpoint, answers, event, ahead, later
        # (fighter, answer) -> True or the choice made with it; "auto" leaves it to Auto and None says the player passed
        self.picks: dict[tuple[str, str], Any] = ({} if store is None else store).setdefault(answers.__name__, {})
        self.taken: set[tuple[str, str]] = set()  # the picks that had their turn
        self.opened: dict[str, dict] = {}         # answer -> the store with the picks for what it opens, see _opens
        self.best: dict[str, str | None] = {}
        self.closing = False
        self.__dict__.update(facts)

    def run(self) -> Any:
        flow, used, engine = self.answers(self), None, self.engine
        outer = getattr(engine, "_opened_picks", {})
        try:
            while True:
                answer = flow.send(used)  # the one before has done all it does
                engine._opened_picks = outer
                if used := self._decide(answer):
                    engine._opened_picks = self.opened.get(answer.key, {})
        except StopIteration as done:
            return done.value
        finally:
            flow.close()
            engine._opened_picks = outer

    def possible(self, reactor: Any) -> Any:
        """What ``reactor`` could answer with as things stand."""
        flow = self.answers(self)
        try:
            for answer in flow:
                if answer.reactor is reactor and not answer.settled:
                    yield answer
        finally:
            flow.close()

    def left(self, reactor: Any = None) -> bool:
        """Whether a player (or the one holding ``reactor``) picked something that has not had its turn yet."""
        return any(pick and pick != "auto" and key not in self.taken and (reactor is None or key[0] == reactor.entity_id)
                   for key, pick in self.picks.items())

    def more(self) -> bool:
        """An answer has settled the matter: only what a player picked besides still has its turn. Whether there is any."""
        self.closing = True
        return self.left()

    def about(self) -> dict[str, Any]:
        """What happened, with the damage as it stands now."""
        return {**self.event, "damage_amount": self.pending} if hasattr(self, "pending") else self.event

    def _decide(self, answer: Answer) -> Any:
        """False, or what the answer is used with: True, or the choice that belongs to it."""
        if answer.settled:
            return True
        used = self._use(answer)
        if used and (prices := answer.row.get("prices")):
            answer.row["pay_hp"] = (used if used in prices else _usual_price(answer.row)) == "blood"
        return used

    def _use(self, answer: Answer) -> Any:
        from .typed_reactions import _uses_reaction

        reactor, row = answer.reactor, answer.row
        if player_decision(row) and reactor.entity_id in (getattr(self.engine, "typed_ask_reactors", None) or ()):
            key = (reactor.entity_id, answer.key)
            if key not in self.picks and not self.closing:
                self._gather(reactor)
            if (pick := self.picks.get(key)) != "auto":
                self.taken.add(key)
                return pick or False
        if self.closing:
            return False
        if not _uses_reaction(row):
            return not (answer.waits and answer.waits()) and (answer.usual or True)
        if reactor.entity_id not in self.best:
            chosen = judge(self.engine, reactor, (a for a in self.possible(reactor) if _uses_reaction(a.row)), self.about())
            self.best[reactor.entity_id] = chosen and chosen.key
        if self.best[reactor.entity_id] != answer.key:
            return False
        self.best.clear()  # things stand differently after an answer
        return answer.usual or True

    def _gather(self, reactor: Any) -> None:
        """Everything the moment allows this fighter, as one question; its picks are kept until their turn comes. An answer is
        read while its family stands still at it."""
        from .typed_reactions import _asking, _uses_reaction

        found, parts, asked, later, blocked = {}, [], None, [], {}
        covers, passed, opened = [self, *(self.ahead(self) if self.ahead else ())], quiet(self.engine, reactor), {}

        def take(moment: Moment, answer: Answer) -> bool:
            """List the answer; whether the player decides about it now."""
            if not player_decision(answer.row) or (reactor.entity_id, answer.key) in moment.picks:
                return False
            if answer.row["feature_id"] in passed:
                moment.picks[reactor.entity_id, answer.key] = None
                return False
            if why := held_up.get((answer.reactor.entity_id, answer.row["feature_id"], answer.row.get("name"))):
                blocked[answer.name or str(answer.row.get("name") or answer.row["feature_id"])] = why
                return False
            if (id(moment.picks), answer.key) not in found:
                ready = not _asking(self.engine, reactor, answer.row) and not _uses_reaction(answer.row)
                found[id(moment.picks), answer.key] = moment, _shown(moment, answer, ready=ready)
            return True

        held_up = self.engine._held_up = {}
        for moment in covers:
            for answer in moment.possible(reactor):
                if take(moment, answer):
                    parts.append((moment, answer))
                    if _asking(self.engine, reactor, answer.row):
                        asked = "reaction" if _uses_reaction(answer.row) else asked or "free"
        if asked:
            for moment, answer in parts:
                for after in _opens(moment, answer, opened):
                    moment.opened[answer.key] = opened
                    opens = found[id(moment.picks), answer.key][1]["opens"]
                    opens += [more.key for more in after.possible(reactor) if take(after, more) and more.key not in opens]
        self.engine._held_up = None
        if asked:
            later = [name for moment in covers if moment.later for name in moment.later(moment, reactor)]
        if asked == "free":  # the Reaction itself is on Auto
            best = judge(self.engine, reactor, (a for a in self.possible(reactor) if _uses_reaction(a.row)), self.about())
            for _moment, shown in found.values():
                shown["ready"] = shown["ready"] or best is not None and shown["id"] == best.key
        picked = _ask(self, reactor, [shown for _moment, shown in found.values()], later=list(dict.fromkeys(later)), blocked=list(blocked.items())) if asked else None
        for moment, shown in found.values():
            moment.picks[reactor.entity_id, shown["id"]] = "auto" if picked is None else picked.get(shown["id"])


def _opens(moment: Moment, answer: Answer, store: dict) -> list[Moment]:
    """What using ``answer`` opens, which therefore belongs to the same question: what answers the mark it spends, and what
    more can be bought with it. The picks wait in ``store`` until the answer gets there."""
    from .effect_kinds import extras
    from .typed_executor import bears_mark
    from .typed_reactions import _event_moment

    engine, row, me = moment.engine, answer.row, answer.reactor
    effects = [effect for effect in row.get("effects") or () if isinstance(effect, dict)]
    opened = [Moment(engine, moment.checkpoint, _extra_answers, moment.event, store=store, rows=rows, owner=me)] if (rows := extras(engine, me, row, effects)) else []
    mark = row.get("spend_mark") or next((effect["mark"] for effect in effects if effect.get("type") == "spend_mark"), None)
    bearer = mark and next((who for key in ("actor_id", "target_id") if (who := engine.state.actors.get(moment.event.get(key)))
                            and bears_mark(who, me.entity_id, mark)), None)
    if bearer:
        opened.append(_event_moment(engine, {"kind": "spend_mark", "actor": me, "subject": bearer, "mark": mark, "amount": 1,
                                             "source_id": row["feature_id"]}, store))
    return opened


def _extra_answers(m: Any) -> Any:
    from .decision_text import costs_text

    for row in m.rows:
        ways = {key: costs_text(way) for key, way in row["ways"].items()} if len(row["ways"]) > 1 else None
        yield Answer(row, m.owner, choose=ways, usual=next(iter(ways or ()), ""))


def _usual_price(row: dict[str, Any]) -> str:
    """How a fighter on Auto pays for an answer that can be paid in two ways."""
    return "blood" if row.get("kind") == "own_hit" or "points" not in row["prices"] else "points"


def _ask(moment: Moment, reactor: Any, answers: list[dict[str, Any]], **rest: Any) -> dict[str, Any]:
    """The player's picks: answer to True, or to the choice made with it. One plain answer is a question of Use or Pass."""
    from . import reaction_words
    from .reaction_trigger import trigger_scope
    from .typed_reactions import ask_key

    engine = moment.engine
    intent = getattr(moment, "intent", None) or getattr(engine, "_active_intent", None)
    if intent is None:
        return {}
    window = {**reaction_words.window(moment, reactor), "answers": answers, **rest, "turn": reactor.turns_started}
    checkpoint = ask_key(moment.checkpoint, engine)
    does = {"display_rules": answers[0]["does"]} if len(answers) == 1 and answers[0]["does"] else {}
    with trigger_scope(engine, moment.checkpoint, **moment.about(), window=window, **does):
        if len(answers) == 1 and len(answers[0]["options"]) == 1:
            decision = engine._reaction_decision(intent, checkpoint, reactor.entity_id, answers[0]["asks"])
            return _picked([answers[0]["usual"]] if decision is not None and decision.selection == "USE" else [])
        alone = {"name": answers[0]["name"], "feature_id": answers[0]["feature_id"]} if len(answers) == 1 else {"name": "Reactions"}
        labels = {option["id"]: option["label"] for one in answers for option in one["options"]}
        decision = engine._reaction_decision(intent, checkpoint, reactor.entity_id, f"{QUESTION}:{moment.answers.__name__}", context={
            **engine._reaction_trigger, "needle_options": list(labels), "labels": labels, "minimum": 1, "maximum": len(answers),
            "allow_decline": True, "automatic": False, "preferred": [one["usual"] for one in answers if one["ready"]],
            **alone})
    return _picked(decision.option_ids if decision is not None and decision.selection == "USE" else [])


def _picked(options: Any) -> dict[str, Any]:
    return {key: choice or True for key, _bar, choice in (option.partition("|") for option in options)}


def _shown(moment: Moment, answer: Answer, *, ready: bool) -> dict[str, Any]:
    """An answer as the question names it."""
    from . import reaction_words
    from .typed_reactions import _uses_reaction

    row = answer.row
    price, name = reaction_words.price(row), answer.name or str(row.get("name") or row["feature_id"])
    choose, usual = answer.choose, answer.usual
    if row.get("prices"):
        choose, usual = row["prices"], _usual_price(row)
    options = [{"id": answer.key, "label": name + (f" ({price})" if price else "")}] if not choose else [
        {"id": f"{answer.key}|{choice}", "label": f"{name}: {label}", "short": label,
         **({"price": label} if row["block"] == "damage_soak" or row.get("prices") or row.get("ways") else {})} for choice, label in choose.items()]
    return {"id": answer.key, "asks": row.get("consent_source_id") or f"reaction:typed.{row['feature_id']}", "feature_id": row["feature_id"],
            "name": name, "does": reaction_words.does(moment, answer), "price": price, "takes_reaction": _uses_reaction(row), "ready": ready,
            "if_needed": getattr(moment, "if_needed", False),
            "held": answer.reactor.resources.get(row["resource_id"], 0) if row["block"] == "damage_soak" else None, "opens": [], "options": options, "usual": f"{answer.key}|{usual}" if choose else answer.key}
