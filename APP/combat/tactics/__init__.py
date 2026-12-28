"""Tactics, the commander: at every decision it plans the whole turn anew from what the fighter knows. The rules engine alone admits and commits actions."""
from __future__ import annotations

from ..computer_players import HIGHEST
from ..gate2_runtime_models import LegalCandidate
from ..gate4_controller import LocalDeterministicController
from ..relations import ordinary_turn
from .planner import Turn


class TacticsController(LocalDeterministicController):
    controller_id = "controller:tianxia.tactics"
    controller_version = "1.1.0"

    def choose_primary_action(self, ctx, skill=HIGHEST):
        if not ctx.tactics.get("actions") or ctx.tactics.get("instinct") or ctx.bystander or not ordinary_turn(ctx.legal_candidates):
            return super().choose_primary_action(ctx)
        # Weapons a free hand could draw: the plain computer never changes a ready weapon, so they come beside the legal list.
        spare = tuple(LegalCandidate.model_validate(row) for row in ctx.tactics.get("spare_draws", ())
                      if ctx.tactics["actions"].get(row["source_definition_id"], {}).get("draw"))
        ctx = ctx.model_copy(update={"legal_candidates": ctx.legal_candidates + spare})
        return self._primary_choice(ctx, planner=Turn(ctx, skill))
