"""Read boundary for the imported Factory DM V0 CampaignController.

This adapter uses the imported controller contract and its public read
methods only. It neither imports/starts a model nor writes another campaign save. The host must authenticate subjects and serialize the
controller's reads and writes with one session lock.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any, Protocol

from .models import identifier, integer, require


class ControllerReader(Protocol):
    def campaign_id(self) -> str | None: ...
    def event_count(self) -> int: ...
    def state_digest(self) -> str: ...
    def view(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ControllerRevision:
    campaign_id: str
    event_count: int
    state_digest: str

    @classmethod
    def read(cls, controller: ControllerReader) -> ControllerRevision:
        campaign_id = controller.campaign_id()
        count = controller.event_count()
        digest = controller.state_digest()
        require(identifier(campaign_id) and integer(count, 1), "CONTROLLER_CAMPAIGN_REQUIRED")
        require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
                "INVALID_CONTROLLER_DIGEST")
        return cls(campaign_id, count, digest)


def read_player_state(controller: ControllerReader, actor_id: str, *,
                      controlled_actor_ids: frozenset[str],
                      expected: ControllerRevision | None = None) -> dict:
    """Produce an allowlisted view, with a revision suitable for intent binding.

    controlled_actor_ids must be resolved by host authentication, not supplied by
    a portal. A concurrent change is rejected; this check does not replace a
    session lock around a later validation/commit transaction.
    """
    require(identifier(actor_id) and actor_id in controlled_actor_ids, "ACCESS_DENIED")
    before = ControllerRevision.read(controller)
    require(expected is None or expected == before, "STALE_CONTROLLER_REVISION")
    view = controller.view()
    after = ControllerRevision.read(controller)
    require(before == after, "CONTROLLER_CHANGED_DURING_READ")
    require(isinstance(view, dict) and isinstance(view.get("campaign"), dict), "INVALID_CONTROLLER_VIEW")
    campaign = view["campaign"]
    require(campaign.get("campaign_id") == before.campaign_id, "CONTROLLER_CAMPAIGN_MISMATCH")
    clock = campaign.get("clock")
    require(isinstance(clock, dict) and integer(clock.get("tick")), "INVALID_CONTROLLER_CLOCK")
    characters = view.get("characters")
    require(isinstance(characters, list) and all(isinstance(c, dict) for c in characters), "INVALID_CONTROLLER_CHARACTERS")
    matches = [c for c in characters if c.get("character_id") == actor_id]
    require(len(matches) == 1, "CONTROLLER_ACTOR_NOT_FOUND")
    character = matches[0]
    require(identifier(character.get("name")) and identifier(character.get("location_id")), "INVALID_CONTROLLER_CHARACTER")
    resources = character.get("resources")
    statuses = character.get("statuses")
    require(isinstance(resources, list) and isinstance(statuses, list), "INVALID_CONTROLLER_CHARACTER")
    resource_view = []
    for resource in resources:
        require(isinstance(resource, dict) and identifier(resource.get("name"))
                and integer(resource.get("maximum")) and integer(resource.get("current"), 0, resource["maximum"]),
                "INVALID_CONTROLLER_RESOURCE")
        resource_view.append({key: resource[key] for key in ("name", "current", "maximum")})
    status_view = []
    for status in statuses:
        require(isinstance(status, dict) and identifier(status.get("status_id"))
                and integer(status.get("duration")), "INVALID_CONTROLLER_STATUS")
        # V0 supplies an opaque identifier and duration, not a sourced D&D effect.
        status_view.append({"status_id": status["status_id"], "duration": status["duration"]})
    facts = view.get("world_facts")
    require(isinstance(facts, list) and all(isinstance(f, dict) for f in facts), "INVALID_CONTROLLER_FACTS")
    visible_facts = []
    for fact in facts:
        if fact.get("public") is True and fact.get("subject_id") in (actor_id, character["location_id"]):
            require(all(isinstance(fact.get(k), str) for k in ("fact_id", "predicate", "value")), "INVALID_CONTROLLER_FACT")
            visible_facts.append({k: fact[k] for k in ("fact_id", "predicate", "value")})
    return {
        "revision": asdict(before),
        "clock": {"controller_tick": clock["tick"], "elapsed_minutes": None},
        "character": {"character_id": actor_id, "name": character["name"],
                      "location_id": character["location_id"], "resources": resource_view, "statuses": status_view},
        "public_facts_here": visible_facts,
        "mechanics_mapping_required": ["elapsed_time", "hit_dice", "path_recovery", "sourced_conditions", "inventory"],
    }
