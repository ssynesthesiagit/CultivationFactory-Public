"""Persisted, optional diplomacy data shared by engine and controller contexts."""
from typing import Literal

from pydantic import Field, model_validator

from .models import StrictModel

Relation = Literal['ALLY', 'ENEMY', 'NEUTRAL']
Opposition = Literal['GENUINE', 'STAGED', 'UNKNOWN']
NEUTRAL_TEAM = 'team:neutral'
# The sides of a fight: what the table calls each and which of its colours it wears.
SIDES = {'team:factory': ('Your characters', 0), 'team:opponents': ('Opponents', 1), NEUTRAL_TEAM: ('Neutral', 2)}


def side(team_id: str) -> tuple[str, int]:
    """Its name and colour; a creature that has broken loose is a side of its own."""
    return SIDES.get(team_id, ('Against everybody', 3))


def opposed(a, b) -> bool:
    """Whether two creatures are on opposing sides; somebody neutral is on nobody's side."""
    return a.team_id != b.team_id and NEUTRAL_TEAM not in (a.team_id, b.team_id)


ALLY, ENEMY, NEUTRAL = 'ALLY', 'ENEMY', 'NEUTRAL'


def relation(engine, a, b):
    """Return ALLY, ENEMY or NEUTRAL without mutating or caching fight state."""
    if a.entity_id == b.entity_id:
        return ALLY
    state = getattr(engine, 'state', engine)
    actors = getattr(state, 'actors', None)
    if isinstance(actors, dict) and a.entity_id in actors:  # the fight itself; the computer player's view of it carries no rules
        for held in actors[a.entity_id].conditions.values():  # a deluded creature's own view: the rule "mistakes" {creature id: "ENEMY"}; "source" is whoever deluded it
            if views := ((held.data or {}).get("rule") or {}).get("mistakes"):
                if mistaken := views.get(b.entity_id) or held.source_actor_id == b.entity_id and views.get("source"):
                    return mistaken
    table = getattr(state, 'relations', None)
    if table is not None:
        left, right = sorted((a.entity_id, b.entity_id))
        value = table.actors.get(left, {}).get(right)
        if value is not None:
            return value
        left, right = sorted((a.team_id, b.team_id))
        value = table.teams.get(left, {}).get(right)
        if value is not None:
            return value
    if NEUTRAL_TEAM in (a.team_id, b.team_id):
        return NEUTRAL
    return ALLY if a.team_id == b.team_id else ENEMY


def is_foe(engine, viewer, other) -> bool:
    return relation(engine, viewer, other) == ENEMY


def is_friend(engine, viewer, other) -> bool:
    return relation(engine, viewer, other) == ALLY


class Relations(StrictModel):
    # Symmetric pairs, stored once with the smaller identifier first.
    teams: dict[str, dict[str, Relation]] = Field(default_factory=dict)
    actors: dict[str, dict[str, Relation]] = Field(default_factory=dict)
    # Owner/GM scene evidence, independent of team or diplomatic allegiance.
    opposition: dict[str, dict[str, Opposition]] = Field(default_factory=dict, exclude_if=lambda value: not value)

    @model_validator(mode='after')
    def canonical_pairs(self):
        for table in (self.teams, self.actors, self.opposition):
            if any(not left or not right or left >= right for left, row in table.items() for right in row):
                raise ValueError('Relation pairs must have distinct, sorted identifiers.')
        return self


class RelationChange(StrictModel):
    kind: Literal['TEAM_RELATION', 'ACTOR_RELATION', 'ACTOR_SIDE', 'SCENE_OPPOSITION']
    subject: str = Field(min_length=1, max_length=200)
    other: str = Field(min_length=1, max_length=200)
    relation: Relation | None = None
    opposition: Opposition | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode='after')
    def complete_change(self):
        if self.kind == 'SCENE_OPPOSITION':
            if self.opposition is None or self.relation is not None or self.subject == self.other:
                raise ValueError('Scene opposition needs two different creatures and GENUINE, STAGED or UNKNOWN evidence.')
            return self
        if self.opposition is not None:
            raise ValueError('Only a scene opposition command accepts opposition evidence.')
        if (self.kind == 'ACTOR_SIDE') != (self.relation is None):
            raise ValueError('A relation change needs a relation; a side change needs only a team.')
        if self.kind != 'ACTOR_SIDE' and self.subject == self.other:
            raise ValueError('Choose two different actors or teams.')
        return self
