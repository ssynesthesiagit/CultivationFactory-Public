"""Run a callback after every engine event.

The deleted ``event`` hook let a test observe (and react to) committed events.
The surviving seam is the engine's own ``_append_event``: this wrapper calls it
first, then the callback with the same ``(engine, event_type, kwargs)`` shape the
hook used. Gate4ControllerEngine is the class every table/support fight here
uses, and its override is where the hook's observers used to run.
"""
from combat.gate4_engine import Gate4ControllerEngine


def after_each_event(monkeypatch, callback):
    original = Gate4ControllerEngine._append_event

    def staged(engine, event_type, *args, **kwargs):
        event = original(engine, event_type, *args, **kwargs)
        callback(engine, event_type, kwargs)
        return event

    monkeypatch.setattr(Gate4ControllerEngine, "_append_event", staged)
    return original
