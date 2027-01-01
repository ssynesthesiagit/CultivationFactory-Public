from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict, StrictInt, StrictBool
from combat.limits import MAX_FIGHTERS_PER_SIDE


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OwnerItemSpecRequest(StrictModel):
    """An item the owner makes on the Items tab."""

    kind: str = Field(pattern="^(weapon|armour|wondrous|consumable)$")
    chassis_id: str | None = Field(default=None, max_length=200)
    grade: str | None = Field(default=None, max_length=40)
    material_id: str | None = Field(default=None, max_length=200)
    enchantment_ids: list[str] = Field(default_factory=list, max_length=12)
    enhancement_ids: list[str] = Field(default_factory=list, max_length=12)
    item_name: str | None = Field(default=None, max_length=200)
    custom_id: str | None = Field(default=None, max_length=80)
    name: str | None = Field(default=None, max_length=200)


class CustomItemsImportRequest(StrictModel):
    """Custom wondrous items or consumables: made on the Items tab or imported (e.g. written by an AI GM)."""

    items: list[dict[str, Any]] = Field(min_length=1, max_length=100)
    source: str = Field(default="owner", max_length=40)


class OwnerItemChoicesRequest(StrictModel):
    kind: str = Field(pattern="^(weapon|armour)$")
    chassis_id: str = Field(min_length=1, max_length=200)
    grade: str = Field(min_length=1, max_length=40)
    material_id: str | None = Field(default=None, max_length=200)
    chosen_ids: list[str] = Field(default_factory=list, max_length=12)


class CombatCreatureRequest(StrictModel):
    """A creature of the bestiary for a fight (creatures/beast.py build)."""

    animal: str
    great: str | None = None
    adult: bool = False
    template: str | None = None
    core: str = "base"
    divine: str | None = None
    cl: int = 0
    name: str | None = None


class CombatFactoryMatchRequest(StrictModel):
    """A test fight with finished Factory characters."""

    project_ids: list[str] = Field(min_length=1, max_length=MAX_FIGHTERS_PER_SIDE)
    opponent_actor_ids: list[str] | None = Field(default=None, max_length=MAX_FIGHTERS_PER_SIDE)
    neutral_actor_ids: list[str] | None = None
    who_plays: dict[str, str] | None = None
    defer_seats: bool = False
    control_modes: dict[str, str] | None = None
    match_seed: str | None = Field(default=None, max_length=200)
    display_name: str | None = Field(default=None, max_length=240)
    arena_id: str | None = Field(default=None, max_length=200)
    # Buffs each fighter cast before the fight, by actor or project id; a fighter left out gets the
    # AI's best two (combat/prefight.py).
    prefight: dict[str, list[str]] | None = None
    fight_rules: list[str] = Field(default_factory=list)
    trial: dict | None = None
    surprised: list[str] | None = None  # the actor ids of the fighters taken by Surprise (combat/fight_setup.py)
    computer_skill: dict[str, int] | None = None  # how well the computer plays a fighter, 1 to 5, by actor id
    computer_players: dict[str, str] | None = None  # and which computer player: daoheart, tactics or mixed (combat/computer_players.py)
    light: str | None = None  # the hour it is fought at, day, dawn, dusk, moonlight or night, in place of the map's own (combat/lighting.py)


class CombatFactoryLineupRequest(StrictModel):
    """The fighters now on the setup page, first team first."""

    project_ids: list[str] = Field(min_length=1, max_length=2 * MAX_FIGHTERS_PER_SIDE)
    who_plays: str | None = None


class CombatControllerModeRequest(StrictModel):
    actor_id: str = Field(min_length=1, max_length=240)
    controller_mode: str = Field(pattern="^(MANUAL|SUGGESTED|LOCAL_AUTO)$")


# Tabletop: human-played combat on a MapTool-style table.
class TabletopSettingsRequest(StrictModel):
    sources: list[str] = Field(min_length=1, max_length=64)
    actor_id: str = Field(default="", max_length=240)
    request_id: str = Field(default="", max_length=80)


class TabletopSeatRequest(StrictModel):
    actor_id: str = Field(min_length=1, max_length=240)
    control: str = Field(pattern="^(MANUAL|AI|MODEL)$")
    provider_id: str | None = Field(default=None, min_length=1, max_length=80)
    style: str | None = Field(default=None, pattern="^(choices|full)$")


class TabletopCompositionRequest(StrictModel):
    actor_id: str = Field(min_length=1, max_length=240)
    decision_id: str = Field(min_length=1, max_length=240)
    state_version: int = Field(ge=0)
    sources: list[str] = Field(min_length=1, max_length=64)
    source_definition_id: str = Field(min_length=1, max_length=240)
    request_id: str = Field(pattern="^[a-zA-Z0-9_-]{1,80}$")


class TabletopMenuRead(StrictModel):
    """The arguments of the client's own table read (GET .../state), repeated so a free choice answers with that state."""
    fog: StrictBool = False
    fog_view: str | None = Field(default=None, max_length=40)
    fog_actor_ids: list[str] = Field(default_factory=list, max_length=64)
    compact: StrictBool = False
    menu: StrictBool = True  # false: the answer shows the committed table, and the client reads the menu afterwards


class TabletopCandidateRequest(StrictModel):
    candidate_id: str = Field(min_length=1, max_length=120)
    decision_id: str = Field(min_length=1, max_length=240)
    state_version: int = Field(ge=0)


class TabletopCancelRequest(TabletopCandidateRequest):
    pending_id: str


class TabletopActRequest(TabletopCandidateRequest):
    source: str
    destination: dict[str, StrictInt] | None = None
    after: int = Field(default=0, ge=0)
    # Repeat explicit action selections unchanged when answering a saved Ask me prompt.
    option_ids: list[str] | None = None
    composition: TabletopCompositionRequest | None = None
    # Answers to the Ask me reaction prompts this action raised so far: ReactionDecision rows.
    reactions: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    # A question comes back without reserving the action, so the player can still cancel it.
    gather: StrictBool = False
    # The committed state is read as the client's own state read would be, so only the eyes it shows are worked out.
    # A free choice (an Options-panel setting) asks for the menu too and updates it in place without a second read.
    menu_read: TabletopMenuRead | None = None


class TabletopSideRequest(StrictModel):
    actor_id: str
    team_id: str


class TabletopPlaybackRequest(StrictModel):
    paused: StrictBool


class TabletopDestinationRequest(StrictModel):
    decision_id: str = Field(min_length=1, max_length=240)
    state_version: int = Field(ge=0)
    actor_id: str = Field(min_length=1, max_length=240)
    destination: dict[str, StrictInt]
    # Native material routes publish additional modes (for example swim).
    # The engine validates ownership and exact-path legality, as for route previews.
    movement_mode: str = 'walk'


class TabletopRoutePreviewRequest(StrictModel):
    decision_id: str = Field(min_length=1, max_length=240)
    state_version: int = Field(ge=0)
    actor_id: str = Field(min_length=1, max_length=240)
    waypoints: list[dict[str, StrictInt]] = Field(min_length=2, max_length=1000)
    movement_mode: str = 'walk'


class TabletopRouteCommitRequest(TabletopRoutePreviewRequest):
    candidate_id: str = Field(min_length=1, max_length=120)
    after: int = Field(default=0, ge=0)
    reactions: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    menu_read: TabletopMenuRead | None = None


class TabletopStepRequest(StrictModel):
    after: int = Field(default=0, ge=0)
    reactions: list[dict[str, Any]] = Field(default_factory=list, max_length=40)
    decision_id: str | None = Field(default=None, min_length=1, max_length=240)
    state_version: int | None = Field(default=None, ge=0)


class TabletopMapRequest(StrictModel):
    map: dict[str, Any]


class TabletopTeamPresetRequest(StrictModel):
    preset: dict[str, Any]


class TabletopButtonsRequest(StrictModel):
    buttons: list[dict[str, Any]] = Field(default_factory=list, max_length=60)
    layout: dict[str, Any] = Field(default_factory=dict)


class TabletopNameRequest(StrictModel):
    """The name a finished character goes by at the table; empty restores the sheet's own."""

    display_name: str | None = Field(default=None, max_length=80)


class TabletopAbilityRequest(StrictModel):
    """An ability-score change at the table: reason gm_respec (all six scores, point-buy) or level_increase (deltas at CL 4+)."""

    reason: str = Field(pattern="^(gm_respec|level_increase)$")
    changes: dict[str, int] = Field(min_length=1, max_length=6)
    cl: int = Field(ge=1, le=40)
    note: str = Field(default="", max_length=240)
    gm: bool = False


class TabletopNoteRequest(StrictModel):
    """A new note; its identity is always generated by the server."""

    text: str = Field(default="", max_length=20 * 1024)


class TabletopNoteChangeRequest(StrictModel):
    """Edit, delete or restore one note by id."""

    id: str = Field(min_length=1, max_length=32)
    text: str = Field(default="", max_length=20 * 1024)


class TabletopMethodRequest(StrictModel):
    """A completed campaign opportunity, not a combat/daily loadout switch."""
    method_id: str = Field(min_length=1, max_length=100)
    source: str = Field(default="", pattern="^(|teacher|scripture|inheritance|sect permission|ruin|item|failure route|gm)$")
    note: str = Field(default="", max_length=500)
    opportunity: str = Field(default="", max_length=100)
    completed: bool = False
    gm: bool = False
    save: bool = False


class TabletopFeaturePicksRequest(StrictModel):
    """Build picks for owned features that have none recorded (option ids only; the server checks them)."""

    picks: dict[str, str] = Field(default_factory=dict, max_length=40)


class TabletopAdvanceRequest(StrictModel):
    """Learn an Aspect or talent at the table; ``gm`` adds it past the rules, marked as a GM grant."""

    kind: str = Field(pattern="^(aspect|talent|forged|feature)$")
    record_id: str = Field(min_length=1, max_length=200)
    gm: bool = False
    feature_choices: dict[str, str] = Field(default_factory=dict)
    source: str = Field(default="campaign", pattern="^(campaign|manual|jade tablet)$")


class TabletopAdvanceRemoveRequest(StrictModel):
    """Remove a recorded gain; adding abilities uses its separate validated route."""

    kind: str = Field(pattern="^(aspect|talent|forged|ability|insight|feature|acquisition)$")
    record_id: str = Field(min_length=1, max_length=200)


class TabletopInsightRequest(StrictModel):
    record_id: str = Field(min_length=1, max_length=200)
    note: str = Field(default="From play", min_length=1, max_length=240)
    choice: str = Field(default="", max_length=240)


class TabletopImmortalArtRequest(StrictModel):
    """Ask for good Arts (``job``: only for this), look at one ``design``, or keep these ``designs`` as the character's Arts."""

    design: dict[str, Any] | None = None  # the record of creation/immortal.py
    job: str = ""
    designs: list[dict[str, Any]] | None = None


class TabletopForgeRequest(StrictModel):
    design: dict[str, Any] | None = None  # the record of creation/forging.py; none asks for suggestions
    job: str = ""
    gm: bool = False
    save: bool = False
    source: str = Field(default="campaign", pattern="^(campaign|manual|jade tablet)$")


class TabletopTokenRequest(StrictModel):
    """A circle token the sheet cropped: a PNG as base64 (a data URL is accepted)."""

    data_base64: str = Field(min_length=16, max_length=18_000_000)
    circle: dict[str, float] | None = None  # where the token's circle sat on the picture: {x, y, r} as fractions of its width


class TabletopTokenGenerateRequest(StrictModel):
    """Make a portrait with the owner's local Anima Studio: their own words for the look, and an optional seed."""

    look: str | None = Field(default=None, max_length=500)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    framing: str = Field(default="portrait", pattern="^(portrait|upper|full)$")


class TabletopAttunementRequest(StrictModel):
    """The treasures a character is attuned to, by the keys the sheet's Items tab lists; null returns
    to the creation plan."""

    attuned: list[str] | None = Field(default=None, max_length=20)


class TabletopEquipmentRequest(StrictModel):
    """Items the character leaves behind for its fights, by the keys the sheet lists."""

    left_behind: list[str] = Field(default_factory=list, max_length=200)


class TabletopSummonsRequest(StrictModel):
    """How many of each summoned creature a character brings, a Tamer's beasts and a Rider's mount ("" = on foot)."""

    counts: dict[str, int] = Field(default_factory=dict)
    beasts: list[str] | None = Field(default=None, max_length=10)
    mount: str | None = None


class TabletopReactionsRequest(StrictModel):
    """Which reactions a character uses, most important first, and which never;
    mode "auto" lets combat decide. ``hold`` is the first version's single held reaction."""

    mode: Literal["auto", "custom", "ask"] = "auto"
    order: list[str] = Field(default_factory=list, max_length=60)
    off: list[str] = Field(default_factory=list, max_length=60)
    hold: str | None = Field(default=None, max_length=240)
    # A "Choose one" reaction's picked option, by reaction id; kept in either mode.
    options: dict[str, int] = Field(default_factory=dict)


class TabletopPoweringRequest(StrictModel):
    """Which Path pool pays each choosable ability: action id -> pool name."""

    choices: dict[str, str] = Field(default_factory=dict, max_length=200)
