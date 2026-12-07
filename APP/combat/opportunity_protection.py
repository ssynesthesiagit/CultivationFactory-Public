"""Pure, per-reactor Disengage protection; no exception applies by default."""


def disengage_protects(engine, reactor, mover):
    return bool(mover.turn_flags.get('disengaged'))
