from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from .diagnostics import RecoveryDisposition, error
from .gate4_models import LocalControllerPolicy


FALLBACK_FILENAME = "generic_fallback_policy.json"


class PolicyLibrary:
    def __init__(self, source_root: Path, *, actor_policy: Callable[[str], dict | None] | None = None):
        self.source_root = Path(source_root)
        self.policy_root = self.source_root / "combat_gate4/policies"
        self._cache: dict[str, LocalControllerPolicy] = {}
        # A character's policy is derived from their Dao
        # (factory_authoring.aspect_dao.controller_policy).
        self._actor_policy = actor_policy

    def _load(self, filename: str) -> LocalControllerPolicy:
        if filename in self._cache:
            return self._cache[filename]
        path = self.policy_root / filename
        try:
            policy = LocalControllerPolicy.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            raise error(
                "CONTROLLER_POLICY_MISSING_USING_FALLBACK",
                f"Controller policy file is missing: {filename}",
                phase="CONTROLLER_POLICY_LOAD", subsystem="GATE4_CONTROLLER",
                recommended_action="Restore the generic fallback policy file.",
                recovery=RecoveryDisposition.CONTINUE,
            )
        except Exception as exc:
            raise error(
                "CONTROLLER_POLICY_INVALID", str(exc),
                phase="CONTROLLER_POLICY_LOAD", subsystem="GATE4_CONTROLLER",
                recommended_action="Correct the typed policy file and retry.",
            )
        self._cache[filename] = policy
        return policy

    def fallback(self) -> LocalControllerPolicy:
        return self._load(FALLBACK_FILENAME)

    def for_actor(self, actor_id: str) -> tuple[LocalControllerPolicy, bool]:
        derived = None
        if self._actor_policy is not None:
            try:
                document = self._actor_policy(actor_id)
                derived = LocalControllerPolicy.model_validate(document) if document else None
            except Exception:
                derived = None
        return (derived, False) if derived is not None else (self.fallback(), True)
