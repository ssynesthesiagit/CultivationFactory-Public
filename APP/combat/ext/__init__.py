"""Engine modules awaiting ENGINEIN1.

The hook framework that used to live here (registration, loading and dispatch
through ``combat.ext``) is deleted: the engine calls its handlers directly.
The engine helpers that lived here moved to the modules that own their
concepts (combat/control_flow.py, combat/control_modes.py,
combat/state_events.py, combat/history_feed.py and, inside this package,
d20_floor and d20_rewrite). This package now only holds the engine modules
themselves until ENGINEIN1 moves them into the engine.
"""
