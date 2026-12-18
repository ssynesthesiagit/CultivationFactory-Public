MAINREDC8R1 evidence (no heavyq run)

Failure tracebacks (main.log, a0330b1f3d):
1) tests/test_riders_c8_review.py:944: ValueError: not enough values to unpack (expected 1, got 0)   [drum_denies, both_denied]
   line: [healing] = [e for e in events if e.event_type == "HEALING_APPLIED" and e.target_ids == (ME,)]
2) tests/test_riders_c8_review.py:956: assert (0 == 1) where 0 = len([])   [drum_halves, both_halved]
   line: assert len(saves) == 1 and saves[0].payload["success"] is not denied
3) tests/test_riders_c8_review.py:951: assert 11 == (5 - 0)   [both_halved_decline MANUAL]
   line: assert healing.payload["offered"] == surviving - paid

Code path checked by reading:
- APP/combat/ext/halo_eater.py:338  life_state.heal_to(engine, eater, heal, MAW, eater.entity_id) (only if heal > 0)
- APP/combat/ext/life_state.py:479  heal_to -> typed_executor._reduced_healing -> _healing_event
- APP/combat/typed_executor.py:4113-4114 reduce_amount("healing_received") then ("healing_assigned"), from f825818308
- APP/combat/ext/thrum_of_the_grave.py:255 @hook("healing_received") burial_drum (5f15370ada)

Branch check:
- auto2/mgr-t14-sol-reserve-heaven-devouring-maw-body-swallow-hostile-power-1 tip 436e7db66b does not contain a0330b1f3d.
