"""Post-hit checkpoint after primary hit damage."""


def resolve(engine, actor, target, spec, intent, before):
    """After primary hit damage, before old notifications; not called on misses.

    No engine rule adds paid damage after a settled hit, so nothing happens here.
    """
