"""General area arrival checkpoint (A2PROTECTI):
  zone_arrival(engine, mover, start, end, forced) -> None runs strictly in
  zones.on_moved after arrival membership is captured and before entry payloads.
  It covers landed steps, typed forced paths and teleport arrivals. triggers=False
  is inert. Providers may resolve an owned entry effect or raise ControllerPause;
  the existing action transaction owns rollback, answers and replay. They must
  return None, must check actual volume membership at both supplied positions,
  and must not move the subject or change unrelated areas. With no providers,
  the checkpoint does nothing.
Trap second pass (A2TRAP): trap_aerial decorates only newly reviewed
  trap_capability rows at compilation. Set Trap seals the capability on its
  own action and placement; markerless saved actions retain ground behavior.
  Optional rigging needs ground or an explicit solid surface anchor,
  including a wall/ceiling face for suspended devices. Native
  landed zone entry resolves threats within the CL height cap; the footprint
  stops below solid obstacles. Falling-Sky darts use physical 3D effect rays
  and the actual hit (including immune damage) for their STR save. Native
  Fly Speed, Hover, falling and holder-next-start expiry remain authoritative.
  Net/Noose pull along a validated native forced path before restraint. A
  sprung Heaven-Net seals an exact-hold lattice and state_event ends only that
  lattice on release; terrain fields retain ordinary one-minute expiry.
  Terrain lattices include legal upper spaces above solid columns; nonflyers
  pay ordinary terrain cost only at the base plane, flyers throughout.
  The existing difficult_zone_exempt hook limits the lattice to creatures
  with a Fly Speed, including a temporarily zeroed Fly Speed. Rigging is one
  Trigger Talent and a second requires the active two-Trigger inheritance;
  separate Layered Mechanism compatibility remains a rider. Heaven-Net rigs its Net/Terrain forms automatically.
  Set Trap: choose a space and its raised-surface companion use ordinary owner choices,
  payment and supported visible 3D destinations rather than changing native
  CELL menus. Empty Road asks which compatible Trigger talents each placement
  carries, at most two total, including Aerial, Remote and Trap Within the Trap,
  with no extra Focus payment. Rigging uses one of those slots. Newly sealed
  Road relocation preserves altitude and validates its route and destination
  anchors, then rebuilds the rigged height below obstacles. Warning choices
  follow owner choice authority. Actual automatic actors admit allies/self only.
  Player-controlled MANUAL, SUGGESTED and MANUAL_AI_BRIDGE owners may warn enemies;
  their warning decisions disable automatic answers. Automatic aiming reads perceived foes."""
