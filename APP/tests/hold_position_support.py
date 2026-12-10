"""The Hold Position event seam shared by table tests.

``on_hold`` runs a callback inside an accepted Hold Position action, after the engine's own
event append and outside the event hook's recursion guard, so a test can stage synthetic
damage or a save with the normal transactional pauses. tests/test_tabletop_hunt6.py and
tests/test_lock2_persistence.py both import it from here (a test module never imports a
helper from another test module that imports it back).
"""


def on_hold(monkeypatch, callback):
    from combat.gate4_engine import Gate4ControllerEngine
    original = Gate4ControllerEngine._append_event
    def run(engine, event_type, *args, **kwargs):
        result = original(engine, event_type, *args, **kwargs)
        if event_type == "HOLD_POSITION_COMMITTED":
            # Synthetic damage/save inside the accepted action, outside the
            # event hook's recursion guard, with normal transactional pauses.
            callback(engine)
        return result
    monkeypatch.setattr(Gate4ControllerEngine, "_append_event", run)
