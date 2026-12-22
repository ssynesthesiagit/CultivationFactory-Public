# Retired ability add-ons (read-only reference)

This folder keeps the old per-ability combat add-on modules (`combat/ext/`) and their tests
(`tests/`), moved out of `APP/` when the game went to zero add-ons (STRIPALL, 2026-12-07).
They are kept to help rebuild each ability family as data in the engine. The owner's words
(2026-12-07, 2:27 AM ET):

> "Make sure we keep the old addons to help build the engine work. That should be mentioned just so its official"

- Nothing runs or imports this folder. No file in `APP/` may import `reference` or put this
  folder on `sys.path`; `APP/tests/test_reference_not_imported.py` fails if one does.
- It never goes public. The public test export ships only the dependency closure of qualified
  `APP` tests, and no `APP` file depends on anything here.
- The tag `stripall-ref-20261207` also keeps the whole tree as it was before the move.
