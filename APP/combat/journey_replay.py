"""Journey world/scene transaction adapters.

The durable command replay ledger is owned by JourneyStore in journey.py;
these adapters perform its world-fact operation and hand the committed receipt
to journey effects. Consumer: JourneySession.gm, which is the one world-fact commit,
so JourneyStore.record_world_fact and a cold replay run this same code.
Scene endings are JourneyStore.end_scene only (one implementation).
They intentionally keep no parallel replay state.
"""


def world(session, payload):
    from .fact_consent_admission import declare_world, KEY as FACTS
    from .ext.journey_effects import produce
    receipt_id = declare_world(session, payload)
    receipt = next(r for r in session.state[FACTS] if r['receipt_id'] == receipt_id)
    produce(session, receipt)
