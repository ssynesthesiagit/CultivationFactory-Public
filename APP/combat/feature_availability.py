"""Runtime access for compiled features.

Shared by Foundation generation, conversions, and expression consumers.
Ownership remains the compiler's responsibility; no engine rule vetoes an
owned feature, so an owned feature is available.
"""


def available(engine, actor, feature_id):
    return True
