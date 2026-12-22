# Concentration sheet: existing fight comparison

Base: `dcc6eed289e57f03be2d594f96fceb1c4f4e5e0a`.
Implementation head: `674a722c8e781e75dd44515f2f770aa8f83408f6`.

All six stock controls and nine retained historical saves have **no mechanical change versus base**. Complete canonical JSON captures were directly compared as bytes, then hashed; all 15 comparisons passed. No engine state, events, rolls, controller choices, scores, or bindings were excluded.

The six stock runs capture initial state/events/rolls, every native controller context and complete selected choice/score record, and final state/events/rolls. They stop at the terminal result or 120 decisions; GATE4-TEST reaches the cap and does not claim fight completion. Each arm verifies its save successfully.

For every historical save, each arm checks compatibility inspection, explicit continuation, initial load, Table state/decision, a committed Table action, complete post-action engine capture, and fresh-service disk reload. The three mechanical phases (load, after-action, reload) are individually byte-identical without exclusions. Original, copied save and verified backup inventories remain exact; reload verification and continuation mechanical replay pass in both arms. Prior lock7 uses REPLAY_MATCHED; the other eight use CONTINUE_SAVED_STATE. The latter does not claim exact replay of the original historical engine.

Table response comparison excludes exactly the intended new `concentration_effects` presentation field. All remaining response bytes, including inspection and continuation outputs, match without path, timestamp, ID, hash or event normalization. The head adds 243 concentration lists across the initial Table, action-result Table, and reloaded Table sheets: 222 empty and 21 populated. Populated lists include Court of the Ninth Grave, Conductive Field, Leaping Ruin, Gravity Domain, Ashfall, Dragon-Coil Spear Soul, Dune Wall, Flight Suppression, and Smoke Veil; their names and multiple maintained copies survive the action and reload. The existing concentration service regression also covers expiry.

| Control | Decisions or compatibility mode | Compared bytes (both arms) | SHA-256 (both arms) |
| --- | --- | ---: | --- |
| LOCK5-A | 87 | 9791094 | `6ed65f987e90c5bc2ee277fa4a0c67d73142d1a488e5652f4def49772adf3d4b` |
| LOCK5-B | 104 | 10589020 | `cba48eadeced0e62b2255442dfcbda68cd5103c47ea1abe25cd909571964ef57` |
| LOCK5-C | 87 | 10493774 | `407c41f9f4f72d9658a4648a4520f0c949e7596e19f127ab109e8cbcfafacfed` |
| GATE4-TEST | 120 | 12538741 | `43f35d85e1c0402de06cc13ffe3117714166fe9ab6d325f1e66e4ac771cc30f9` |
| GATE4-AN-1 | 93 | 13227172 | `3ae30aa4ac7408a91baf3671233435e5b352831f6e50593cb2a40cb74e8dec7f` |
| GATE4-LEE | 62 | 11116853 | `01a5c2867fb6acc8540ea66421ece1207c2dd3ea65bd74b3b6d215671f670d08` |
| prior lock7 | REPLAY_MATCHED | 1163036 | `4944e5ac2ebe96a54dc42198b3f35d642351a8b5846afffd3281a101697e9ef7` |
| prior lock6 | CONTINUE_SAVED_STATE | 942275 | `d791a3a5819f83540427fa61c3ddb56e0088ef617318c03b2d76207aee250470` |
| prior lock5 | CONTINUE_SAVED_STATE | 862184 | `056bf2ba4bb1b7cc4c1f1809ecdfe8a6f1b88e63184c4e889f50e07cfa688ae2` |
| prior lock4 | CONTINUE_SAVED_STATE | 875946 | `283f4dc85a146197806afcec4f86932fff3ff901488341a3907f703662978f09` |
| prior lock3 | CONTINUE_SAVED_STATE | 1228391 | `39bf9098b1965597d1f844ae372b98c5ae37b75891a478bf7414f438f5cb89dd` |
| movement prior save | CONTINUE_SAVED_STATE | 8230793 | `715874cf0cde5c6b8c6ca07b8a99d04b10b0d45cab9254d5261450f3634e2d7a` |
| historical original A | CONTINUE_SAVED_STATE | 8315137 | `d45c9ff12a3065efa1a9c3c63ffe780224e8767c57f886b05c42adc701c8114a` |
| historical original B | CONTINUE_SAVED_STATE | 30204667 | `5ad712d27f230e783707d3af13f2bc000eb65ff7792d58d0fa598963329bf029` |
| current control | CONTINUE_SAVED_STATE | 1266831 | `3938873b854b75c65cd074d66ff5cc608caf3ada72635daa8a234df33b78417b` |

## Reproduction and verification

The copy-only capture runner is retained with the lane's external evidence. It executes base and head in separate Python subprocesses. A read-only import loader supplies the exact base `combat/presentation.py` Git blob before combat imports; the runner asserts this is the only changed production Python module. All other production modules, mechanics inputs and bound data are identical between the named revisions. No source files or runtime engine/core methods are rewritten or patched.

Command from APP (existing project virtual environment):

```sh
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -s -p no:cacheprovider \
  /var/tmp/auto-audit/fix/SOL179-evidence/r1_compare.py \
  --basetemp=/var/tmp/fix-concentration-ui-pytest
```

Result: **1 passed in 437.85 seconds**. This is one integration check containing all 30 base/head runs and 15 byte comparisons, rather than a whole-suite claim. No production code, typed authority, engine rules or existing tests changed during this evidence round. No GUI/browser was launched. The lead must run opt-in browser/visual checks outside the sandbox.
